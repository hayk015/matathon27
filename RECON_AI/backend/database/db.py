"""SQLite-backed modular repository for RECON AI (designed for easy PostgreSQL swap)."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from config.settings import PROJECT_ROOT, load_config


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, _ = stored_hash.split("$", 1)
    return secrets.compare_digest(_hash_password(password, salt), stored_hash)


class DatabaseManager:
    """Thread-safe SQLite repository encapsulating all RECON AI persistence."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        cfg = load_config()
        if db_path is None:
            raw_path = Path(cfg.database.sqlite_path)
            db_path = raw_path if raw_path.is_absolute() else (PROJECT_ROOT / raw_path)
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()
        self._seed_default_users()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self.connection() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS telemetry_samples (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    client_id TEXT NOT NULL,
                    client_type TEXT NOT NULL DEFAULT 'server',
                    is_synthetic INTEGER NOT NULL DEFAULT 0,
                    metrics_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_telemetry_client_ts
                    ON telemetry_samples(client_id, timestamp DESC);

                CREATE TABLE IF NOT EXISTS ml_model_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    model_name TEXT NOT NULL,
                    version TEXT NOT NULL,
                    horizon_minutes INTEGER NOT NULL DEFAULT 5,
                    data_source TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    feature_importance_json TEXT NOT NULL,
                    artifact_path TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS predictions_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    client_id TEXT NOT NULL,
                    horizon_minutes INTEGER NOT NULL,
                    congestion_probability REAL NOT NULL,
                    expected_json TEXT NOT NULL,
                    bottleneck TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    anomaly_detected INTEGER NOT NULL DEFAULT 0,
                    anomaly_score REAL NOT NULL DEFAULT 0.0,
                    model_version TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS recommendations (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    client_id TEXT NOT NULL,
                    bottleneck TEXT NOT NULL,
                    identified_problem TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    recommended_action TEXT NOT NULL,
                    action_category TEXT NOT NULL,
                    action_params_json TEXT NOT NULL,
                    expected_improvement_json TEXT NOT NULL,
                    estimated_cost TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    resource_overhead TEXT NOT NULL,
                    confidence_level REAL NOT NULL,
                    rollback_method TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    optimization_json TEXT NOT NULL,
                    before_metrics_json TEXT NOT NULL,
                    after_metrics_json TEXT,
                    approved_by TEXT,
                    approved_at TEXT,
                    rolled_back_at TEXT,
                    notes TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS experiments (
                    experiment_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    name TEXT NOT NULL,
                    network_config_json TEXT NOT NULL,
                    traffic_conditions_json TEXT NOT NULL,
                    selected_algorithm TEXT NOT NULL,
                    prediction_results_json TEXT NOT NULL,
                    optimization_results_json TEXT NOT NULL,
                    applied_action_json TEXT NOT NULL,
                    before_metrics_json TEXT NOT NULL,
                    after_metrics_json TEXT NOT NULL,
                    user_approval TEXT NOT NULL DEFAULT 'pending',
                    rollback_history_json TEXT NOT NULL DEFAULT '[]'
                );

                CREATE TABLE IF NOT EXISTS algorithm_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    algorithm TEXT NOT NULL,
                    network_size INTEGER NOT NULL,
                    num_paths INTEGER NOT NULL,
                    traffic_intensity REAL NOT NULL,
                    congestion_severity REAL NOT NULL,
                    objective_score REAL NOT NULL,
                    execution_time_ms REAL NOT NULL,
                    latency_ms REAL NOT NULL,
                    packet_loss_pct REAL NOT NULL,
                    throughput_mbps REAL NOT NULL,
                    route_stability REAL NOT NULL,
                    cpu_pct REAL NOT NULL,
                    memory_mb REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS integrations (
                    client_id TEXT PRIMARY KEY,
                    client_type TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    deployment_mode TEXT NOT NULL DEFAULT 'read_only',
                    status TEXT NOT NULL DEFAULT 'disconnected',
                    last_seen TEXT,
                    metadata_json TEXT NOT NULL DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    status TEXT NOT NULL,
                    details_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL,
                    api_key TEXT NOT NULL UNIQUE,
                    active INTEGER NOT NULL DEFAULT 1
                );
                """
            )

    def _seed_default_users(self) -> None:
        defaults = [
            ("admin", "recon-admin-2026", "admin", "recon-agent-admin-key"),
            ("operator", "recon-operator-2026", "operator", "recon-agent-operator-key"),
            ("viewer", "recon-viewer-2026", "viewer", "recon-agent-viewer-key"),
        ]
        with self.connection() as conn:
            for username, password, role, api_key in defaults:
                existing = conn.execute(
                    "SELECT username FROM users WHERE username = ?", (username,)
                ).fetchone()
                if not existing:
                    conn.execute(
                        "INSERT INTO users (username, password_hash, role, api_key, active) VALUES (?, ?, ?, ?, 1)",
                        (username, _hash_password(password), role, api_key),
                    )

    # --- Users & Audit ---
    def get_user(self, username: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ? AND active = 1", (username,)).fetchone()
            return dict(row) if row else None

    def get_user_by_api_key(self, api_key: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM users WHERE api_key = ? AND active = 1", (api_key,)).fetchone()
            return dict(row) if row else None

    def log_audit(
        self,
        actor: str,
        role: str,
        action: str,
        target: str,
        status: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO audit_logs (timestamp, actor, role, action, target, status, details_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (utc_now_iso(), actor, role, action, target, status, json.dumps(details or {})),
            )

    def list_audit_logs(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["details"] = json.loads(d.pop("details_json"))
                out.append(d)
            return out

    # --- Telemetry ---
    def insert_telemetry(
        self,
        client_id: str,
        client_type: str,
        metrics: Dict[str, Any],
        timestamp: Optional[str] = None,
        is_synthetic: bool = False,
    ) -> int:
        ts = timestamp or utc_now_iso()
        with self.connection() as conn:
            cur = conn.execute(
                "INSERT INTO telemetry_samples (timestamp, client_id, client_type, is_synthetic, metrics_json) VALUES (?, ?, ?, ?, ?)",
                (ts, client_id, client_type, 1 if is_synthetic else 0, json.dumps(metrics)),
            )
            return int(cur.lastrowid)

    def get_recent_telemetry(
        self, client_id: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            if client_id:
                rows = conn.execute(
                    "SELECT * FROM telemetry_samples WHERE client_id = ? ORDER BY id DESC LIMIT ?",
                    (client_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM telemetry_samples ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            result = []
            for r in reversed(rows):
                item = dict(r)
                item["metrics"] = json.loads(item.pop("metrics_json"))
                item["is_synthetic"] = bool(item["is_synthetic"])
                result.append(item)
            return result

    def list_monitored_clients(self) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT client_id, client_type, MAX(timestamp) as last_seen, COUNT(*) as sample_count
                FROM telemetry_samples
                GROUP BY client_id, client_type
                ORDER BY last_seen DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    # --- ML Model Versions & Predictions ---
    def insert_model_version(
        self,
        model_name: str,
        version: str,
        horizon_minutes: int,
        data_source: str,
        metrics: Dict[str, Any],
        feature_importance: Dict[str, float],
        artifact_path: str,
    ) -> int:
        with self.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO ml_model_versions
                (model_name, version, horizon_minutes, data_source, metrics_json, feature_importance_json, artifact_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    model_name,
                    version,
                    horizon_minutes,
                    data_source,
                    json.dumps(metrics),
                    json.dumps(feature_importance),
                    artifact_path,
                    utc_now_iso(),
                ),
            )
            return int(cur.lastrowid)

    def list_model_versions(self, model_name: Optional[str] = None) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            if model_name:
                rows = conn.execute(
                    "SELECT * FROM ml_model_versions WHERE model_name = ? ORDER BY id DESC",
                    (model_name,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM ml_model_versions ORDER BY id DESC").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["metrics"] = json.loads(d.pop("metrics_json"))
                d["feature_importance"] = json.loads(d.pop("feature_importance_json"))
                out.append(d)
            return out

    def insert_prediction(self, record: Dict[str, Any]) -> int:
        with self.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO predictions_history
                (timestamp, client_id, horizon_minutes, congestion_probability, expected_json, bottleneck, confidence, anomaly_detected, anomaly_score, model_version)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.get("timestamp", utc_now_iso()),
                    record["client_id"],
                    record["horizon_minutes"],
                    record["congestion_probability"],
                    json.dumps(record.get("expected", {})),
                    record["bottleneck"],
                    record["confidence"],
                    1 if record.get("anomaly_detected") else 0,
                    float(record.get("anomaly_score", 0.0)),
                    record.get("model_version", "untrained"),
                ),
            )
            return int(cur.lastrowid)

    def list_predictions(self, client_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            if client_id:
                rows = conn.execute(
                    "SELECT * FROM predictions_history WHERE client_id = ? ORDER BY id DESC LIMIT ?",
                    (client_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM predictions_history ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["expected"] = json.loads(d.pop("expected_json"))
                d["anomaly_detected"] = bool(d["anomaly_detected"])
                out.append(d)
            return out

    # --- Recommendations & Approval ---
    def save_recommendation(self, rec: Dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO recommendations (
                    id, created_at, client_id, bottleneck, identified_problem, evidence_json,
                    recommended_action, action_category, action_params_json, expected_improvement_json,
                    estimated_cost, risk_level, resource_overhead, confidence_level, rollback_method,
                    status, optimization_json, before_metrics_json, after_metrics_json,
                    approved_by, approved_at, rolled_back_at, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec["id"],
                    rec.get("created_at", utc_now_iso()),
                    rec["client_id"],
                    rec["bottleneck"],
                    rec["identified_problem"],
                    json.dumps(rec["root_cause_evidence"]),
                    rec["recommended_action"],
                    rec["action_category"],
                    json.dumps(rec.get("action_params", {})),
                    json.dumps(rec["expected_improvement"]),
                    rec["estimated_cost"],
                    rec["risk_level"],
                    rec["resource_overhead"],
                    float(rec["confidence_level"]),
                    rec["rollback_method"],
                    rec.get("status", "pending"),
                    json.dumps(rec.get("optimization", {})),
                    json.dumps(rec.get("before_metrics", {})),
                    json.dumps(rec["after_metrics"]) if rec.get("after_metrics") is not None else None,
                    rec.get("approved_by"),
                    rec.get("approved_at"),
                    rec.get("rolled_back_at"),
                    rec.get("notes", ""),
                ),
            )

    def _hydrate_recommendation(self, row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        d["root_cause_evidence"] = json.loads(d.pop("evidence_json"))
        d["action_params"] = json.loads(d.pop("action_params_json"))
        d["expected_improvement"] = json.loads(d.pop("expected_improvement_json"))
        d["optimization"] = json.loads(d.pop("optimization_json"))
        d["before_metrics"] = json.loads(d.pop("before_metrics_json"))
        after_raw = d.pop("after_metrics_json")
        d["after_metrics"] = json.loads(after_raw) if after_raw else None
        return d

    def get_recommendation(self, rec_id: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM recommendations WHERE id = ?", (rec_id,)).fetchone()
            return self._hydrate_recommendation(row) if row else None

    def list_recommendations(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM recommendations ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [self._hydrate_recommendation(r) for r in rows]

    # --- Experiments & Algorithm History ---
    def save_experiment(self, exp: Dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO experiments (
                    experiment_id, created_at, name, network_config_json, traffic_conditions_json,
                    selected_algorithm, prediction_results_json, optimization_results_json,
                    applied_action_json, before_metrics_json, after_metrics_json,
                    user_approval, rollback_history_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    exp["experiment_id"],
                    exp.get("created_at", utc_now_iso()),
                    exp.get("name", "Network Experiment"),
                    json.dumps(exp.get("network_config", {})),
                    json.dumps(exp.get("traffic_conditions", {})),
                    exp.get("selected_algorithm", "none"),
                    json.dumps(exp.get("prediction_results", {})),
                    json.dumps(exp.get("optimization_results", {})),
                    json.dumps(exp.get("applied_action", {})),
                    json.dumps(exp.get("before_metrics", {})),
                    json.dumps(exp.get("after_metrics", {})),
                    exp.get("user_approval", "pending"),
                    json.dumps(exp.get("rollback_history", [])),
                ),
            )

    def list_experiments(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM experiments ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["network_config"] = json.loads(d.pop("network_config_json"))
                d["traffic_conditions"] = json.loads(d.pop("traffic_conditions_json"))
                d["prediction_results"] = json.loads(d.pop("prediction_results_json"))
                d["optimization_results"] = json.loads(d.pop("optimization_results_json"))
                d["applied_action"] = json.loads(d.pop("applied_action_json"))
                d["before_metrics"] = json.loads(d.pop("before_metrics_json"))
                d["after_metrics"] = json.loads(d.pop("after_metrics_json"))
                d["rollback_history"] = json.loads(d.pop("rollback_history_json"))
                out.append(d)
            return out

    def get_experiment(self, experiment_id: str) -> Optional[Dict[str, Any]]:
        for exp in self.list_experiments(limit=500):
            if exp["experiment_id"] == experiment_id:
                return exp
        return None

    def insert_algorithm_performance(self, row: Dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO algorithm_history (
                    created_at, algorithm, network_size, num_paths, traffic_intensity,
                    congestion_severity, objective_score, execution_time_ms, latency_ms,
                    packet_loss_pct, throughput_mbps, route_stability, cpu_pct, memory_mb
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    utc_now_iso(),
                    row["algorithm"],
                    int(row["network_size"]),
                    int(row["num_paths"]),
                    float(row["traffic_intensity"]),
                    float(row["congestion_severity"]),
                    float(row["objective_score"]),
                    float(row["execution_time_ms"]),
                    float(row["latency_ms"]),
                    float(row["packet_loss_pct"]),
                    float(row["throughput_mbps"]),
                    float(row["route_stability"]),
                    float(row["cpu_pct"]),
                    float(row["memory_mb"]),
                ),
            )

    def get_algorithm_history(self, limit: int = 200) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM algorithm_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Integrations ---
    def upsert_integration(
        self,
        client_id: str,
        client_type: str,
        display_name: str,
        endpoint: str,
        deployment_mode: str = "read_only",
        status: str = "connected",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO integrations
                (client_id, client_type, display_name, endpoint, deployment_mode, status, last_seen, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    client_id,
                    client_type,
                    display_name,
                    endpoint,
                    deployment_mode,
                    status,
                    utc_now_iso(),
                    json.dumps(metadata or {}),
                ),
            )

    def list_integrations(self) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM integrations ORDER BY last_seen DESC").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["metadata"] = json.loads(d.pop("metadata_json"))
                out.append(d)
            return out

    def remove_integration(self, client_id: str) -> None:
        with self.connection() as conn:
            conn.execute("DELETE FROM integrations WHERE client_id = ?", (client_id,))


_db_instance: Optional[DatabaseManager] = None
_db_lock = threading.Lock()


def get_db() -> DatabaseManager:
    global _db_instance
    with _db_lock:
        if _db_instance is None:
            _db_instance = DatabaseManager()
        return _db_instance
