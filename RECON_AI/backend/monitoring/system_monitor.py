"""Real OS, network interface, and socket probe telemetry collector using psutil."""

from __future__ import annotations

import socket
import statistics
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Deque, Dict, Optional, Tuple

import psutil

from backend.monitoring.schemas import (
    ApplicationMetrics,
    NetworkMetrics,
    ServerMetrics,
    TelemetryPayload,
)


def _measure_tcp_rtt_ms(host: str, port: int, timeout: float = 0.5) -> Tuple[float, bool]:
    """Measure real TCP connect round-trip time in milliseconds. Returns (rtt_ms, failed)."""
    start = time.perf_counter()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        elapsed = (time.perf_counter() - start) * 1000.0
        return round(elapsed, 3), False
    except OSError:
        elapsed = (time.perf_counter() - start) * 1000.0
        return round(elapsed, 3), True
    finally:
        sock.close()


class LiveSystemMonitor:
    """Lightweight continuous collector for local AI/server hardware & network metrics."""

    def __init__(
        self,
        client_id: str = "ai-server-local",
        probe_target: Optional[Tuple[str, int]] = None,
    ) -> None:
        self.client_id = client_id
        self.probe_target = probe_target
        self._lock = threading.Lock()
        self._prev_net = psutil.net_io_counters()
        self._prev_time = time.monotonic()
        self._throughput_history: Deque[float] = deque(maxlen=30)
        self._rtt_history: Deque[float] = deque(maxlen=15)
        self._last_snapshot: Optional[TelemetryPayload] = None
        # Warm up cpu_percent delta
        psutil.cpu_percent(interval=None)

    def _detect_primary_interface(self) -> Tuple[str, float]:
        stats = psutil.net_if_stats()
        per_nic = psutil.net_io_counters(pernic=True)
        best_name = "default"
        best_bytes = -1
        best_speed = 100.0
        for name, nic_stat in stats.items():
            if not nic_stat.isup:
                continue
            low = name.lower()
            if "loopback" in low or low == "lo":
                continue
            io = per_nic.get(name)
            total_bytes = (io.bytes_sent + io.bytes_recv) if io else 0
            if total_bytes > best_bytes:
                best_bytes = total_bytes
                best_name = name
                best_speed = float(nic_stat.speed) if nic_stat.speed and nic_stat.speed > 0 else 100.0
        return best_name, best_speed

    def collect_once(self) -> TelemetryPayload:
        with self._lock:
            now_mono = time.monotonic()
            dt = max(now_mono - self._prev_time, 0.1)
            cur_net = psutil.net_io_counters()

            bytes_sent_delta = max(cur_net.bytes_sent - self._prev_net.bytes_sent, 0)
            bytes_recv_delta = max(cur_net.bytes_recv - self._prev_net.bytes_recv, 0)
            packets_delta = max(
                (cur_net.packets_sent - self._prev_net.packets_sent)
                + (cur_net.packets_recv - self._prev_net.packets_recv),
                0,
            )
            drop_delta = max(
                (cur_net.dropin - self._prev_net.dropin)
                + (cur_net.dropout - self._prev_net.dropout),
                0,
            )
            err_delta = max(
                (cur_net.errin - self._prev_net.errin)
                + (cur_net.errout - self._prev_net.errout),
                0,
            )

            self._prev_net = cur_net
            self._prev_time = now_mono

            upload_mbps = (bytes_sent_delta * 8.0) / (dt * 1_000_000.0)
            download_mbps = (bytes_recv_delta * 8.0) / (dt * 1_000_000.0)
            throughput_mbps = upload_mbps + download_mbps

            iface_name, link_capacity_mbps = self._detect_primary_interface()
            util_pct = min(100.0, (throughput_mbps / max(link_capacity_mbps, 1.0)) * 100.0)
            avail_mbps = max(0.0, link_capacity_mbps - throughput_mbps)

            if packets_delta > 0:
                packet_loss_pct = min(100.0, ((drop_delta + err_delta) / packets_delta) * 100.0)
            else:
                packet_loss_pct = 0.0

            self._throughput_history.append(throughput_mbps)
            avg_tp = statistics.mean(self._throughput_history) if self._throughput_history else throughput_mbps
            burst_ratio = (throughput_mbps / avg_tp) if avg_tp > 0.01 else 1.0

            # Real socket connections count
            try:
                conns = psutil.net_connections(kind="inet")
                active_conns = sum(1 for c in conns if c.status == "ESTABLISHED")
                queue_est = sum(1 for c in conns if c.status in ("SYN_SENT", "SYN_RECV", "CLOSE_WAIT"))
            except (psutil.AccessDenied, OSError, RuntimeError):
                active_conns = 0
                queue_est = 0

            # Real latency probe if target configured, else measure local loopback socket time
            conn_failures = 0
            if self.probe_target:
                rtt_ms, failed = _measure_tcp_rtt_ms(self.probe_target[0], self.probe_target[1])
                if failed:
                    conn_failures = 1
            else:
                # Measure real local OS loopback resolution/socket creation time
                t0 = time.perf_counter()
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.close()
                rtt_ms = round((time.perf_counter() - t0) * 1000.0, 3)

            self._rtt_history.append(rtt_ms)
            if len(self._rtt_history) >= 2:
                diffs = [abs(self._rtt_history[i] - self._rtt_history[i - 1]) for i in range(1, len(self._rtt_history))]
                jitter_ms = round(statistics.mean(diffs), 3)
            else:
                jitter_ms = 0.0

            cpu_pct = float(psutil.cpu_percent(interval=None))
            vm = psutil.virtual_memory()
            try:
                disk = psutil.disk_usage("/")
                disk_pct = float(disk.percent)
            except OSError:
                disk_pct = 0.0
            proc_count = len(psutil.pids())

            payload = TelemetryPayload(
                client_id=self.client_id,
                client_type="ai_server",
                timestamp=datetime.now(timezone.utc).isoformat(),
                is_synthetic=False,
                network=NetworkMetrics(
                    bandwidth_utilization_pct=round(util_pct, 3),
                    upload_mbps=round(upload_mbps, 4),
                    download_mbps=round(download_mbps, 4),
                    available_bandwidth_mbps=round(avail_mbps, 3),
                    link_capacity_mbps=round(link_capacity_mbps, 2),
                    packet_loss_pct=round(packet_loss_pct, 4),
                    latency_ms=round(rtt_ms, 3),
                    jitter_ms=jitter_ms,
                    throughput_mbps=round(throughput_mbps, 4),
                    active_connections=active_conns,
                    network_queue_length=queue_est,
                    traffic_burst_ratio=round(burst_ratio, 3),
                    connection_failures=conn_failures,
                    interface_utilization_pct=round(util_pct, 3),
                    interface_name=iface_name,
                ),
                server=ServerMetrics(
                    cpu_utilization_pct=round(cpu_pct, 2),
                    ram_utilization_pct=round(float(vm.percent), 2),
                    ram_used_mb=round(vm.used / (1024 * 1024), 2),
                    ram_total_mb=round(vm.total / (1024 * 1024), 2),
                    disk_utilization_pct=round(disk_pct, 2),
                    active_processes=proc_count,
                ),
                application=ApplicationMetrics(app_type="recon_ai_host"),
            )
            self._last_snapshot = payload
            return payload

    def last_snapshot(self) -> Optional[TelemetryPayload]:
        return self._last_snapshot


_monitor_instance: Optional[LiveSystemMonitor] = None


def get_live_monitor() -> LiveSystemMonitor:
    global _monitor_instance
    if _monitor_instance is None:
        _monitor_instance = LiveSystemMonitor()
    return _monitor_instance
