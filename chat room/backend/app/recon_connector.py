"""
Optional, non-blocking RECON AI telemetry connector for NetPulse Group Chat.
NetPulse Group Chat operates independently: if RECON AI is offline, disconnected,
or disabled, all chat features continue running normally without errors or blocking.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import time
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from .config import settings
from .metrics import metrics
from .ws_manager import ws_manager

try:
    import psutil  # type: ignore

    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False


def discover_recon_ai_url(port: int = 39810, timeout: float = 1.0) -> Optional[str]:
    """Broadcast UDP LAN discovery packet on Wi-Fi/LAN to locate RECON AI server."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(timeout)
    try:
        sock.sendto(b"RECON_AI_DISCOVER", ("255.255.255.255", port))
        data, addr = sock.recvfrom(1024)
        payload = json.loads(data.decode("utf-8"))
        if payload.get("service") == "RECON_AI":
            api_port = int(payload.get("api_port", 8001))
            return f"http://{addr[0]}:{api_port}"
    except (OSError, ValueError, KeyError):
        return None
    finally:
        sock.close()
    return None


class ReconTelemetryConnector:
    def __init__(self) -> None:
        self.enabled: bool = settings.RECON_AI_ENABLED
        self.ai_server_url: str = settings.RECON_AI_URL
        self.api_key: str = settings.RECON_AI_API_KEY
        self.client_id: str = settings.RECON_CLIENT_ID
        self.interval_sec: float = max(1.0, settings.RECON_PUSH_INTERVAL_SEC)
        self.last_push_status: str = "idle"
        self.last_push_at: Optional[str] = None
        self._task: Optional[asyncio.Task] = None
        self._prev_bytes_in: int = 0
        self._prev_bytes_out: int = 0
        self._prev_ts: float = time.monotonic()
        self._prev_nic = psutil.net_io_counters() if HAS_PSUTIL else None
        if HAS_PSUTIL:
            psutil.cpu_percent(interval=None)

    def _resolve_target_url(self) -> str:
        if not self.ai_server_url or self.ai_server_url.lower() == "auto":
            discovered = discover_recon_ai_url(port=settings.RECON_LAN_DISCOVERY_PORT)
            if discovered:
                self.ai_server_url = discovered
        return (self.ai_server_url or "http://127.0.0.1:8001").rstrip("/")

    def build_telemetry_payload(self) -> dict[str, Any]:
        snap = metrics.snapshot(ws_manager.active_count)
        now_t = time.monotonic()
        dt = max(now_t - self._prev_ts, 0.1)

        chat_rx_delta = max(0, snap["total_bytes_in"] - self._prev_bytes_in)
        chat_tx_delta = max(0, snap["total_bytes_out"] - self._prev_bytes_out)
        self._prev_bytes_in = snap["total_bytes_in"]
        self._prev_bytes_out = snap["total_bytes_out"]
        self._prev_ts = now_t

        chat_down_mbps = (chat_rx_delta * 8.0) / (dt * 1_000_000.0)
        chat_up_mbps = (chat_tx_delta * 8.0) / (dt * 1_000_000.0)

        cpu_pct = 0.0
        ram_pct = 0.0
        ram_used_mb = 0.0
        ram_total_mb = 0.0
        disk_pct = 0.0
        proc_count = 0
        nic_up_mbps = chat_up_mbps
        nic_down_mbps = chat_down_mbps
        cap_mbps = 100.0
        packet_loss_pct = 0.0
        iface_name = "netpulse-ws"

        if HAS_PSUTIL:
            cpu_pct = float(psutil.cpu_percent(interval=None))
            vm = psutil.virtual_memory()
            ram_pct = float(vm.percent)
            ram_used_mb = vm.used / (1024 * 1024)
            ram_total_mb = vm.total / (1024 * 1024)
            proc_count = len(psutil.pids())
            try:
                disk_pct = float(psutil.disk_usage("/").percent)
            except OSError:
                disk_pct = 0.0

            cur_nic = psutil.net_io_counters()
            if self._prev_nic is not None:
                tx_d = max(0, cur_nic.bytes_sent - self._prev_nic.bytes_sent)
                rx_d = max(0, cur_nic.bytes_recv - self._prev_nic.bytes_recv)
                pkts = max(
                    0,
                    (cur_nic.packets_sent - self._prev_nic.packets_sent)
                    + (cur_nic.packets_recv - self._prev_nic.packets_recv),
                )
                drops = max(
                    0,
                    (cur_nic.dropin - self._prev_nic.dropin)
                    + (cur_nic.dropout - self._prev_nic.dropout)
                    + (cur_nic.errin - self._prev_nic.errin)
                    + (cur_nic.errout - self._prev_nic.errout),
                )
                nic_up_mbps = max(chat_up_mbps, (tx_d * 8.0) / (dt * 1_000_000.0))
                nic_down_mbps = max(chat_down_mbps, (rx_d * 8.0) / (dt * 1_000_000.0))
                if pkts > 0:
                    packet_loss_pct = min(100.0, (drops / pkts) * 100.0)
            self._prev_nic = cur_nic

            for name, st in psutil.net_if_stats().items():
                if st.isup and "loopback" not in name.lower() and name.lower() != "lo":
                    iface_name = name
                    if st.speed and st.speed > 0:
                        cap_mbps = float(st.speed)
                    break

        tp_mbps = nic_up_mbps + nic_down_mbps
        util_pct = min(100.0, (tp_mbps / max(cap_mbps, 1.0)) * 100.0)
        mps = float(snap["messages_per_second"])
        active_users = int(ws_manager.active_count)
        total_msgs = max(1, int(snap["total_messages_in"]))

        return {
            "client_id": self.client_id,
            "client_type": "group_chat",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "is_synthetic": False,
            "network": {
                "bandwidth_utilization_pct": round(util_pct, 3),
                "upload_mbps": round(nic_up_mbps, 4),
                "download_mbps": round(nic_down_mbps, 4),
                "available_bandwidth_mbps": round(max(0.0, cap_mbps - tp_mbps), 3),
                "link_capacity_mbps": cap_mbps,
                "packet_loss_pct": round(packet_loss_pct, 4),
                "latency_ms": float(snap["avg_delivery_latency_ms"]),
                "jitter_ms": float(snap["jitter_ms"]),
                "throughput_mbps": round(tp_mbps, 4),
                "active_connections": active_users,
                "network_queue_length": len(ws_manager.typing_users),
                "traffic_burst_ratio": round(max(1.0, mps / 5.0), 3),
                "connection_failures": int(snap["failed_connections"]),
                "interface_utilization_pct": round(util_pct, 3),
                "interface_name": iface_name,
            },
            "server": {
                "cpu_utilization_pct": round(cpu_pct, 2),
                "ram_utilization_pct": round(ram_pct, 2),
                "ram_used_mb": round(ram_used_mb, 2),
                "ram_total_mb": round(ram_total_mb, 2),
                "disk_utilization_pct": round(disk_pct, 2),
                "active_processes": proc_count,
                "request_count": int(snap["total_messages_in"]),
                "requests_per_second": mps,
                "server_response_time_ms": float(snap["avg_http_response_ms"]),
                "request_timeout_rate_pct": 0.0,
                "db_response_time_ms": 0.0,
                "db_pool_usage_pct": 0.0,
                "app_error_rate_pct": round((int(snap["failed_connections"]) / total_msgs) * 100.0, 3),
            },
            "application": {
                "app_type": "group_chat",
                "incoming_http_requests": int(snap["total_messages_in"]),
                "request_response_time_ms": float(snap["avg_http_response_ms"]),
                "concurrent_users": active_users,
                "api_latency_ms": float(snap["avg_delivery_latency_ms"]),
                "failed_requests": int(snap["failed_connections"]),
                "custom_metrics": {
                    "active_users": active_users,
                    "websocket_connections": active_users,
                    "messages_per_second": mps,
                    "avg_message_size_bytes": float(snap["avg_message_size_bytes"]),
                    "total_messages_in": int(snap["total_messages_in"]),
                    "total_messages_out": int(snap["total_messages_out"]),
                    "traffic_volume_bytes": int(snap["total_bytes_in"] + snap["total_bytes_out"]),
                    "reconnection_events": int(snap["total_reconnections"]),
                    "failed_connections": int(snap["failed_connections"]),
                    "ai_reporting_enabled": self.enabled,
                    "last_push_status": self.last_push_status,
                },
            },
        }

    async def _loop(self) -> None:
        async with httpx.AsyncClient(timeout=2.5) as client:
            while True:
                await asyncio.sleep(self.interval_sec)
                if not self.enabled:
                    self.last_push_status = "disconnected"
                    continue
                target = self._resolve_target_url()
                payload = self.build_telemetry_payload()
                try:
                    resp = await client.post(
                        f"{target}/api/telemetry/ingest",
                        json=payload,
                        headers={"X-API-Key": self.api_key},
                    )
                    self.last_push_status = f"connected:{resp.status_code}"
                    self.last_push_at = datetime.now(timezone.utc).isoformat()
                except Exception:
                    # Non-blocking: NetPulse Group Chat continues running normally
                    self.last_push_status = "ai_unreachable_chat_healthy"

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass


recon_connector = ReconTelemetryConnector()
