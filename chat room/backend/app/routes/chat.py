import re
import time
import uuid
from pathlib import Path
from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..config import settings
from ..database import db
from ..qr_service import qr_service
from ..ws_manager import ws_manager

router = APIRouter(prefix="/api", tags=["chat"])


class JoinRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=32)
    avatar: str = Field(default="", max_length=64)
    user_id: str | None = Field(default=None, max_length=64)


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _sanitize_filename(name: str) -> str:
    base = Path(name).name
    cleaned = re.sub(r"[^a-zA-Z0-9._-]", "_", base)
    return cleaned[:100] or "file"


@router.get("/health")
async def health():
    return {"status": "ok", "active_connections": ws_manager.active_count}


@router.get("/room")
async def get_room_info():
    room = await db.get_room(settings.ROOM_ID)
    return {
        "app_name": settings.APP_NAME,
        "room": room,
        "online_count": ws_manager.active_count,
        "online_users": ws_manager.get_online_users(),
        "localhost_url": qr_service.get_localhost_url(),
        "lan_url": qr_service.get_lan_url(),
        "public_url": qr_service.get_public_url(),
        "share_url": qr_service.get_share_url(),
        "tunnel_status": qr_service.get_tunnel_status(),
    }


@router.get("/connection-status")
async def connection_status():
    return {
        "server_status": "online",
        "online_count": ws_manager.active_count,
        "localhost_url": qr_service.get_localhost_url(),
        "lan_url": qr_service.get_lan_url(),
        "public_url": qr_service.get_public_url(),
        "share_url": qr_service.get_share_url(),
        "tunnel_status": qr_service.get_tunnel_status(),
    }


@router.get("/qr")
async def get_qr_code(url: str | None = None):
    png_bytes = qr_service.generate_qr_png(url=url)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/chat/join")
async def join_chat(payload: JoinRequest, request: Request):
    name = payload.display_name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Display name cannot be empty.")

    room = await db.get_room(settings.ROOM_ID)
    existing_user = await db.get_user(payload.user_id) if payload.user_id else None

    if existing_user and existing_user["is_kicked"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You were removed from this room by the administrator.",
        )

    if room["is_locked"] and not existing_user:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This room is currently locked by the administrator.",
        )

    user_id = payload.user_id.strip() if payload.user_id else str(uuid.uuid4())
    ip = _client_ip(request)
    user = await db.upsert_user(
        user_id=user_id,
        display_name=name,
        avatar=payload.avatar.strip(),
        ip_address=ip,
    )
    messages = await db.get_messages(settings.ROOM_ID, limit=120)

    return {
        "user": user,
        "room": room,
        "messages": messages,
        "online_users": ws_manager.get_online_users(),
        "share_url": qr_service.get_share_url(),
    }


@router.get("/chat/messages")
async def get_messages(limit: int = 120):
    safe_limit = max(1, min(limit, 300))
    messages = await db.get_messages(settings.ROOM_ID, limit=safe_limit)
    return {"messages": messages}


@router.post("/chat/upload")
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    user_id: str = Form(...),
    caption: str = Form(default=""),
    reply_to_id: str = Form(default=""),
):
    user = await db.get_user(user_id)
    if not user:
        raise HTTPException(status_code=401, detail="Unknown user session.")
    if user["is_kicked"]:
        raise HTTPException(status_code=403, detail="You were removed from this room.")
    if user["is_muted"]:
        raise HTTPException(status_code=403, detail="You are muted by the administrator.")

    orig_name = file.filename or "upload"
    ext = Path(orig_name).suffix.lower()
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"File type '{ext or 'unknown'}' is not allowed.",
        )

    data = await file.read()
    if len(data) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(data) > settings.MAX_FILE_SIZE_BYTES:
        mb = settings.MAX_FILE_SIZE_BYTES // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"File exceeds {mb} MB limit.")

    safe_name = _sanitize_filename(orig_name)
    stored_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
    dest = settings.UPLOAD_DIR / stored_name
    dest.write_bytes(data)

    is_image = ext in settings.IMAGE_EXTENSIONS
    msg_type = "image" if is_image else "file"
    file_url = f"/api/uploads/{stored_name}"

    reply_preview = None
    cleaned_reply_id = reply_to_id.strip() or None
    if cleaned_reply_id:
        ref = await db.get_message(cleaned_reply_id)
        if ref:
            reply_preview = {
                "id": ref["id"],
                "sender_name": ref["sender_name"],
                "content": ref["content"][:120] if ref["content"] else (ref["file_name"] or "Attachment"),
            }

    msg = {
        "id": str(uuid.uuid4()),
        "room_id": settings.ROOM_ID,
        "user_id": user["id"],
        "sender_name": user["display_name"],
        "sender_avatar": user["avatar"],
        "msg_type": msg_type,
        "content": caption.strip()[:settings.MAX_MESSAGE_LENGTH],
        "reply_to_id": cleaned_reply_id,
        "reply_preview": reply_preview,
        "file_url": file_url,
        "file_name": safe_name,
        "file_size": len(data),
        "file_mime": file.content_type or "application/octet-stream",
        "is_pinned": False,
        "is_edited": False,
        "is_deleted": False,
        "created_at": time.time(),
        "updated_at": None,
        "reactions": {},
        "poll": None,
    }
    await db.save_message(msg)
    await db.log_event(
        event_type="file_shared",
        user_id=user["id"],
        display_name=user["display_name"],
        ip_address=_client_ip(request),
        detail=f"{safe_name} ({len(data)} bytes)",
    )
    await ws_manager.broadcast({"type": "new_message", "message": msg})
    return {"message": msg}


@router.get("/uploads/{filename}")
async def serve_upload(filename: str):
    safe = Path(filename).name
    target = (settings.UPLOAD_DIR / safe).resolve()
    if not str(target).startswith(str(settings.UPLOAD_DIR.resolve())) or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(
        path=target,
        headers={"X-Content-Type-Options": "nosniff"},
    )
