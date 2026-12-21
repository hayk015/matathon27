import asyncio
import json
import time
from collections import deque
from dataclasses import dataclass, field
from fastapi import WebSocket
from .config import settings
from .metrics import metrics


@dataclass
class ClientConnection:
    user_id: str
    display_name: str
    avatar: str
    websocket: WebSocket
    ip_address: str
    connected_at: float = field(default_factory=time.time)
    last_heartbeat: float = field(default_factory=time.time)
    rate_timestamps: deque[float] = field(default_factory=deque)


class ConnectionManager:
    """Manages active WebSocket connections, presence, typing, and concurrent broadcasts."""

    def __init__(self) -> None:
        self.connections: dict[str, ClientConnection] = {}
        self.typing_users: dict[str, tuple[str, float]] = {}  # user_id -> (display_name, expires_at)
        self._lock = asyncio.Lock()

    @property
    def active_count(self) -> int:
        return len(self.connections)

    def get_online_users(self) -> list[dict]:
        return [
            {
                "user_id": c.user_id,
                "display_name": c.display_name,
                "avatar": c.avatar,
                "ip_address": c.ip_address,
                "connected_at": c.connected_at,
            }
            for c in sorted(self.connections.values(), key=lambda x: x.connected_at)
        ]

    async def connect(
        self,
        user_id: str,
        display_name: str,
        avatar: str,
        websocket: WebSocket,
        ip_address: str,
    ) -> bool:
        """Register a WebSocket connection. Returns True if this was a reconnection."""
        await websocket.accept()
        is_reconnect = False
        old_ws: WebSocket | None = None

        async with self._lock:
            if user_id in self.connections:
                is_reconnect = True
                old_ws = self.connections[user_id].websocket
            self.connections[user_id] = ClientConnection(
                user_id=user_id,
                display_name=display_name,
                avatar=avatar,
                websocket=websocket,
                ip_address=ip_address,
            )

        if old_ws is not None:
            try:
                await old_ws.close(code=4001, reason="Replaced by new connection")
            except Exception:
                pass

        metrics.record_connect(is_reconnect=is_reconnect)
        return is_reconnect

    async def disconnect(self, user_id: str, websocket: WebSocket | None = None) -> ClientConnection | None:
        """Remove a connection only if it matches the current socket for that user_id."""
        removed: ClientConnection | None = None
        async with self._lock:
            current = self.connections.get(user_id)
            if current is not None and (websocket is None or current.websocket is websocket):
                removed = self.connections.pop(user_id)
                self.typing_users.pop(user_id, None)

        if removed is not None:
            metrics.record_disconnect()
        return removed

    def check_rate_limit(self, user_id: str) -> bool:
        """Return True if user is within rate limit, False if exceeded."""
        conn = self.connections.get(user_id)
        if not conn:
            return False
        now = time.time()
        cutoff = now - 10.0
        while conn.rate_timestamps and conn.rate_timestamps[0] < cutoff:
            conn.rate_timestamps.popleft()
        if len(conn.rate_timestamps) >= settings.RATE_LIMIT_MESSAGES_PER_10S:
            return False
        conn.rate_timestamps.append(now)
        return True

    def set_typing(self, user_id: str, display_name: str, is_typing: bool) -> list[dict]:
        now = time.time()
        if is_typing:
            self.typing_users[user_id] = (display_name, now + 4.5)
        else:
            self.typing_users.pop(user_id, None)
        return self.get_active_typing()

    def get_active_typing(self) -> list[dict]:
        now = time.time()
        expired = [uid for uid, (_, exp) in self.typing_users.items() if exp < now]
        for uid in expired:
            self.typing_users.pop(uid, None)
        return [
            {"user_id": uid, "display_name": name}
            for uid, (name, _) in self.typing_users.items()
        ]

    async def send_personal(self, user_id: str, payload: dict) -> None:
        conn = self.connections.get(user_id)
        if not conn:
            return
        raw = json.dumps(payload, separators=(",", ":"))
        try:
            await conn.websocket.send_text(raw)
            metrics.record_out(len(raw.encode("utf-8")), 1)
        except Exception:
            await self.disconnect(user_id, conn.websocket)

    async def broadcast(self, payload: dict, exclude_user_id: str | None = None) -> int:
        """Broadcast JSON payload to all connected users concurrently."""
        raw = json.dumps(payload, separators=(",", ":"))
        raw_bytes = len(raw.encode("utf-8"))

        async with self._lock:
            targets = [
                (uid, c.websocket)
                for uid, c in self.connections.items()
                if uid != exclude_user_id
            ]

        if not targets:
            return 0

        async def _send(uid: str, ws: WebSocket) -> bool:
            try:
                await ws.send_text(raw)
                return True
            except Exception:
                metrics.record_failed_connection()
                await self.disconnect(uid, ws)
                return False

        t0 = time.perf_counter()
        results = await asyncio.gather(*(_send(uid, ws) for uid, ws in targets))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        sent_count = sum(1 for ok in results if ok)
        if sent_count > 0:
            metrics.record_out(raw_bytes, sent_count)
            metrics.record_delivery_latency(elapsed_ms)
        return sent_count

    async def kick_user(self, user_id: str, reason: str = "Removed by administrator") -> None:
        conn = self.connections.get(user_id)
        if conn:
            await self.send_personal(
                user_id,
                {"type": "kicked", "reason": reason},
            )
            try:
                await conn.websocket.close(code=4003, reason=reason)
            except Exception:
                pass
            await self.disconnect(user_id, conn.websocket)


ws_manager = ConnectionManager()
