"""
NetPulse Group Chat — First Experimental Client for RECON AI.
Runs completely independently on the application machine (4 GB RAM target).
AI failure or disconnection NEVER interrupts group chat functionality.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Deque, Dict, Optional, Set

import httpx
import psutil
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from pydantic import BaseModel


class ChatMetricsTracker:
    def __init__(self) -> None:
        self.active_users: Dict[str, WebSocket] = {}
        self.ws_connections: int = 0
        self.total_messages: int = 0
        self.failed_connections: int = 0
        self.reconnections: int = 0
        self.seen_users: Set[str] = set()
        self.msg_timestamps: Deque[float] = deque(maxlen=2000)
        self.msg_sizes: Deque[int] = deque(maxlen=500)
        self.delivery_latencies_ms: Deque[float] = deque(maxlen=500)
        self.bytes_volume_window: Deque[tuple[float, int]] = deque(maxlen=2000)
        self.ai_reporting_enabled: bool = True
        self.ai_server_url: str = os.environ.get("RECON_AI_SERVER", "http://127.0.0.1:8000")
        self.ai_api_key: str = os.environ.get("RECON_API_KEY", "recon-agent-operator-key")
        self.last_ai_push_status: str = "idle"
        self._prev_net = psutil.net_io_counters()
        self._prev_t = time.monotonic()

    def snapshot(self) -> Dict[str, Any]:
        now = time.monotonic()
        cutoff = now - 10.0
        while self.msg_timestamps and self.msg_timestamps[0] < cutoff:
            self.msg_timestamps.popleft()
        while self.bytes_volume_window and self.bytes_volume_window[0][0] < cutoff:
            self.bytes_volume_window.popleft()

        mps = len(self.msg_timestamps) / 10.0
        avg_size = statistics.mean(self.msg_sizes) if self.msg_sizes else 0.0
        avg_lat = statistics.mean(self.delivery_latencies_ms) if self.delivery_latencies_ms else 1.5
        bytes_10s = sum(b for _, b in self.bytes_volume_window)
        app_tp_mbps = (bytes_10s * 8.0) / (10.0 * 1_000_000.0)

        dt = max(now - self._prev_t, 0.1)
        cur = psutil.net_io_counters()
        up_mbps = max(cur.bytes_sent - self._prev_net.bytes_sent, 0) * 8.0 / (dt * 1_000_000.0)
        down_mbps = max(cur.bytes_recv - self._prev_net.bytes_recv, 0) * 8.0 / (dt * 1_000_000.0)
        self._prev_net = cur
        self._prev_t = now

        tp_mbps = max(app_tp_mbps, up_mbps + down_mbps)
        vm = psutil.virtual_memory()
        cpu = float(psutil.cpu_percent(interval=None))

        return {
            "client_id": "netpulse-group-chat",
            "client_type": "group_chat",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "is_synthetic": False,
            "network": {
                "bandwidth_utilization_pct": round(min(100.0, (tp_mbps / 100.0) * 100.0), 3),
                "upload_mbps": round(up_mbps, 4),
                "download_mbps": round(down_mbps, 4),
                "available_bandwidth_mbps": round(max(0.0, 100.0 - tp_mbps), 3),
                "link_capacity_mbps": 100.0,
                "packet_loss_pct": 0.0,
                "latency_ms": round(avg_lat, 3),
                "jitter_ms": round(
                    statistics.stdev(self.delivery_latencies_ms) if len(self.delivery_latencies_ms) >= 2 else 0.1,
                    3,
                ),
                "throughput_mbps": round(tp_mbps, 4),
                "active_connections": self.ws_connections,
                "network_queue_length": max(0, self.ws_connections - len(self.active_users)),
                "traffic_burst_ratio": round(max(1.0, mps / 5.0), 2),
                "connection_failures": self.failed_connections,
                "interface_utilization_pct": round(min(100.0, (tp_mbps / 100.0) * 100.0), 3),
                "interface_name": "chat-ws",
            },
            "server": {
                "cpu_utilization_pct": round(cpu, 2),
                "ram_utilization_pct": round(float(vm.percent), 2),
                "ram_used_mb": round(vm.used / (1024 * 1024), 2),
                "ram_total_mb": round(vm.total / (1024 * 1024), 2),
                "active_processes": len(psutil.pids()),
                "request_count": self.total_messages,
                "requests_per_second": round(mps, 3),
                "server_response_time_ms": round(avg_lat, 3),
                "app_error_rate_pct": round((self.failed_connections / max(self.total_messages, 1)) * 100.0, 3),
            },
            "application": {
                "app_type": "group_chat",
                "incoming_http_requests": self.total_messages,
                "request_response_time_ms": round(avg_lat, 3),
                "concurrent_users": len(self.active_users),
                "api_latency_ms": round(avg_lat, 3),
                "failed_requests": self.failed_connections,
                "custom_metrics": {
                    "active_users": len(self.active_users),
                    "websocket_connections": self.ws_connections,
                    "messages_per_second": round(mps, 3),
                    "avg_message_size_bytes": round(avg_size, 1),
                    "total_messages": self.total_messages,
                    "reconnection_events": self.reconnections,
                    "failed_connections": self.failed_connections,
                    "ai_reporting_enabled": self.ai_reporting_enabled,
                    "last_ai_push_status": self.last_ai_push_status,
                },
            },
        }


@asynccontextmanager
async def chat_lifespan(app: FastAPI):
    task = asyncio.create_task(_background_ai_reporter())
    try:
        yield
    finally:
        task.cancel()


tracker = ChatMetricsTracker()
app = FastAPI(title="NetPulse Group Chat (Independent Experimental Client)", lifespan=chat_lifespan)


class MonitoringControl(BaseModel):
    enabled: bool
    ai_server_url: Optional[str] = None
    api_key: Optional[str] = None


@app.get("/", response_class=HTMLResponse)
async def chat_ui() -> str:
    return """
    <!doctype html>
    <html><head><title>NetPulse Group Chat</title>
    <style>body{font-family:Segoe UI,sans-serif;max-width:760px;margin:24px auto;background:#f8fafc;color:#0f172a}
    .card{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:18px;margin-bottom:16px}
    #log{height:280px;overflow-y:auto;border:1px solid #cbd5e1;border-radius:8px;padding:10px;background:#fff}
    input,button{padding:8px 12px;border-radius:8px;border:1px solid #cbd5e1}
    button{background:#0284c7;color:#fff;border:none;cursor:pointer}</style></head>
    <body>
    <div class="card"><h2>NetPulse Group Chat</h2>
    <p>Independent experimental client. Works normally even if RECON AI is offline or disconnected.</p>
    <input id="user" placeholder="Username" value="participant-1"/>
    <button onclick="connect()">Connect</button></div>
    <div class="card"><div id="log"></div><br/>
    <input id="msg" placeholder="Type message..." style="width:75%"/>
    <button onclick="sendMsg()">Send</button></div>
    <script>
    let ws=null;
    function connect(){
      const u=document.getElementById('user').value||'anon';
      ws=new WebSocket((location.protocol==='https:'?'wss':'ws')+'://'+location.host+'/ws/'+encodeURIComponent(u));
      ws.onmessage=e=>{const d=document.getElementById('log');d.innerHTML+='<div>'+e.data+'</div>';d.scrollTop=d.scrollHeight;};
    }
    function sendMsg(){if(ws&&ws.readyState===1){ws.send(JSON.stringify({text:document.getElementById('msg').value,sent_ts:Date.now()}));document.getElementById('msg').value='';}}
    </script></body></html>
    """


@app.get("/health")
async def health() -> Dict[str, Any]:
    return {"status": "ok", "service": "netpulse_group_chat", "active_users": len(tracker.active_users)}


@app.get("/metrics/recon")
async def export_metrics() -> Dict[str, Any]:
    """Read-only telemetry endpoint that RECON AI or local agent can pull or disconnect at any time."""
    return tracker.snapshot()


@app.post("/monitoring/control")
async def control_monitoring(cfg: MonitoringControl) -> Dict[str, Any]:
    """Disconnect or reconnect background AI telemetry without affecting chat."""
    tracker.ai_reporting_enabled = cfg.enabled
    if cfg.ai_server_url:
        tracker.ai_server_url = cfg.ai_server_url.rstrip("/")
    if cfg.api_key:
        tracker.ai_api_key = cfg.api_key
    return {
        "ai_reporting_enabled": tracker.ai_reporting_enabled,
        "ai_server_url": tracker.ai_server_url,
        "chat_status": "unaffected_running",
    }


@app.websocket("/ws/{username}")
async def websocket_chat(ws: WebSocket, username: str) -> None:
    await ws.accept()
    if username in tracker.seen_users:
        tracker.reconnections += 1
    tracker.seen_users.add(username)
    tracker.active_users[username] = ws
    tracker.ws_connections = len(tracker.active_users)
    try:
        while True:
            raw = await ws.receive_text()
            recv_t = time.perf_counter()
            now_wall = time.monotonic()
            tracker.total_messages += 1
            tracker.msg_timestamps.append(now_wall)
            msg_bytes = len(raw.encode("utf-8"))
            tracker.msg_sizes.append(msg_bytes)
            tracker.bytes_volume_window.append((now_wall, msg_bytes * max(1, len(tracker.active_users))))

            try:
                data = json.loads(raw)
                text = str(data.get("text", raw))
            except ValueError:
                text = raw

            broadcast_payload = json.dumps({"sender": username, "text": text, "bytes": msg_bytes})
            dead = []
            for uname, peer in list(tracker.active_users.items()):
                try:
                    await peer.send_text(broadcast_payload)
                except Exception:
                    dead.append(uname)
            for uname in dead:
                tracker.active_users.pop(uname, None)
                tracker.failed_connections += 1

            delivery_ms = (time.perf_counter() - recv_t) * 1000.0
            tracker.delivery_latencies_ms.append(delivery_ms)
            tracker.ws_connections = len(tracker.active_users)
    except WebSocketDisconnect:
        tracker.active_users.pop(username, None)
        tracker.ws_connections = len(tracker.active_users)
    except Exception:
        tracker.failed_connections += 1
        tracker.active_users.pop(username, None)
        tracker.ws_connections = len(tracker.active_users)


async def _background_ai_reporter() -> None:
    """Lightweight non-blocking background telemetry sender; failures never disrupt chat."""
    async with httpx.AsyncClient(timeout=2.5) as client:
        while True:
            await asyncio.sleep(2.0)
            if not tracker.ai_reporting_enabled:
                tracker.last_ai_push_status = "disconnected_by_user"
                continue
            snap = tracker.snapshot()
            try:
                resp = await client.post(
                    f"{tracker.ai_server_url}/api/telemetry/ingest",
                    json=snap,
                    headers={"X-API-Key": tracker.ai_api_key},
                )
                tracker.last_ai_push_status = f"ok:{resp.status_code}"
            except Exception:
                tracker.last_ai_push_status = "ai_unreachable_chat_healthy"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NetPulse Group Chat Experimental Client")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--ai-server", default=os.environ.get("RECON_AI_SERVER", "http://127.0.0.1:8000"))
    parser.add_argument("--no-ai", action="store_true", help="Start chat with AI telemetry disabled")
    args = parser.parse_args()
    tracker.ai_server_url = args.ai_server.rstrip("/")
    tracker.ai_reporting_enabled = not args.no_ai
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
