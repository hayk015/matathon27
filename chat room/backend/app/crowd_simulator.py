import asyncio
import json
import os
import random
import time
from typing import Any, Dict, List, Optional

import httpx
import websockets

from .config import settings

BOT_MESSAGES = [
    "Monitoring packet latency across edge node.",
    "Checking WebSocket frame throughput under load.",
    "Simulating burst user session in group room.",
    "Testing RECON AI congestion prediction window.",
    "Measuring queue depth and server CPU utilization.",
    "Validating real-time message delivery stability.",
]


class CrowdSimulator:
    """Manages real internal WebSocket AI bot participants for live load/congestion demos."""

    def __init__(self) -> None:
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._running = False
        self._bots = 0
        self._active_bots = 0
        self._duration_sec = 0.0
        self._rate_hz = 1.0
        self._message_bytes = 128
        self._messages_sent = 0
        self._failed_bots = 0
        self._started_at = 0.0

    def _local_port(self) -> int:
        raw = os.getenv("PORT") or str(settings.PORT)
        try:
            return int(raw)
        except ValueError:
            return settings.PORT

    def status(self) -> Dict[str, Any]:
        remaining = 0.0
        if self._running and self._started_at > 0:
            remaining = max(0.0, (self._started_at + self._duration_sec) - time.time())
        return {
            "running": self._running,
            "bots": self._bots,
            "active_bots": self._active_bots,
            "duration_sec": self._duration_sec,
            "remaining_sec": round(remaining, 1),
            "rate_hz": self._rate_hz,
            "message_bytes": self._message_bytes,
            "messages_sent": self._messages_sent,
            "failed_bots": self._failed_bots,
        }

    async def start(
        self,
        bots: int = 12,
        duration_sec: float = 20.0,
        rate_hz: float = 1.0,
        message_bytes: int = 160,
    ) -> Dict[str, Any]:
        if self._running:
            await self.stop()

        self._stop_event = asyncio.Event()
        self._running = True
        self._bots = max(1, min(50, int(bots)))
        self._active_bots = 0
        self._duration_sec = max(5.0, min(120.0, float(duration_sec)))
        self._rate_hz = max(0.2, min(2.0, float(rate_hz)))
        self._message_bytes = max(32, min(1500, int(message_bytes)))
        self._messages_sent = 0
        self._failed_bots = 0
        self._started_at = time.time()

        self._task = asyncio.create_task(self._run_crowd())
        return self.status()

    async def stop(self) -> Dict[str, Any]:
        self._stop_event.set()
        if self._task and not self._task.done():
            try:
                await asyncio.wait_for(self._task, timeout=3.0)
            except asyncio.TimeoutError:
                self._task.cancel()
        self._running = False
        self._active_bots = 0
        return self.status()

    async def _run_crowd(self) -> None:
        port = self._local_port()
        base_http = f"http://127.0.0.1:{port}"
        base_ws = f"ws://127.0.0.1:{port}/ws/{settings.ROOM_ID}"

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                tasks = [
                    asyncio.create_task(self._bot_worker(client, base_http, base_ws, i))
                    for i in range(1, self._bots + 1)
                ]
                await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            self._running = False
            self._active_bots = 0

    async def _bot_worker(
        self,
        client: httpx.AsyncClient,
        base_http: str,
        base_ws: str,
        idx: int,
    ) -> None:
        display_name = f"AI-Bot-{idx:02d}"
        user_id = f"ai-bot-{idx:02d}"
        try:
            resp = await client.post(
                f"{base_http}/api/chat/join",
                json={"display_name": display_name, "avatar": "🤖", "user_id": user_id},
            )
            if resp.status_code != 200:
                self._failed_bots += 1
                return
            joined_user_id = resp.json()["user"]["id"]
        except Exception:
            self._failed_bots += 1
            return

        interval = 1.0 / self._rate_hz
        end_monotonic = time.monotonic() + self._duration_sec
        base_text = random.choice(BOT_MESSAGES)
        pad_len = max(0, self._message_bytes - len(base_text) - 8)
        pad = (" " + "." * pad_len) if pad_len > 0 else ""

        try:
            async with websockets.connect(
                f"{base_ws}?user_id={joined_user_id}",
                open_timeout=5.0,
            ) as ws:
                self._active_bots += 1

                async def drain() -> None:
                    try:
                        while not self._stop_event.is_set() and time.monotonic() < end_monotonic:
                            await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except Exception:
                        pass

                drain_task = asyncio.create_task(drain())
                await asyncio.sleep(random.uniform(0.0, min(0.5, interval)))

                seq = 0
                while not self._stop_event.is_set() and time.monotonic() < end_monotonic:
                    seq += 1
                    payload = {
                        "type": "message",
                        "content": f"[#{seq}] {base_text}{pad}",
                    }
                    await ws.send(json.dumps(payload))
                    self._messages_sent += 1
                    await asyncio.sleep(interval)

                drain_task.cancel()
        except Exception:
            self._failed_bots += 1
        finally:
            self._active_bots = max(0, self._active_bots - 1)


crowd_simulator = CrowdSimulator()
