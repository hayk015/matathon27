"""
Controlled WebSocket traffic generator for NetPulse Group Chat.
Runs N simultaneous real WebSocket participants (default 12, >= 10 target) with configurable
message rate and message payload size to generate genuine network and application telemetry.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from typing import List

import websockets


async def participant_task(
    uri_base: str,
    user_idx: int,
    duration_sec: float,
    rate_hz: float,
    msg_bytes: int,
    latencies: List[float],
    failures: List[int],
) -> None:
    username = f"load-user-{user_idx}"
    payload_pad = "x" * max(1, msg_bytes - 48)
    end_t = time.monotonic() + duration_sec
    interval = 1.0 / max(rate_hz, 0.1)
    try:
        async with websockets.connect(f"{uri_base}/ws/{username}", open_timeout=5.0) as ws:
            async def reader() -> None:
                try:
                    while time.monotonic() < end_t:
                        await asyncio.wait_for(ws.recv(), timeout=1.0)
                except Exception:
                    pass

            read_task = asyncio.create_task(reader())
            while time.monotonic() < end_t:
                t0 = time.perf_counter()
                msg = json.dumps({"text": payload_pad, "seq": int(t0 * 1000)})
                await ws.send(msg)
                latencies.append((time.perf_counter() - t0) * 1000.0)
                await asyncio.sleep(interval)
            read_task.cancel()
    except Exception:
        failures.append(1)


async def run_load_experiment(
    ws_url: str = "ws://127.0.0.1:8100",
    users: int = 12,
    duration_sec: float = 10.0,
    rate_hz: float = 2.0,
    msg_bytes: int = 512,
) -> dict:
    latencies: List[float] = []
    failures: List[int] = []
    tasks = [
        asyncio.create_task(
            participant_task(ws_url, i, duration_sec, rate_hz, msg_bytes, latencies, failures)
        )
        for i in range(1, users + 1)
    ]
    await asyncio.gather(*tasks)
    return {
        "users": users,
        "duration_sec": duration_sec,
        "rate_hz_per_user": rate_hz,
        "message_size_bytes": msg_bytes,
        "messages_sent": len(latencies),
        "failed_sessions": len(failures),
        "avg_send_latency_ms": round(statistics.mean(latencies), 3) if latencies else 0.0,
        "max_send_latency_ms": round(max(latencies), 3) if latencies else 0.0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NetPulse Group Chat Load Generator")
    parser.add_argument("--ws-url", default="ws://127.0.0.1:8100")
    parser.add_argument("--users", type=int, default=12)
    parser.add_argument("--duration", type=float, default=10.0)
    parser.add_argument("--rate", type=float, default=2.0)
    parser.add_argument("--size", type=int, default=512)
    args = parser.parse_args()
    summary = asyncio.run(
        run_load_experiment(args.ws_url, args.users, args.duration, args.rate, args.size)
    )
    print(json.dumps(summary, indent=2))
