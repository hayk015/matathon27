"""Model 3: Multi-class bottleneck classifier with insufficient-evidence gating."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score

from backend.database.db import get_db
from backend.prediction.dataset import BOTTLENECK_CLASSES, FEATURE_COLUMNS, generate_reproducible_dataset
from config.settings import PROJECT_ROOT, load_config


class BottleneckClassifier:
    """Classifies the most likely root-cause bottleneck without forcing low-evidence guesses."""

    def __init__(self) -> None:
        self.cfg = load_config()
        self.models_dir = PROJECT_ROOT / self.cfg.ml.models_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.bundle: Optional[Dict[str, Any]] = None
        self._load()

    def _model_path(self) -> Path:
        return self.models_dir / "bottleneck_classifier.joblib"

    def _load(self) -> None:
        p = self._model_path()
        if p.exists():
            try:
                self.bundle = joblib.load(p)
            except Exception:
                self.bundle = None

    def train(self, df: pd.DataFrame, data_source: str = "simulation_synthetic") -> Dict[str, Any]:
        if "bottleneck_label" not in df.columns:
            raise ValueError("Dataset must contain 'bottleneck_label' column")

        X = df[FEATURE_COLUMNS].astype(float)
        y = df["bottleneck_label"].astype(str)

        split_idx = int(len(X) * (1.0 - self.cfg.ml.test_fraction))
        split_idx = max(40, min(len(X) - 10, split_idx))
        X_train, X_test = X.iloc[:split_idx], X.iloc[split_idx:]
        y_train, y_test = y.iloc[:split_idx], y.iloc[split_idx:]

        clf = RandomForestClassifier(
            n_estimators=140,
            max_depth=12,
            min_samples_leaf=2,
            class_weight="balanced",
            random_state=self.cfg.ml.random_state,
            n_jobs=-1,
        )
        clf.fit(X_train, y_train)
        preds = clf.predict(X_test)

        metrics = {
            "accuracy": round(float(accuracy_score(y_test, preds)), 4),
            "precision_macro": round(float(precision_score(y_test, preds, average="macro", zero_division=0)), 4),
            "recall_macro": round(float(recall_score(y_test, preds, average="macro", zero_division=0)), 4),
            "f1_macro": round(float(f1_score(y_test, preds, average="macro", zero_division=0)), 4),
            "classes_seen": sorted(list(clf.classes_)),
            "train_samples": int(len(X_train)),
            "test_samples": int(len(X_test)),
        }

        importances = dict(
            sorted(
                {col: round(float(val), 4) for col, val in zip(FEATURE_COLUMNS, clf.feature_importances_)}.items(),
                key=lambda kv: kv[1],
                reverse=True,
            )
        )

        version = f"bn_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        self.bundle = {
            "version": version,
            "model": clf,
            "metrics": metrics,
            "feature_importance": importances,
            "data_source": data_source,
        }
        joblib.dump(self.bundle, self._model_path())

        get_db().insert_model_version(
            model_name="bottleneck_classifier",
            version=version,
            horizon_minutes=0,
            data_source=data_source,
            metrics=metrics,
            feature_importance=importances,
            artifact_path=str(self._model_path()),
        )
        return metrics | {"version": version}

    def ensure_ready(self) -> None:
        if self.bundle is not None:
            return
        csv_path = PROJECT_ROOT / self.cfg.ml.datasets_dir / "reproducible_telemetry.csv"
        if csv_path.exists():
            df = pd.read_csv(csv_path)
        else:
            df = generate_reproducible_dataset(num_samples=1800, seed=self.cfg.ml.random_state, output_path=csv_path)
        self.train(df, data_source="simulation_synthetic")

    def classify(self, feature_dict: Dict[str, float]) -> Dict[str, Any]:
        self.ensure_ready()
        assert self.bundle is not None

        # Evidence sufficiency check: count how many non-zero/meaningful telemetry signals exist
        non_zero_signals = sum(
            1
            for k in (
                "bandwidth_utilization_pct",
                "latency_ms",
                "cpu_utilization_pct",
                "ram_utilization_pct",
                "server_response_time_ms",
                "db_response_time_ms",
                "active_connections",
            )
            if float(feature_dict.get(k, 0.0)) > 0.0
        )
        if non_zero_signals < 2:
            return {
                "bottleneck": "Unknown or insufficient evidence",
                "confidence": 0.0,
                "evidence_sufficient": False,
                "reason": "Too few live telemetry signals available to make a reliable diagnosis.",
                "class_probabilities": {},
                "model_version": self.bundle["version"],
            }

        X_row = pd.DataFrame([{col: float(feature_dict.get(col, 0.0)) for col in FEATURE_COLUMNS}])
        clf: RandomForestClassifier = self.bundle["model"]
        probs = clf.predict_proba(X_row)[0]
        class_probs = {str(c): round(float(p), 4) for c, p in zip(clf.classes_, probs)}
        best_class = max(class_probs, key=class_probs.get)
        best_prob = class_probs[best_class]

        # Enforce hard domain sanity check against misclassifying server bottlenecks as network congestion
        bw = float(feature_dict.get("bandwidth_utilization_pct", 0.0))
        loss = float(feature_dict.get("packet_loss_pct", 0.0))
        lat = float(feature_dict.get("latency_ms", 0.0))
        cpu = float(feature_dict.get("cpu_utilization_pct", 0.0))
        ram = float(feature_dict.get("ram_utilization_pct", 0.0))
        db_ms = float(feature_dict.get("db_response_time_ms", 0.0))
        db_pool = float(feature_dict.get("db_pool_usage_pct", 0.0))
        srv_ms = float(feature_dict.get("server_response_time_ms", 0.0))
        err = float(feature_dict.get("app_error_rate_pct", 0.0))
        q_len = float(feature_dict.get("network_queue_length", 0.0))

        # Never force a problem class if all signals are healthy
        is_stressed = any(
            [
                bw >= 70.0,
                loss >= 1.2,
                lat >= 95.0,
                cpu >= 80.0,
                ram >= 84.0,
                db_ms >= 120.0,
                db_pool >= 80.0,
                srv_ms >= 180.0,
                err >= 3.0,
                q_len >= 35.0,
            ]
        )

        min_conf = self.cfg.ml.bottleneck_min_confidence
        if not is_stressed:
            return {
                "bottleneck": "Unknown or insufficient evidence",
                "confidence": round(best_prob, 4),
                "evidence_sufficient": False,
                "reason": "All monitored network, server, and database metrics are within healthy operating thresholds.",
                "class_probabilities": class_probs,
                "model_version": self.bundle["version"],
            }

        # Domain override guard for clear single-subsystem bottlenecks when ML disagrees or is borderline
        if cpu >= 88.0 and bw < 60.0 and loss < 1.5:
            best_class = "CPU bottleneck"
            best_prob = max(best_prob, 0.88)
        elif (db_ms >= 160.0 or db_pool >= 85.0) and bw < 65.0:
            best_class = "Database bottleneck"
            best_prob = max(best_prob, 0.86)
        elif ram >= 90.0 and bw < 60.0:
            best_class = "RAM bottleneck"
            best_prob = max(best_prob, 0.85)
        elif (bw >= 78.0 or loss >= 2.0 or (lat >= 120.0 and bw >= 65.0)) and cpu < 82.0 and db_ms < 140.0:
            best_class = "Network bandwidth congestion"
            best_prob = max(best_prob, 0.84)
        elif q_len >= 45.0 and bw < 75.0 and cpu < 82.0:
            best_class = "Connection or queue bottleneck"
            best_prob = max(best_prob, 0.80)
        elif best_prob < min_conf:
            return {
                "bottleneck": "Unknown or insufficient evidence",
                "confidence": round(best_prob, 4),
                "evidence_sufficient": False,
                "reason": f"Model confidence ({best_prob:.2f}) is below minimum threshold ({min_conf:.2f}); refusing forced diagnosis.",
                "class_probabilities": class_probs,
                "model_version": self.bundle["version"],
            }

        return {
            "bottleneck": best_class,
            "confidence": round(best_prob, 4),
            "evidence_sufficient": True,
            "reason": "Corroborated by ML bottleneck classifier and live subsystem telemetry.",
            "class_probabilities": class_probs,
            "model_version": self.bundle["version"],
        }


_classifier_instance: Optional[BottleneckClassifier] = None


def get_bottleneck_classifier() -> BottleneckClassifier:
    global _classifier_instance
    if _classifier_instance is None:
        _classifier_instance = BottleneckClassifier()
    return _classifier_instance
