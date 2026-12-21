import json
import time
from pathlib import Path
import aiosqlite
from .config import settings

def _resolve_sqlite_path(db_url: str) -> str:
    if db_url.startswith("sqlite:///"):
        raw = db_url[len("sqlite:///"):]
        p = Path(raw)
        if not p.is_absolute():
            p = Path(__file__).resolve().parent.parent.parent / p
        p.parent.mkdir(parents=True, exist_ok=True)
        return str(p)
    return str(Path(__file__).resolve().parent.parent.parent / "chat_data.db")


class Database:
    """Async database layer (SQLite with WAL mode, structured for PostgreSQL migration)."""

    def __init__(self) -> None:
        self.db_path = _resolve_sqlite_path(settings.DATABASE_URL)
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._conn = await aiosqlite.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.execute("PRAGMA synchronous=NORMAL;")
        await self._conn.execute("PRAGMA foreign_keys=ON;")
        await self._init_schema()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected.")
        return self._conn

    async def _init_schema(self) -> None:
        await self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS rooms (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                is_locked INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                avatar TEXT NOT NULL DEFAULT '',
                is_muted INTEGER NOT NULL DEFAULT 0,
                is_kicked INTEGER NOT NULL DEFAULT 0,
                first_seen REAL NOT NULL,
                last_seen REAL NOT NULL,
                ip_address TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                room_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                sender_name TEXT NOT NULL,
                sender_avatar TEXT NOT NULL DEFAULT '',
                msg_type TEXT NOT NULL DEFAULT 'text',
                content TEXT NOT NULL DEFAULT '',
                reply_to_id TEXT,
                reply_preview TEXT,
                file_url TEXT,
                file_name TEXT,
                file_size INTEGER,
                file_mime TEXT,
                is_pinned INTEGER NOT NULL DEFAULT 0,
                is_edited INTEGER NOT NULL DEFAULT 0,
                is_deleted INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL
            );

            CREATE INDEX IF NOT EXISTS idx_messages_room_time
                ON messages (room_id, created_at);

            CREATE TABLE IF NOT EXISTS reactions (
                message_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                emoji TEXT NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY (message_id, user_id, emoji)
            );

            CREATE TABLE IF NOT EXISTS polls (
                id TEXT PRIMARY KEY,
                room_id TEXT NOT NULL,
                message_id TEXT NOT NULL,
                question TEXT NOT NULL,
                options_json TEXT NOT NULL,
                allow_multiple INTEGER NOT NULL DEFAULT 0,
                created_by TEXT NOT NULL,
                created_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS poll_votes (
                poll_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                option_index INTEGER NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY (poll_id, user_id, option_index)
            );

            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                user_id TEXT,
                display_name TEXT,
                ip_address TEXT,
                detail TEXT,
                created_at REAL NOT NULL
            );
            """
        )
        now = time.time()
        await self.conn.execute(
            """
            INSERT OR IGNORE INTO rooms (id, name, description, is_locked, created_at)
            VALUES (?, ?, ?, 0, ?)
            """,
            (settings.ROOM_ID, settings.ROOM_NAME, settings.ROOM_DESCRIPTION, now),
        )
        await self.conn.commit()

    # ---- Room Operations ----
    async def get_room(self, room_id: str = settings.ROOM_ID) -> dict:
        cur = await self.conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,))
        row = await cur.fetchone()
        if not row:
            return {
                "id": room_id,
                "name": settings.ROOM_NAME,
                "description": settings.ROOM_DESCRIPTION,
                "is_locked": False,
            }
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "is_locked": bool(row["is_locked"]),
            "created_at": row["created_at"],
        }

    async def set_room_locked(self, locked: bool, room_id: str = settings.ROOM_ID) -> None:
        await self.conn.execute(
            "UPDATE rooms SET is_locked = ? WHERE id = ?",
            (1 if locked else 0, room_id),
        )
        await self.conn.commit()

    # ---- User Operations ----
    async def upsert_user(
        self,
        user_id: str,
        display_name: str,
        avatar: str = "",
        ip_address: str = "",
    ) -> dict:
        now = time.time()
        cur = await self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        existing = await cur.fetchone()
        if existing:
            await self.conn.execute(
                """
                UPDATE users
                SET display_name = ?, avatar = ?, last_seen = ?, ip_address = ?
                WHERE id = ?
                """,
                (display_name, avatar or existing["avatar"], now, ip_address or existing["ip_address"], user_id),
            )
        else:
            await self.conn.execute(
                """
                INSERT INTO users (id, display_name, avatar, is_muted, is_kicked, first_seen, last_seen, ip_address)
                VALUES (?, ?, ?, 0, 0, ?, ?, ?)
                """,
                (user_id, display_name, avatar, now, now, ip_address),
            )
        await self.conn.commit()
        return await self.get_user(user_id)  # type: ignore

    async def get_user(self, user_id: str) -> dict | None:
        cur = await self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        row = await cur.fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "display_name": row["display_name"],
            "avatar": row["avatar"],
            "is_muted": bool(row["is_muted"]),
            "is_kicked": bool(row["is_kicked"]),
            "first_seen": row["first_seen"],
            "last_seen": row["last_seen"],
            "ip_address": row["ip_address"],
        }

    async def list_users(self) -> list[dict]:
        cur = await self.conn.execute(
            "SELECT * FROM users ORDER BY last_seen DESC LIMIT 500"
        )
        rows = await cur.fetchall()
        return [
            {
                "id": r["id"],
                "display_name": r["display_name"],
                "avatar": r["avatar"],
                "is_muted": bool(r["is_muted"]),
                "is_kicked": bool(r["is_kicked"]),
                "first_seen": r["first_seen"],
                "last_seen": r["last_seen"],
                "ip_address": r["ip_address"],
            }
            for r in rows
        ]

    async def count_users(self) -> int:
        cur = await self.conn.execute("SELECT COUNT(*) AS cnt FROM users")
        row = await cur.fetchone()
        return int(row["cnt"]) if row else 0

    async def set_user_muted(self, user_id: str, muted: bool) -> None:
        await self.conn.execute(
            "UPDATE users SET is_muted = ? WHERE id = ?",
            (1 if muted else 0, user_id),
        )
        await self.conn.commit()

    async def set_user_kicked(self, user_id: str, kicked: bool) -> None:
        await self.conn.execute(
            "UPDATE users SET is_kicked = ? WHERE id = ?",
            (1 if kicked else 0, user_id),
        )
        await self.conn.commit()

    # ---- Message Operations ----
    async def save_message(self, msg: dict) -> dict:
        await self.conn.execute(
            """
            INSERT INTO messages (
                id, room_id, user_id, sender_name, sender_avatar, msg_type, content,
                reply_to_id, reply_preview, file_url, file_name, file_size, file_mime,
                is_pinned, is_edited, is_deleted, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg["id"],
                msg.get("room_id", settings.ROOM_ID),
                msg["user_id"],
                msg["sender_name"],
                msg.get("sender_avatar", ""),
                msg.get("msg_type", "text"),
                msg.get("content", ""),
                msg.get("reply_to_id"),
                json.dumps(msg["reply_preview"]) if msg.get("reply_preview") else None,
                msg.get("file_url"),
                msg.get("file_name"),
                msg.get("file_size"),
                msg.get("file_mime"),
                1 if msg.get("is_pinned") else 0,
                1 if msg.get("is_edited") else 0,
                1 if msg.get("is_deleted") else 0,
                msg["created_at"],
                msg.get("updated_at"),
            ),
        )
        await self.conn.commit()
        return msg

    async def get_message(self, message_id: str) -> dict | None:
        cur = await self.conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,))
        row = await cur.fetchone()
        if not row:
            return None
        return (await self._hydrate_messages([row]))[0]

    async def get_messages(
        self, room_id: str = settings.ROOM_ID, limit: int = 100
    ) -> list[dict]:
        cur = await self.conn.execute(
            """
            SELECT * FROM (
                SELECT * FROM messages
                WHERE room_id = ?
                ORDER BY created_at DESC
                LIMIT ?
            ) sub ORDER BY created_at ASC
            """,
            (room_id, limit),
        )
        rows = await cur.fetchall()
        return await self._hydrate_messages(rows)

    async def _hydrate_messages(self, rows) -> list[dict]:
        if not rows:
            return []
        msg_ids = [r["id"] for r in rows]
        placeholders = ",".join("?" for _ in msg_ids)

        # Fetch reactions
        react_cur = await self.conn.execute(
            f"SELECT message_id, user_id, emoji FROM reactions WHERE message_id IN ({placeholders})",
            msg_ids,
        )
        react_rows = await react_cur.fetchall()
        reactions_map: dict[str, dict[str, list[str]]] = {}
        for rr in react_rows:
            m_id = rr["message_id"]
            emoji = rr["emoji"]
            reactions_map.setdefault(m_id, {}).setdefault(emoji, []).append(rr["user_id"])

        # Fetch polls
        poll_cur = await self.conn.execute(
            f"SELECT * FROM polls WHERE message_id IN ({placeholders})",
            msg_ids,
        )
        poll_rows = await poll_cur.fetchall()
        poll_map: dict[str, dict] = {}
        poll_ids = [pr["id"] for pr in poll_rows]
        votes_map: dict[str, dict[int, list[str]]] = {}
        if poll_ids:
            p_placeholders = ",".join("?" for _ in poll_ids)
            v_cur = await self.conn.execute(
                f"SELECT poll_id, user_id, option_index FROM poll_votes WHERE poll_id IN ({p_placeholders})",
                poll_ids,
            )
            for vr in await v_cur.fetchall():
                votes_map.setdefault(vr["poll_id"], {}).setdefault(vr["option_index"], []).append(vr["user_id"])

        for pr in poll_rows:
            options = json.loads(pr["options_json"])
            p_votes = votes_map.get(pr["id"], {})
            poll_map[pr["message_id"]] = {
                "id": pr["id"],
                "question": pr["question"],
                "allow_multiple": bool(pr["allow_multiple"]),
                "options": [
                    {
                        "index": idx,
                        "text": opt,
                        "votes": p_votes.get(idx, []),
                    }
                    for idx, opt in enumerate(options)
                ],
            }

        result = []
        for r in rows:
            reply_preview = None
            if r["reply_preview"]:
                try:
                    reply_preview = json.loads(r["reply_preview"])
                except Exception:
                    reply_preview = None
            result.append(
                {
                    "id": r["id"],
                    "room_id": r["room_id"],
                    "user_id": r["user_id"],
                    "sender_name": r["sender_name"],
                    "sender_avatar": r["sender_avatar"],
                    "msg_type": r["msg_type"],
                    "content": r["content"],
                    "reply_to_id": r["reply_to_id"],
                    "reply_preview": reply_preview,
                    "file_url": r["file_url"],
                    "file_name": r["file_name"],
                    "file_size": r["file_size"],
                    "file_mime": r["file_mime"],
                    "is_pinned": bool(r["is_pinned"]),
                    "is_edited": bool(r["is_edited"]),
                    "is_deleted": bool(r["is_deleted"]),
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                    "reactions": reactions_map.get(r["id"], {}),
                    "poll": poll_map.get(r["id"]),
                }
            )
        return result

    async def edit_message(self, message_id: str, new_content: str) -> dict | None:
        now = time.time()
        await self.conn.execute(
            "UPDATE messages SET content = ?, is_edited = 1, updated_at = ? WHERE id = ?",
            (new_content, now, message_id),
        )
        await self.conn.commit()
        msgs = await self.get_messages_by_id(message_id)
        return msgs

    async def delete_message(self, message_id: str) -> dict | None:
        now = time.time()
        await self.conn.execute(
            """
            UPDATE messages
            SET content = 'This message was deleted.',
                file_url = NULL,
                file_name = NULL,
                file_size = NULL,
                file_mime = NULL,
                is_deleted = 1,
                is_pinned = 0,
                updated_at = ?
            WHERE id = ?
            """,
            (now, message_id),
        )
        await self.conn.commit()
        return await self.get_messages_by_id(message_id)

    async def pin_message(self, message_id: str, pinned: bool) -> dict | None:
        await self.conn.execute(
            "UPDATE messages SET is_pinned = ? WHERE id = ?",
            (1 if pinned else 0, message_id),
        )
        await self.conn.commit()
        return await self.get_messages_by_id(message_id)

    async def get_messages_by_id(self, message_id: str) -> dict | None:
        cur = await self.conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,))
        row = await cur.fetchone()
        if not row:
            return None
        hydrated = await self._hydrate_messages([row])
        return hydrated[0] if hydrated else None

    async def clear_messages(self, room_id: str = settings.ROOM_ID) -> None:
        await self.conn.execute("DELETE FROM reactions WHERE message_id IN (SELECT id FROM messages WHERE room_id = ?)", (room_id,))
        await self.conn.execute("DELETE FROM poll_votes WHERE poll_id IN (SELECT id FROM polls WHERE room_id = ?)", (room_id,))
        await self.conn.execute("DELETE FROM polls WHERE room_id = ?", (room_id,))
        await self.conn.execute("DELETE FROM messages WHERE room_id = ?", (room_id,))
        await self.conn.commit()

    async def count_messages(self, room_id: str = settings.ROOM_ID) -> int:
        cur = await self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM messages WHERE room_id = ?",
            (room_id,),
        )
        row = await cur.fetchone()
        return int(row["cnt"]) if row else 0

    # ---- Reaction Operations ----
    async def toggle_reaction(self, message_id: str, user_id: str, emoji: str) -> dict[str, list[str]]:
        cur = await self.conn.execute(
            "SELECT 1 FROM reactions WHERE message_id = ? AND user_id = ? AND emoji = ?",
            (message_id, user_id, emoji),
        )
        exists = await cur.fetchone()
        if exists:
            await self.conn.execute(
                "DELETE FROM reactions WHERE message_id = ? AND user_id = ? AND emoji = ?",
                (message_id, user_id, emoji),
            )
        else:
            await self.conn.execute(
                "INSERT INTO reactions (message_id, user_id, emoji, created_at) VALUES (?, ?, ?, ?)",
                (message_id, user_id, emoji, time.time()),
            )
        await self.conn.commit()
        r_cur = await self.conn.execute(
            "SELECT user_id, emoji FROM reactions WHERE message_id = ?",
            (message_id,),
        )
        result: dict[str, list[str]] = {}
        for rr in await r_cur.fetchall():
            result.setdefault(rr["emoji"], []).append(rr["user_id"])
        return result

    # ---- Poll Operations ----
    async def create_poll(
        self,
        poll_id: str,
        room_id: str,
        message_id: str,
        question: str,
        options: list[str],
        allow_multiple: bool,
        created_by: str,
    ) -> dict:
        now = time.time()
        await self.conn.execute(
            """
            INSERT INTO polls (id, room_id, message_id, question, options_json, allow_multiple, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (poll_id, room_id, message_id, question, json.dumps(options), 1 if allow_multiple else 0, created_by, now),
        )
        await self.conn.commit()
        return await self.get_poll(poll_id)  # type: ignore

    async def get_poll(self, poll_id: str) -> dict | None:
        cur = await self.conn.execute("SELECT * FROM polls WHERE id = ?", (poll_id,))
        pr = await cur.fetchone()
        if not pr:
            return None
        v_cur = await self.conn.execute(
            "SELECT user_id, option_index FROM poll_votes WHERE poll_id = ?",
            (poll_id,),
        )
        votes_map: dict[int, list[str]] = {}
        for vr in await v_cur.fetchall():
            votes_map.setdefault(vr["option_index"], []).append(vr["user_id"])
        options = json.loads(pr["options_json"])
        return {
            "id": pr["id"],
            "message_id": pr["message_id"],
            "question": pr["question"],
            "allow_multiple": bool(pr["allow_multiple"]),
            "options": [
                {"index": idx, "text": opt, "votes": votes_map.get(idx, [])}
                for idx, opt in enumerate(options)
            ],
        }

    async def vote_poll(self, poll_id: str, user_id: str, option_index: int) -> dict | None:
        cur = await self.conn.execute("SELECT allow_multiple, options_json FROM polls WHERE id = ?", (poll_id,))
        pr = await cur.fetchone()
        if not pr:
            return None
        options = json.loads(pr["options_json"])
        if option_index < 0 or option_index >= len(options):
            return None

        v_cur = await self.conn.execute(
            "SELECT 1 FROM poll_votes WHERE poll_id = ? AND user_id = ? AND option_index = ?",
            (poll_id, user_id, option_index),
        )
        already = await v_cur.fetchone()
        if already:
            await self.conn.execute(
                "DELETE FROM poll_votes WHERE poll_id = ? AND user_id = ? AND option_index = ?",
                (poll_id, user_id, option_index),
            )
        else:
            if not pr["allow_multiple"]:
                await self.conn.execute(
                    "DELETE FROM poll_votes WHERE poll_id = ? AND user_id = ?",
                    (poll_id, user_id),
                )
            await self.conn.execute(
                "INSERT INTO poll_votes (poll_id, user_id, option_index, created_at) VALUES (?, ?, ?, ?)",
                (poll_id, user_id, option_index, time.time()),
            )
        await self.conn.commit()
        return await self.get_poll(poll_id)

    # ---- Events ----
    async def log_event(
        self,
        event_type: str,
        user_id: str | None = None,
        display_name: str | None = None,
        ip_address: str | None = None,
        detail: str | None = None,
    ) -> dict:
        now = time.time()
        cur = await self.conn.execute(
            """
            INSERT INTO events (event_type, user_id, display_name, ip_address, detail, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (event_type, user_id, display_name, ip_address, detail, now),
        )
        await self.conn.commit()
        return {
            "id": cur.lastrowid,
            "event_type": event_type,
            "user_id": user_id,
            "display_name": display_name,
            "ip_address": ip_address,
            "detail": detail,
            "created_at": now,
        }

    async def get_recent_events(self, limit: int = 100) -> list[dict]:
        cur = await self.conn.execute(
            "SELECT * FROM events ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        rows = await cur.fetchall()
        return [
            {
                "id": r["id"],
                "event_type": r["event_type"],
                "user_id": r["user_id"],
                "display_name": r["display_name"],
                "ip_address": r["ip_address"],
                "detail": r["detail"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]


db = Database()
