"""Isolation Forest anomaly detection for network, server, and application behaviour."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from backend.database.db import get_db
from backend.prediction.dataset import FEATURE_COLUMNS, generate_reproducible_dataset
from config.settings import PROJECT_ROOT, load_config


class AnomalyDetector:
    """Detects unusual spikes, packet loss, latency, connection growth, CPU/RAM, and request anomalies."""

    def __init__(self) -> None:
        self.cfg = load_config()
        self.models_dir = PROJECT_ROOT / self.cfg.ml.models_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.bundle: Optional[Dict[str, Any]] = None
        self._load()

    def _model_path(self) -> Path:
        return self.models_dir / "anomaly_isolation_forest.joblib"

    def _load(self) -> None:
        p = self._model_path()
        if p.exists():
            try:
                self.bundle = joblib.load(p)
            except Exception:
                self.bundle = None

    def train(self, df: pd.DataFrame, data_source: str = "simulation_synthetic") -> Dict[str, Any]:
        # Fit scaler + Isolation Forest primarily on non-congested baseline slice when available
        normal_df = df[df["congestion_label"] == 0] if "congestion_label" in df.columns else df
        if len(normal_df) < 40:
            normal_df = df

        X_train = normal_df[FEATURE_COLUMNS].astype(float)
        scaler = StandardScaler()
        X_scaled = scaler.fit_transform(X_train)

        iso = IsolationForest(
            n_estimators=150,
            contamination=self.cfg.ml.isolation_forest_contamination,
            random_state=self.cfg.ml.random_state,
            n_jobs=-1,
        )
        iso.fit(X_scaled)

        feature_means = X_train.mean().to_dict()
        feature_stds = X_train.std().replace(0.0, 1.0).to_dict()

        # Evaluate anomaly separation on full dataset
        X_all = scaler.transform(df[FEATURE_COLUMNS].astype(float))
        preds = iso.predict(X_all)  # -1 anomaly, 1 normal
        anomaly_rate = float(np.mean(preds == -1))

        version = f"iso_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        self.bundle = {
            "version": version,
            "scaler": scaler,
            "model": iso,
            "feature_means": {k: float(v) for k, v in feature_means.items()},
            "feature_stds": {k: float(v) for k, v in feature_stds.items()},
            "data_source": data_source,
            "train_samples": int(len(X_train)),
            "observed_anomaly_rate": round(anomaly_rate, 4),
        }
        joblib.dump(self.bundle, self._model_path())

        get_db().insert_model_version(
            model_name="anomaly_isolation_forest",
            version=version,
            horizon_minutes=0,
            data_source=data_source,
            metrics={"observed_anomaly_rate": round(anomaly_rate, 4), "train_samples": int(len(X_train))},
            feature_importance={},
            artifact_path=str(self._model_path()),
        )
        return {"version": version, "observed_anomaly_rate": round(anomaly_rate, 4), "train_samples": int(len(X_train))}

    def ensure_ready(self) -> None:
        if self.bundle is not None:
            return
        csv_path = PROJECT_ROOT / self.cfg.ml.datasets_dir / "reproducible_telemetry.csv"
        if csv_path.exists():
            df = pd.read_csv(csv_path)
        else:
            df = generate_reproducible_dataset(num_samples=1800, seed=self.cfg.ml.random_state, output_path=csv_path)
        self.train(df, data_source="simulation_synthetic")

    def detect(self, feature_dict: Dict[str, float]) -> Dict[str, Any]:
        self.ensure_ready()
        assert self.bundle is not None
        X_row = pd.DataFrame([{col: float(feature_dict.get(col, 0.0)) for col in FEATURE_COLUMNS}])
        X_scaled = self.bundle["scaler"].transform(X_row)
        raw_pred = int(self.bundle["model"].predict(X_scaled)[0])
        score = float(-self.bundle["model"].decision_function(X_scaled)[0])  # higher = more anomalous

        is_anomaly = raw_pred == -1
        anomaly_types: List[str] = []

        # Identify which dimensions deviate significantly (>2 std or hard threshold)
        means = self.bundle["feature_means"]
        stds = self.bundle["feature_stds"]

        def z(col: str) -> float:
            return (float(feature_dict.get(col, 0.0)) - means.get(col, 0.0)) / max(stds.get(col, 1.0), 1e-3)

        if z("traffic_burst_ratio") > 2.2 or z("throughput_mbps") > 2.3:
            anomaly_types.append("Sudden traffic spike")
        if float(feature_dict.get("packet_loss_pct", 0.0)) >= 1.5 or z("packet_loss_pct") > 2.5:
            anomaly_types.append("Unexpected packet loss")
        if float(feature_dict.get("latency_ms", 0.0)) >= 110.0 or z("latency_ms") > 2.5:
            anomaly_types.append("Abnormal latency")
        if z("active_connections") > 2.3 or float(feature_dict.get("connection_failures", 0.0)) >= 2:
            anomaly_types.append("Unusual connection growth")
        if float(feature_dict.get("cpu_utilization_pct", 0.0)) >= 85.0 or float(feature_dict.get("ram_utilization_pct", 0.0)) >= 88.0:
            anomaly_types.append("Abnormal CPU or RAM usage")
        if z("requests_per_second") > 2.3 or float(feature_dict.get("app_error_rate_pct", 0.0)) >= 4.0:
            anomaly_types.append("Unexpected request pattern")

        return {
            "anomaly_detected": bool(is_anomaly or len(anomaly_types) >= 2),
            "isolation_forest_flag": bool(is_anomaly),
            "anomaly_score": round(score, 4),
            "anomaly_types": anomaly_types,
            "model_version": self.bundle["version"],
        }


_detector_instance: Optional[AnomalyDetector] = None


def get_anomaly_detector() -> AnomalyDetector:
    global _detector_instance
    if _detector_instance is None:
        _detector_instance = AnomalyDetector()
    return _detector_instance
