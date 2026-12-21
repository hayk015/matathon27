import statistics
import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class NetworkMetrics:
    """Tracks real-time incoming/outgoing WebSocket traffic and connection events."""

    started_at: float = field(default_factory=time.time)
    total_messages_in: int = 0
    total_messages_out: int = 0
    total_bytes_in: int = 0
    total_bytes_out: int = 0
    total_connections: int = 0
    total_disconnections: int = 0
    total_reconnections: int = 0
    total_failed_connections: int = 0

    # Timestamps of recent incoming & outgoing frames for accurate MPS calculation
    _recent_msg_timestamps: deque[float] = field(default_factory=deque)
    _recent_msg_sizes: deque[int] = field(default_factory=lambda: deque(maxlen=300))
    _recent_latencies_ms: deque[float] = field(default_factory=lambda: deque(maxlen=300))
    _recent_http_ms: deque[float] = field(default_factory=lambda: deque(maxlen=300))
    # Time-series history: list of {ts, mps, bytes_in, bytes_out, connections}
    _history: deque[dict] = field(default_factory=lambda: deque(maxlen=60))
    _last_snapshot_ts: float = 0.0
    _prev_bytes_in: int = 0
    _prev_bytes_out: int = 0

    def record_in(self, num_bytes: int) -> None:
        now = time.time()
        self.total_messages_in += 1
        self.total_bytes_in += num_bytes
        self._recent_msg_timestamps.append(now)
        self._recent_msg_sizes.append(num_bytes)
        self._prune_recent(now)

    def record_out(self, num_bytes: int, recipient_count: int = 1) -> None:
        if recipient_count <= 0:
            return
        now = time.time()
        self.total_messages_out += recipient_count
        self.total_bytes_out += num_bytes * recipient_count
        self._recent_msg_timestamps.append(now)
        self._prune_recent(now)

    def record_delivery_latency(self, latency_ms: float) -> None:
        self._recent_latencies_ms.append(max(0.0, float(latency_ms)))

    def record_http_latency(self, latency_ms: float) -> None:
        self._recent_http_ms.append(max(0.0, float(latency_ms)))

    def record_connect(self, is_reconnect: bool = False) -> None:
        if is_reconnect:
            self.total_reconnections += 1
        else:
            self.total_connections += 1

    def record_disconnect(self) -> None:
        self.total_disconnections += 1

    def record_failed_connection(self) -> None:
        self.total_failed_connections += 1

    def _prune_recent(self, now: float) -> None:
        cutoff = now - 5.0
        while self._recent_msg_timestamps and self._recent_msg_timestamps[0] < cutoff:
            self._recent_msg_timestamps.popleft()

    def get_messages_per_second(self) -> float:
        now = time.time()
        self._prune_recent(now)
        return round(len(self._recent_msg_timestamps) / 5.0, 2)

    def maybe_take_snapshot(self, active_connections: int) -> None:
        now = time.time()
        if now - self._last_snapshot_ts < 2.0:
            return
        delta_in = self.total_bytes_in - self._prev_bytes_in
        delta_out = self.total_bytes_out - self._prev_bytes_out
        self._prev_bytes_in = self.total_bytes_in
        self._prev_bytes_out = self.total_bytes_out
        self._last_snapshot_ts = now
        self._history.append(
            {
                "ts": round(now, 1),
                "mps": self.get_messages_per_second(),
                "bytes_in": delta_in,
                "bytes_out": delta_out,
                "active_connections": active_connections,
            }
        )

    def snapshot(self, active_connections: int) -> dict:
        self.maybe_take_snapshot(active_connections)
        avg_size = statistics.mean(self._recent_msg_sizes) if self._recent_msg_sizes else 0.0
        avg_lat = statistics.mean(self._recent_latencies_ms) if self._recent_latencies_ms else 1.0
        jitter = (
            statistics.stdev(self._recent_latencies_ms)
            if len(self._recent_latencies_ms) >= 2
            else 0.1
        )
        avg_http = statistics.mean(self._recent_http_ms) if self._recent_http_ms else avg_lat
        return {
            "uptime_seconds": round(time.time() - self.started_at, 1),
            "active_connections": active_connections,
            "total_messages_in": self.total_messages_in,
            "total_messages_out": self.total_messages_out,
            "total_bytes_in": self.total_bytes_in,
            "total_bytes_out": self.total_bytes_out,
            "messages_per_second": self.get_messages_per_second(),
            "total_connections": self.total_connections,
            "total_disconnections": self.total_disconnections,
            "total_reconnections": self.total_reconnections,
            "failed_connections": self.total_failed_connections,
            "avg_message_size_bytes": round(avg_size, 1),
            "avg_delivery_latency_ms": round(avg_lat, 3),
            "jitter_ms": round(jitter, 3),
            "avg_http_response_ms": round(avg_http, 3),
            "history": list(self._history),
        }


metrics = NetworkMetrics()
