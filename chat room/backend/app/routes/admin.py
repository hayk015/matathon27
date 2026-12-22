import time
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from ..auth import authenticate_admin, create_admin_token, require_admin
from ..config import settings
from ..crowd_simulator import crowd_simulator
from ..database import db
from ..metrics import metrics
from ..qr_service import qr_service
from ..ws_manager import ws_manager

router = APIRouter(prefix="/api/admin", tags=["admin"])


class AdminLoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class AnnouncementRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=1000)


class PublicUrlRequest(BaseModel):
    public_url: str = Field(default="", max_length=300)


class CrowdStartRequest(BaseModel):
    bots: int = Field(default=12, ge=1, le=50)
    duration_sec: float = Field(default=20.0, ge=5.0, le=120.0)
    rate_hz: float = Field(default=1.0, ge=0.2, le=2.0)
    message_bytes: int = Field(default=160, ge=32, le=1500)


@router.post("/login")
async def admin_login(payload: AdminLoginRequest):
    if not authenticate_admin(payload.username, payload.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid administrator username or password.",
        )
    token = create_admin_token(payload.username.strip())
    await db.log_event(
        event_type="admin_login",
        display_name=payload.username.strip(),
        detail="Administrator logged in",
    )
    return {"token": token, "username": payload.username.strip()}


@router.get("/verify")
async def admin_verify(admin: dict = Depends(require_admin)):
    return {"valid": True, "username": admin.get("sub")}


@router.get("/dashboard")
async def admin_dashboard(_: dict = Depends(require_admin)):
    room = await db.get_room(settings.ROOM_ID)
    total_users = await db.count_users()
    total_messages = await db.count_messages(settings.ROOM_ID)
    users = await db.list_users()
    events = await db.get_recent_events(limit=80)
    online_users = ws_manager.get_online_users()
    online_ids = {u["user_id"] for u in online_users}

    for u in users:
        u["is_online"] = u["id"] in online_ids

    return {
        "room": room,
        "metrics": metrics.snapshot(ws_manager.active_count),
        "total_users": total_users,
        "total_messages": total_messages,
        "online_count": ws_manager.active_count,
        "online_users": online_users,
        "users": users,
        "events": events,
        "localhost_url": qr_service.get_localhost_url(),
        "lan_url": qr_service.get_lan_url(),
        "public_url": qr_service.get_public_url(),
        "share_url": qr_service.get_share_url(),
        "tunnel_status": qr_service.get_tunnel_status(),
        "crowd": crowd_simulator.status(),
    }


@router.post("/users/{user_id}/kick")
async def kick_user(user_id: str, _: dict = Depends(require_admin)):
    user = await db.get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    await db.set_user_kicked(user_id, True)
    await ws_manager.kick_user(user_id, reason="Removed by administrator")
    await db.log_event(
        event_type="admin_kick",
        user_id=user_id,
        display_name=user["display_name"],
        detail="Kicked by administrator",
    )
    await ws_manager.broadcast(
        {
            "type": "presence_update",
            "online_users": ws_manager.get_online_users(),
            "online_count": ws_manager.active_count,
        }
    )
    return {"status": "kicked", "user_id": user_id}


@router.post("/users/{user_id}/unkick")
async def unkick_user(user_id: str, _: dict = Depends(require_admin)):
    user = await db.get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    await db.set_user_kicked(user_id, False)
    return {"status": "unkicked", "user_id": user_id}


@router.post("/users/{user_id}/mute")
async def mute_user(user_id: str, _: dict = Depends(require_admin)):
    user = await db.get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    await db.set_user_muted(user_id, True)
    await ws_manager.send_personal(
        user_id, {"type": "error", "message": "You have been muted by the administrator."}
    )
    await db.log_event(
        event_type="admin_mute",
        user_id=user_id,
        display_name=user["display_name"],
    )
    return {"status": "muted", "user_id": user_id}


@router.post("/users/{user_id}/unmute")
async def unmute_user(user_id: str, _: dict = Depends(require_admin)):
    user = await db.get_user(user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    await db.set_user_muted(user_id, False)
    await ws_manager.send_personal(
        user_id, {"type": "info", "message": "You have been unmuted by the administrator."}
    )
    await db.log_event(
        event_type="admin_unmute",
        user_id=user_id,
        display_name=user["display_name"],
    )
    return {"status": "unmuted", "user_id": user_id}


@router.post("/room/lock")
async def lock_room(_: dict = Depends(require_admin)):
    await db.set_room_locked(True, settings.ROOM_ID)
    await db.log_event(event_type="room_locked", detail="Room locked by administrator")
    await ws_manager.broadcast({"type": "room_status", "is_locked": True})
    return {"is_locked": True}


@router.post("/room/unlock")
async def unlock_room(_: dict = Depends(require_admin)):
    await db.set_room_locked(False, settings.ROOM_ID)
    await db.log_event(event_type="room_unlocked", detail="Room unlocked by administrator")
    await ws_manager.broadcast({"type": "room_status", "is_locked": False})
    return {"is_locked": False}


@router.post("/messages/clear")
async def clear_messages(_: dict = Depends(require_admin)):
    await db.clear_messages(settings.ROOM_ID)
    await db.log_event(event_type="messages_cleared", detail="Chat history cleared by administrator")
    await ws_manager.broadcast({"type": "chat_cleared"})
    return {"status": "cleared"}


@router.post("/announcement")
async def send_announcement(payload: AnnouncementRequest, _: dict = Depends(require_admin)):
    msg = {
        "id": str(uuid.uuid4()),
        "room_id": settings.ROOM_ID,
        "user_id": "admin",
        "sender_name": "Administrator",
        "sender_avatar": "",
        "msg_type": "announcement",
        "content": payload.content.strip(),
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
    await db.save_message(msg)
    await db.log_event(event_type="announcement", detail=msg["content"][:120])
    await ws_manager.broadcast({"type": "new_message", "message": msg})
    return {"message": msg}


@router.post("/public-url")
async def update_public_url(payload: PublicUrlRequest, _: dict = Depends(require_admin)):
    url = payload.public_url.strip().rstrip("/")
    if url and not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(status_code=400, detail="Public URL must start with http:// or https://")
    qr_service.refresh_lan_ip()
    qr_service.set_public_url(url)
    return {
        "localhost_url": qr_service.get_localhost_url(),
        "lan_url": qr_service.get_lan_url(),
        "public_url": qr_service.get_public_url(),
        "share_url": qr_service.get_share_url(),
        "tunnel_status": qr_service.get_tunnel_status(),
    }


@router.get("/crowd/status")
async def crowd_status(_: dict = Depends(require_admin)):
    return crowd_simulator.status()


@router.post("/crowd/start")
async def start_crowd(payload: CrowdStartRequest, _: dict = Depends(require_admin)):
    status_data = await crowd_simulator.start(
        bots=payload.bots,
        duration_sec=payload.duration_sec,
        rate_hz=payload.rate_hz,
        message_bytes=payload.message_bytes,
    )
    await db.log_event(
        event_type="crowd_started",
        detail=f"AI Crowd Simulator started ({payload.bots} bots, {payload.duration_sec}s, {payload.rate_hz} msg/s)",
    )
    return status_data


@router.post("/crowd/stop")
async def stop_crowd(_: dict = Depends(require_admin)):
    status_data = await crowd_simulator.stop()
    await db.log_event(event_type="crowd_stopped", detail="AI Crowd Simulator stopped")
    return status_data
