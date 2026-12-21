"""Reproducible dataset management, CSV import, and live telemetry feature extraction."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from config.settings import PROJECT_ROOT

FEATURE_COLUMNS: List[str] = [
    "bandwidth_utilization_pct",
    "upload_mbps",
    "download_mbps",
    "available_bandwidth_mbps",
    "packet_loss_pct",
    "latency_ms",
    "jitter_ms",
    "throughput_mbps",
    "active_connections",
    "network_queue_length",
    "traffic_burst_ratio",
    "connection_failures",
    "cpu_utilization_pct",
    "ram_utilization_pct",
    "disk_utilization_pct",
    "requests_per_second",
    "server_response_time_ms",
    "request_timeout_rate_pct",
    "db_response_time_ms",
    "db_pool_usage_pct",
    "app_error_rate_pct",
]

BOTTLENECK_CLASSES: List[str] = [
    "Network bandwidth congestion",
    "CPU bottleneck",
    "RAM bottleneck",
    "Database bottleneck",
    "Application processing bottleneck",
    "Connection or queue bottleneck",
    "Unknown or insufficient evidence",
]


def telemetry_dict_to_features(metrics: Dict[str, Any]) -> Dict[str, float]:
    """Extract normalized numeric feature dictionary from a nested or flat telemetry sample."""
    net = metrics.get("network", metrics)
    srv = metrics.get("server", metrics)
    app = metrics.get("application", metrics)

    row = {
        "bandwidth_utilization_pct": float(net.get("bandwidth_utilization_pct", 0.0)),
        "upload_mbps": float(net.get("upload_mbps", 0.0)),
        "download_mbps": float(net.get("download_mbps", 0.0)),
        "available_bandwidth_mbps": float(net.get("available_bandwidth_mbps", 100.0)),
        "packet_loss_pct": float(net.get("packet_loss_pct", 0.0)),
        "latency_ms": float(net.get("latency_ms", 0.0)),
        "jitter_ms": float(net.get("jitter_ms", 0.0)),
        "throughput_mbps": float(net.get("throughput_mbps", 0.0)),
        "active_connections": float(net.get("active_connections", 0.0)),
        "network_queue_length": float(net.get("network_queue_length", 0.0)),
        "traffic_burst_ratio": float(net.get("traffic_burst_ratio", 1.0)),
        "connection_failures": float(net.get("connection_failures", 0.0)),
        "cpu_utilization_pct": float(srv.get("cpu_utilization_pct", 0.0)),
        "ram_utilization_pct": float(srv.get("ram_utilization_pct", 0.0)),
        "disk_utilization_pct": float(srv.get("disk_utilization_pct", 0.0)),
        "requests_per_second": float(srv.get("requests_per_second", 0.0)),
        "server_response_time_ms": float(
            srv.get("server_response_time_ms", app.get("request_response_time_ms", 0.0))
        ),
        "request_timeout_rate_pct": float(srv.get("request_timeout_rate_pct", 0.0)),
        "db_response_time_ms": float(
            srv.get("db_response_time_ms", app.get("db_query_latency_ms", 0.0))
        ),
        "db_pool_usage_pct": float(srv.get("db_pool_usage_pct", 0.0)),
        "app_error_rate_pct": float(srv.get("app_error_rate_pct", 0.0)),
    }
    return row


def telemetry_rows_to_dataframe(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    """Convert stored database telemetry rows into a time-ordered feature DataFrame."""
    records = []
    for r in rows:
        feats = telemetry_dict_to_features(r.get("metrics", r))
        feats["timestamp"] = r.get("timestamp", "")
        feats["is_synthetic"] = bool(r.get("is_synthetic", False))
        # Derive empirical congestion label if not explicitly provided
        congested = int(
            feats["bandwidth_utilization_pct"] >= 80.0
            or feats["packet_loss_pct"] >= 2.0
            or feats["latency_ms"] >= 120.0
        )
        feats["congestion_label"] = int(r.get("congestion_label", congested))
        records.append(feats)
    df = pd.DataFrame(records)
    if not df.empty and "timestamp" in df.columns:
        df = df.sort_values("timestamp").reset_index(drop=True)
    return df


def load_csv_dataset(csv_path: Path) -> pd.DataFrame:
    """Load and validate a CSV telemetry dataset for reproducible ML training."""
    df = pd.read_csv(csv_path)
    for col in FEATURE_COLUMNS:
        if col not in df.columns:
            df[col] = 0.0
    if "congestion_label" not in df.columns:
        df["congestion_label"] = (
            (df["bandwidth_utilization_pct"] >= 80.0)
            | (df["packet_loss_pct"] >= 2.0)
            | (df["latency_ms"] >= 120.0)
        ).astype(int)
    if "bottleneck_label" not in df.columns:
        df["bottleneck_label"] = df.apply(_infer_bottleneck_row, axis=1)
    if "is_synthetic" not in df.columns:
        df["is_synthetic"] = False
    return df


def _infer_bottleneck_row(row: pd.Series) -> str:
    bw = float(row.get("bandwidth_utilization_pct", 0.0))
    loss = float(row.get("packet_loss_pct", 0.0))
    lat = float(row.get("latency_ms", 0.0))
    cpu = float(row.get("cpu_utilization_pct", 0.0))
    ram = float(row.get("ram_utilization_pct", 0.0))
    db_ms = float(row.get("db_response_time_ms", 0.0))
    db_pool = float(row.get("db_pool_usage_pct", 0.0))
    srv_ms = float(row.get("server_response_time_ms", 0.0))
    err = float(row.get("app_error_rate_pct", 0.0))
    q_len = float(row.get("network_queue_length", 0.0))
    conns = float(row.get("active_connections", 0.0))

    if db_ms >= 150.0 or db_pool >= 85.0:
        return "Database bottleneck"
    if cpu >= 85.0 and bw < 65.0:
        return "CPU bottleneck"
    if ram >= 88.0 and bw < 65.0:
        return "RAM bottleneck"
    if bw >= 78.0 or loss >= 2.0 or (lat >= 115.0 and bw >= 60.0):
        return "Network bandwidth congestion"
    if q_len >= 45.0 or (conns >= 350.0 and lat >= 90.0):
        return "Connection or queue bottleneck"
    if srv_ms >= 220.0 or err >= 4.0:
        return "Application processing bottleneck"
    return "Unknown or insufficient evidence"


def generate_reproducible_dataset(
    num_samples: int = 1800,
    seed: int = 42,
    output_path: Optional[Path] = None,
) -> pd.DataFrame:
    """
    Generate a reproducible time-series dataset covering normal operation,
    network congestion, traffic spikes, CPU/RAM overload, database stalls,
    application bottlenecks, and connection queue saturation.
    Explicitly marked is_synthetic=True.
    """
    rng = np.random.default_rng(seed)
    start_ts = datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc)
    rows: List[Dict[str, Any]] = []

    # Autoregressive state variables so time-series horizons (1, 5, 10 min) have genuine temporal continuity
    bw = 32.0
    cpu = 28.0
    ram = 44.0
    db_ms = 22.0
    conns = 65.0
    rps = 45.0
    link_cap = 100.0

    regime = "normal"
    regime_ttl = 30

    for i in range(num_samples):
        if regime_ttl <= 0:
            regime = rng.choice(
                [
                    "normal",
                    "normal",
                    "network_congestion",
                    "traffic_spike",
                    "cpu_overload",
                    "ram_overload",
                    "db_bottleneck",
                    "app_bottleneck",
                    "queue_bottleneck",
                ],
                p=[0.28, 0.12, 0.15, 0.10, 0.10, 0.06, 0.08, 0.06, 0.05],
            )
            regime_ttl = int(rng.integers(15, 45))
        regime_ttl -= 1

        diurnal = 8.0 * math.sin(2.0 * math.pi * (i % 360) / 360.0)

        # Target regime state
        t_bw, t_cpu, t_ram, t_db, t_conns, t_rps = 34.0 + diurnal, 30.0, 45.0, 20.0, 70.0, 50.0
        t_srv_ms, t_err, t_q = 42.0, 0.3, 4.0

        if regime == "network_congestion":
            t_bw, t_cpu, t_ram, t_db, t_conns, t_rps = 89.0, 48.0, 52.0, 28.0, 210.0, 140.0
            t_q = 38.0
        elif regime == "traffic_spike":
            t_bw, t_cpu, t_ram, t_db, t_conns, t_rps = 93.0, 62.0, 60.0, 45.0, 340.0, 260.0
            t_q = 52.0
        elif regime == "cpu_overload":
            t_bw, t_cpu, t_ram, t_db, t_conns, t_rps = 36.0, 94.0, 64.0, 40.0, 130.0, 185.0
            t_srv_ms, t_err = 290.0, 2.5
        elif regime == "ram_overload":
            t_bw, t_cpu, t_ram, t_db, t_conns, t_rps = 33.0, 58.0, 93.0, 35.0, 145.0, 120.0
            t_srv_ms, t_err = 260.0, 2.0
        elif regime == "db_bottleneck":
            t_bw, t_cpu, t_ram, t_db, t_conns, t_rps = 40.0, 54.0, 66.0, 240.0, 190.0, 135.0
            t_srv_ms, t_err = 340.0, 3.2
        elif regime == "app_bottleneck":
            t_bw, t_cpu, t_ram, t_db, t_conns, t_rps = 44.0, 67.0, 61.0, 55.0, 175.0, 160.0
            t_srv_ms, t_err = 360.0, 6.8
        elif regime == "queue_bottleneck":
            t_bw, t_cpu, t_ram, t_db, t_conns, t_rps = 68.0, 55.0, 57.0, 48.0, 440.0, 210.0
            t_q = 72.0
            t_srv_ms = 210.0

        # Smooth AR(1) transition + noise
        alpha = 0.28
        bw = float(np.clip(bw + alpha * (t_bw - bw) + rng.normal(0, 3.2), 4.0, 99.5))
        cpu = float(np.clip(cpu + alpha * (t_cpu - cpu) + rng.normal(0, 3.0), 3.0, 99.5))
        ram = float(np.clip(ram + alpha * (t_ram - ram) + rng.normal(0, 1.8), 12.0, 99.0))
        db_ms = float(np.clip(db_ms + alpha * (t_db - db_ms) + rng.normal(0, 6.0), 4.0, 600.0))
        conns = float(np.clip(conns + alpha * (t_conns - conns) + rng.normal(0, 12.0), 5.0, 900.0))
        rps = float(np.clip(rps + alpha * (t_rps - rps) + rng.normal(0, 10.0), 2.0, 600.0))

        tp = round(link_cap * (bw / 100.0), 3)
        upload = round(tp * rng.uniform(0.32, 0.48), 3)
        download = round(tp - upload, 3)
        avail = round(max(0.0, link_cap - tp), 3)

        # Queueing latency & packet loss follow physical link saturation curve
        util_ratio = bw / 100.0
        q_len = max(0, int(round(t_q * (0.4 + 0.6 * util_ratio) + rng.normal(0, 3.0))))
        latency = max(3.0, 12.0 + (util_ratio / max(1.04 - util_ratio, 0.04)) * 18.0 + rng.normal(0, 4.0))
        jitter = max(0.2, 0.14 * latency + abs(rng.normal(0, 1.2)))
        loss = max(0.0, (max(0.0, bw - 76.0) * 0.22) + (0.08 if q_len > 45 else 0.0) + rng.normal(0, 0.15))
        loss = min(35.0, loss)
        burst_ratio = max(0.5, (tp / max(32.0, 1.0)) + rng.normal(0, 0.1))
        conn_fail = int(max(0, round((loss * 1.4) + (max(0.0, conns - 360) * 0.03) + rng.normal(0, 0.4))))

        db_pool = float(np.clip(18.0 + (db_ms / 3.0) + rng.normal(0, 3.5), 5.0, 99.0))
        srv_ms = float(np.clip(t_srv_ms + 0.45 * db_ms + max(0.0, cpu - 70.0) * 3.5 + rng.normal(0, 10.0), 8.0, 1500.0))
        err_rate = float(np.clip(t_err + max(0.0, loss - 1.0) * 0.5 + rng.normal(0, 0.25), 0.0, 45.0))
        timeout_rate = float(np.clip(max(0.0, (srv_ms - 250.0) * 0.025) + loss * 0.35, 0.0, 40.0))
        disk_pct = float(np.clip(38.0 + (i / num_samples) * 8.0 + rng.normal(0, 1.0), 10.0, 95.0))

        congested = int(bw >= 80.0 or loss >= 2.0 or latency >= 120.0)
        ts = (start_ts + timedelta(minutes=i)).isoformat()

        rec = {
            "timestamp": ts,
            "bandwidth_utilization_pct": round(bw, 3),
            "upload_mbps": upload,
            "download_mbps": download,
            "available_bandwidth_mbps": avail,
            "packet_loss_pct": round(loss, 4),
            "latency_ms": round(latency, 3),
            "jitter_ms": round(jitter, 3),
            "throughput_mbps": tp,
            "active_connections": int(round(conns)),
            "network_queue_length": q_len,
            "traffic_burst_ratio": round(burst_ratio, 3),
            "connection_failures": conn_fail,
            "cpu_utilization_pct": round(cpu, 2),
            "ram_utilization_pct": round(ram, 2),
            "disk_utilization_pct": round(disk_pct, 2),
            "requests_per_second": round(rps, 2),
            "server_response_time_ms": round(srv_ms, 2),
            "request_timeout_rate_pct": round(timeout_rate, 3),
            "db_response_time_ms": round(db_ms, 2),
            "db_pool_usage_pct": round(db_pool, 2),
            "app_error_rate_pct": round(err_rate, 3),
            "congestion_label": congested,
            "is_synthetic": True,
        }
        rec["bottleneck_label"] = _infer_bottleneck_row(pd.Series(rec))
        rows.append(rec)

    df = pd.DataFrame(rows)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(output_path, index=False)
    else:
        default_csv = PROJECT_ROOT / "datasets" / "reproducible_telemetry.csv"
        default_csv.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(default_csv, index=False)
    return df
