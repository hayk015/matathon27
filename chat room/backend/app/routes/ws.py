import json
import time
import uuid
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from ..config import settings
from ..database import db
from ..metrics import metrics
from ..qr_service import qr_service
from ..ws_manager import ws_manager

router = APIRouter(tags=["websocket"])


def _origin_allowed(websocket: WebSocket) -> bool:
    if settings.ALLOWED_ORIGINS_RAW.strip() == "*":
        return True
    origin = websocket.headers.get("origin", "").rstrip("/")
    allowed = [o.strip().rstrip("/") for o in settings.ALLOWED_ORIGINS_RAW.split(",") if o.strip()]
    pub = qr_service.get_public_url().rstrip("/")
    lan = qr_service.get_lan_url().rstrip("/")
    loc = qr_service.get_localhost_url().rstrip("/")
    for dynamic in (pub, lan, loc):
        if dynamic and dynamic not in allowed:
            allowed.append(dynamic)
    return origin in allowed


def _ws_ip(websocket: WebSocket) -> str:
    fwd = websocket.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return websocket.client.host if websocket.client else "unknown"


@router.websocket("/ws/{room_id}")
async def websocket_endpoint(
    websocket: WebSocket,
    room_id: str,
    user_id: str = Query(...),
):
    if room_id != settings.ROOM_ID or not _origin_allowed(websocket):
        await websocket.close(code=4000, reason="Invalid room or origin")
        return

    user = await db.get_user(user_id)
    if not user:
        await websocket.close(code=4001, reason="User not registered")
        return

    if user["is_kicked"]:
        await websocket.close(code=4003, reason="Removed by administrator")
        return

    ip = _ws_ip(websocket)
    is_reconnect = await ws_manager.connect(
        user_id=user["id"],
        display_name=user["display_name"],
        avatar=user["avatar"],
        websocket=websocket,
        ip_address=ip,
    )

    event_type = "user_reconnected" if is_reconnect else "user_joined"
    await db.log_event(
        event_type=event_type,
        user_id=user["id"],
        display_name=user["display_name"],
        ip_address=ip,
    )

    # Send initial state sync to connecting client
    await ws_manager.send_personal(
        user["id"],
        {
            "type": "connected",
            "user": user,
            "online_users": ws_manager.get_online_users(),
            "typing_users": ws_manager.get_active_typing(),
            "is_reconnect": is_reconnect,
        },
    )

    # Broadcast presence update to everyone
    await ws_manager.broadcast(
        {
            "type": "presence_update",
            "online_users": ws_manager.get_online_users(),
            "online_count": ws_manager.active_count,
        }
    )

    if not is_reconnect:
        join_msg = {
            "id": str(uuid.uuid4()),
            "room_id": settings.ROOM_ID,
            "user_id": "system",
            "sender_name": "System",
            "sender_avatar": "",
            "msg_type": "system",
            "content": f"{user['display_name']} joined the chat",
            "reply_to_id": None,
            "reply_preview": None,
            "file_url": None,
            "file_name": None,
            "file_size": None,
            "file_mime": None,
            "is_pinned": False,
            "is_edited": False,
            "is_deleted": False,
            "created_at": time.time(),
            "updated_at": None,
            "reactions": {},
            "poll": None,
        }
        await db.save_message(join_msg)
        await ws_manager.broadcast({"type": "new_message", "message": join_msg})

    try:
        while True:
            raw_text = await websocket.receive_text()
            metrics.record_in(len(raw_text.encode("utf-8")))

            try:
                data = json.loads(raw_text)
            except json.JSONDecodeError:
                await ws_manager.send_personal(
                    user["id"], {"type": "error", "message": "Invalid JSON payload."}
                )
                continue

            msg_type = data.get("type", "")

            if msg_type == "ping":
                await ws_manager.send_personal(
                    user["id"], {"type": "pong", "ts": time.time()}
                )
                continue

            if msg_type in ("typing_start", "typing_stop"):
                typing_list = ws_manager.set_typing(
                    user["id"],
                    user["display_name"],
                    is_typing=(msg_type == "typing_start"),
                )
                await ws_manager.broadcast(
                    {"type": "typing_update", "typing_users": typing_list},
                    exclude_user_id=user["id"],
                )
                continue

            # Refresh user status from DB for mute/kick enforcement
            fresh_user = await db.get_user(user["id"])
            if not fresh_user or fresh_user["is_kicked"]:
                await ws_manager.kick_user(user["id"])
                break

            if msg_type == "message":
                if fresh_user["is_muted"]:
                    await ws_manager.send_personal(
                        user["id"],
                        {"type": "error", "message": "You are muted by the administrator."},
                    )
                    continue

                if not ws_manager.check_rate_limit(user["id"]):
                    await ws_manager.send_personal(
                        user["id"],
                        {"type": "error", "message": "You are sending messages too fast. Please slow down."},
                    )
                    continue

                content = str(data.get("content", "")).strip()
                if not content:
                    continue
                if len(content) > settings.MAX_MESSAGE_LENGTH:
                    await ws_manager.send_personal(
                        user["id"],
                        {
                            "type": "error",
                            "message": f"Message exceeds {settings.MAX_MESSAGE_LENGTH} characters.",
                        },
                    )
                    continue

                reply_to_id = data.get("reply_to_id")
                reply_preview = None
                if reply_to_id:
                    ref = await db.get_message(str(reply_to_id))
                    if ref:
                        reply_preview = {
                            "id": ref["id"],
                            "sender_name": ref["sender_name"],
                            "content": ref["content"][:120]
                            if ref["content"]
                            else (ref["file_name"] or "Attachment"),
                        }

                # Clear typing on send
                typing_list = ws_manager.set_typing(user["id"], user["display_name"], False)
                await ws_manager.broadcast(
                    {"type": "typing_update", "typing_users": typing_list},
                    exclude_user_id=user["id"],
                )

                msg_id = str(data.get("client_msg_id") or uuid.uuid4())
                new_msg = {
                    "id": msg_id,
                    "room_id": settings.ROOM_ID,
                    "user_id": user["id"],
                    "sender_name": fresh_user["display_name"],
                    "sender_avatar": fresh_user["avatar"],
                    "msg_type": "text",
                    "content": content,
                    "reply_to_id": str(reply_to_id) if reply_to_id else None,
                    "reply_preview": reply_preview,
                    "file_url": None,
                    "file_name": None,
                    "file_size": None,
                    "file_mime": None,
                    "is_pinned": False,
                    "is_edited": False,
                    "is_deleted": False,
                    "created_at": time.time(),
                    "updated_at": None,
                    "reactions": {},
                    "poll": None,
                }
                await db.save_message(new_msg)
                await ws_manager.broadcast({"type": "new_message", "message": new_msg})

            elif msg_type == "edit_message":
                message_id = str(data.get("message_id", ""))
                new_content = str(data.get("content", "")).strip()
                if not new_content or len(new_content) > settings.MAX_MESSAGE_LENGTH:
                    continue
                existing = await db.get_message(message_id)
                if existing and existing["user_id"] == user["id"] and not existing["is_deleted"]:
                    updated = await db.edit_message(message_id, new_content)
                    if updated:
                        await ws_manager.broadcast({"type": "message_updated", "message": updated})

            elif msg_type == "delete_message":
                message_id = str(data.get("message_id", ""))
                existing = await db.get_message(message_id)
                if existing and existing["user_id"] == user["id"] and not existing["is_deleted"]:
                    updated = await db.delete_message(message_id)
                    if updated:
                        await ws_manager.broadcast({"type": "message_updated", "message": updated})

            elif msg_type == "pin_message":
                message_id = str(data.get("message_id", ""))
                existing = await db.get_message(message_id)
                if existing and not existing["is_deleted"]:
                    updated = await db.pin_message(message_id, not existing["is_pinned"])
                    if updated:
                        await ws_manager.broadcast({"type": "message_updated", "message": updated})

            elif msg_type == "reaction":
                message_id = str(data.get("message_id", ""))
                emoji = str(data.get("emoji", "")).strip()[:16]
                if not message_id or not emoji:
                    continue
                reactions = await db.toggle_reaction(message_id, user["id"], emoji)
                await ws_manager.broadcast(
                    {
                        "type": "reaction_updated",
                        "message_id": message_id,
                        "reactions": reactions,
                    }
                )

            elif msg_type == "create_poll":
                if fresh_user["is_muted"]:
                    await ws_manager.send_personal(
                        user["id"],
                        {"type": "error", "message": "You are muted by the administrator."},
                    )
                    continue
                question = str(data.get("question", "")).strip()[:300]
                options_raw = data.get("options", [])
                options = [str(o).strip()[:120] for o in options_raw if str(o).strip()]
                allow_multiple = bool(data.get("allow_multiple", False))
                if not question or len(options) < 2 or len(options) > 8:
                    await ws_manager.send_personal(
                        user["id"],
                        {"type": "error", "message": "Polls require a question and 2 to 8 options."},
                    )
                    continue

                msg_id = str(uuid.uuid4())
                poll_id = str(uuid.uuid4())
                poll_msg = {
                    "id": msg_id,
                    "room_id": settings.ROOM_ID,
                    "user_id": user["id"],
                    "sender_name": fresh_user["display_name"],
                    "sender_avatar": fresh_user["avatar"],
                    "msg_type": "poll",
                    "content": question,
                    "reply_to_id": None,
                    "reply_preview": None,
                    "file_url": None,
                    "file_name": None,
                    "file_size": None,
                    "file_mime": None,
                    "is_pinned": False,
                    "is_edited": False,
                    "is_deleted": False,
                    "created_at": time.time(),
                    "updated_at": None,
                    "reactions": {},
                    "poll": None,
                }
                await db.save_message(poll_msg)
                poll_obj = await db.create_poll(
                    poll_id=poll_id,
                    room_id=settings.ROOM_ID,
                    message_id=msg_id,
                    question=question,
                    options=options,
                    allow_multiple=allow_multiple,
                    created_by=user["id"],
                )
                poll_msg["poll"] = poll_obj
                await ws_manager.broadcast({"type": "new_message", "message": poll_msg})

            elif msg_type == "vote_poll":
                poll_id = str(data.get("poll_id", ""))
                try:
                    option_index = int(data.get("option_index", -1))
                except (TypeError, ValueError):
                    continue
                updated_poll = await db.vote_poll(poll_id, user["id"], option_index)
                if updated_poll:
                    await ws_manager.broadcast(
                        {
                            "type": "poll_updated",
                            "message_id": updated_poll["message_id"],
                            "poll": updated_poll,
                        }
                    )

    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        removed = await ws_manager.disconnect(user["id"], websocket)
        if removed is not None:
            await db.log_event(
                event_type="user_left",
                user_id=user["id"],
                display_name=user["display_name"],
                ip_address=ip,
            )
            await ws_manager.broadcast(
                {
                    "type": "presence_update",
                    "online_users": ws_manager.get_online_users(),
                    "online_count": ws_manager.active_count,
                }
            )
            await ws_manager.broadcast(
                {
                    "type": "typing_update",
                    "typing_users": ws_manager.get_active_typing(),
                }
            )
            leave_msg = {
                "id": str(uuid.uuid4()),
                "room_id": settings.ROOM_ID,
                "user_id": "system",
                "sender_name": "System",
                "sender_avatar": "",
                "msg_type": "system",
                "content": f"{user['display_name']} left the chat",
                "reply_to_id": None,
                "reply_preview": None,
                "file_url": None,
                "file_name": None,
                "file_size": None,
                "file_mime": None,
                "is_pinned": False,
                "is_edited": False,
                "is_deleted": False,
                "created_at": time.time(),
                "updated_at": None,
                "reactions": {},
                "poll": None,
            }
            await db.save_message(leave_msg)
            await ws_manager.broadcast({"type": "new_message", "message": leave_msg})
