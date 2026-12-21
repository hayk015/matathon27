"""
Lightweight standalone monitoring agent for 4 GB RAM application laptops / remote servers.
Resilient to AI server disconnection: buffers/skips cleanly without impacting hosted apps.
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import time
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
import psutil

AGENT_DIR = Path(__file__).resolve().parent
ROOT_DIR = AGENT_DIR.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from monitoring_agent.lan_discovery import discover_recon_server


class LightweightAgent:
    def __init__(
        self,
        ai_server_url: str,
        api_key: str,
        client_id: str,
        client_type: str = "linux_windows_agent",
        app_telemetry_url: Optional[str] = None,
        interval_seconds: float = 2.0,
    ) -> None:
        self.ai_server_url = ai_server_url.rstrip("/")
        self.api_key = api_key
        self.client_id = client_id
        self.client_type = client_type
        self.app_telemetry_url = app_telemetry_url
        self.interval_seconds = interval_seconds
        self._prev_net = psutil.net_io_counters()
        self._prev_t = time.monotonic()
        psutil.cpu_percent(interval=None)

    def collect_payload(self) -> Dict[str, Any]:
        now_t = time.monotonic()
        dt = max(now_t - self._prev_t, 0.1)
        cur_net = psutil.net_io_counters()

        tx_delta = max(cur_net.bytes_sent - self._prev_net.bytes_sent, 0)
        rx_delta = max(cur_net.bytes_recv - self._prev_net.bytes_recv, 0)
        pkts = max(
            (cur_net.packets_sent - self._prev_net.packets_sent)
            + (cur_net.packets_recv - self._prev_net.packets_recv),
            0,
        )
        drops = max(
            (cur_net.dropin - self._prev_net.dropin)
            + (cur_net.dropout - self._prev_net.dropout)
            + (cur_net.errin - self._prev_net.errin)
            + (cur_net.errout - self._prev_net.errout),
            0,
        )
        self._prev_net = cur_net
        self._prev_t = now_t

        up_mbps = (tx_delta * 8.0) / (dt * 1_000_000.0)
        down_mbps = (rx_delta * 8.0) / (dt * 1_000_000.0)
        tp_mbps = up_mbps + down_mbps

        cap_mbps = 100.0
        iface_name = "default"
        for name, st in psutil.net_if_stats().items():
            if st.isup and "loopback" not in name.lower() and name.lower() != "lo":
                iface_name = name
                if st.speed and st.speed > 0:
                    cap_mbps = float(st.speed)
                break

        util_pct = min(100.0, (tp_mbps / max(cap_mbps, 1.0)) * 100.0)
        loss_pct = min(100.0, (drops / pkts) * 100.0) if pkts > 0 else 0.0

        try:
            conns = psutil.net_connections(kind="inet")
            active_conns = sum(1 for c in conns if c.status == "ESTABLISHED")
            q_len = sum(1 for c in conns if c.status in ("SYN_SENT", "SYN_RECV", "CLOSE_WAIT"))
        except (psutil.AccessDenied, OSError, RuntimeError):
            active_conns = 0
            q_len = 0

        vm = psutil.virtual_memory()
        cpu_pct = float(psutil.cpu_percent(interval=None))
        try:
            disk_pct = float(psutil.disk_usage("/").percent)
        except OSError:
            disk_pct = 0.0

        app_metrics: Dict[str, Any] = {"app_type": self.client_type}
        srv_extra: Dict[str, Any] = {}
        net_extra: Dict[str, Any] = {}

        if self.app_telemetry_url:
            try:
                resp = httpx.get(self.app_telemetry_url, timeout=1.2)
                if resp.status_code == 200:
                    app_data = resp.json()
                    app_metrics.update(app_data.get("application", {}))
                    srv_extra.update(app_data.get("server", {}))
                    net_extra.update(app_data.get("network", {}))
            except Exception:
                pass

        return {
            "client_id": self.client_id,
            "client_type": self.client_type,
            "is_synthetic": False,
            "network": {
                "bandwidth_utilization_pct": round(util_pct, 3),
                "upload_mbps": round(up_mbps, 4),
                "download_mbps": round(down_mbps, 4),
                "available_bandwidth_mbps": round(max(0.0, cap_mbps - tp_mbps), 3),
                "link_capacity_mbps": cap_mbps,
                "packet_loss_pct": round(loss_pct, 4),
                "latency_ms": float(net_extra.get("latency_ms", 1.5)),
                "jitter_ms": float(net_extra.get("jitter_ms", 0.2)),
                "throughput_mbps": round(tp_mbps, 4),
                "active_connections": max(active_conns, int(net_extra.get("active_connections", 0))),
                "network_queue_length": q_len,
                "traffic_burst_ratio": 1.0,
                "connection_failures": int(net_extra.get("connection_failures", 0)),
                "interface_utilization_pct": round(util_pct, 3),
                "interface_name": iface_name,
            },
            "server": {
                "cpu_utilization_pct": round(cpu_pct, 2),
                "ram_utilization_pct": round(float(vm.percent), 2),
                "ram_used_mb": round(vm.used / (1024 * 1024), 2),
                "ram_total_mb": round(vm.total / (1024 * 1024), 2),
                "disk_utilization_pct": round(disk_pct, 2),
                "active_processes": len(psutil.pids()),
                "request_count": int(srv_extra.get("request_count", 0)),
                "requests_per_second": float(srv_extra.get("requests_per_second", 0.0)),
                "server_response_time_ms": float(srv_extra.get("server_response_time_ms", 0.0)),
                "request_timeout_rate_pct": float(srv_extra.get("request_timeout_rate_pct", 0.0)),
                "db_response_time_ms": float(srv_extra.get("db_response_time_ms", 0.0)),
                "db_pool_usage_pct": float(srv_extra.get("db_pool_usage_pct", 0.0)),
                "app_error_rate_pct": float(srv_extra.get("app_error_rate_pct", 0.0)),
            },
            "application": app_metrics,
        }

    def run_forever(self) -> None:
        headers = {"X-API-Key": self.api_key}
        print(f"[RECON Agent] Client '{self.client_id}' reporting to {self.ai_server_url} every {self.interval_seconds}s")
        while True:
            payload = self.collect_payload()
            try:
                resp = httpx.post(
                    f"{self.ai_server_url}/api/telemetry/ingest",
                    json=payload,
                    headers=headers,
                    timeout=3.0,
                )
                if resp.status_code >= 400:
                    print(f"[RECON Agent] Telemetry rejected ({resp.status_code}): {resp.text[:120]}")
            except Exception as exc:
                print(f"[RECON Agent] AI server unreachable ({exc}); hosted app unaffected, retrying...")
            time.sleep(self.interval_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description="RECON AI Lightweight Monitoring Agent")
    parser.add_argument("--server", default=os.environ.get("RECON_AI_SERVER", ""), help="AI server URL (e.g. http://192.168.1.50:8000)")
    parser.add_argument("--api-key", default=os.environ.get("RECON_API_KEY", "recon-agent-operator-key"))
    parser.add_argument("--client-id", default=f"agent-{socket.gethostname()}")
    parser.add_argument("--client-type", default="linux_windows_agent")
    parser.add_argument("--app-url", default=None, help="Optional local app telemetry endpoint (e.g. http://127.0.0.1:8100/metrics/recon)")
    parser.add_argument("--interval", type=float, default=2.0)
    args = parser.parse_args()

    server_url = args.server
    if not server_url:
        print("[RECON Agent] Discovering RECON AI server on LAN/Wi-Fi...")
        server_url = discover_recon_server() or "http://127.0.0.1:8000"
    agent = LightweightAgent(
        ai_server_url=server_url,
        api_key=args.api_key,
        client_id=args.client_id,
        client_type=args.client_type,
        app_telemetry_url=args.app_url,
        interval_seconds=args.interval,
    )
    agent.run_forever()


if __name__ == "__main__":
    main()
