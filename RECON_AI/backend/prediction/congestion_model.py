"""Model 1: Congestion Prediction (Random Forest + XGBoost comparison) with time-based splits."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier, RandomForestRegressor
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score

try:
    from xgboost import XGBClassifier
    HAS_XGBOOST = True
except ImportError:
    HAS_XGBOOST = False

from backend.database.db import get_db
from backend.prediction.dataset import FEATURE_COLUMNS, generate_reproducible_dataset
from config.settings import PROJECT_ROOT, load_config


def _build_horizon_targets(df: pd.DataFrame, horizon_steps: int) -> Tuple[pd.DataFrame, pd.Series, pd.DataFrame]:
    """
    Create future targets at t + horizon_steps WITHOUT future feature leakage.
    All features come strictly from time t; targets come from t + horizon_steps.
    """
    shifted_cong = df["congestion_label"].shift(-horizon_steps)
    shifted_bw = df["bandwidth_utilization_pct"].shift(-horizon_steps)
    shifted_lat = df["latency_ms"].shift(-horizon_steps)
    shifted_loss = df["packet_loss_pct"].shift(-horizon_steps)
    shifted_tp = df["throughput_mbps"].shift(-horizon_steps)

    valid_mask = shifted_cong.notna()
    X = df.loc[valid_mask, FEATURE_COLUMNS].copy()
    y_cls = shifted_cong.loc[valid_mask].astype(int)
    y_reg = pd.DataFrame(
        {
            "expected_bandwidth_pct": shifted_bw.loc[valid_mask].astype(float),
            "expected_latency_ms": shifted_lat.loc[valid_mask].astype(float),
            "expected_packet_loss_pct": shifted_loss.loc[valid_mask].astype(float),
            "expected_traffic_load_mbps": shifted_tp.loc[valid_mask].astype(float),
        }
    )
    return X, y_cls, y_reg


class CongestionPredictor:
    """Trains, evaluates, versions, and serves Random Forest & XGBoost congestion models."""

    def __init__(self) -> None:
        self.cfg = load_config()
        self.models_dir = PROJECT_ROOT / self.cfg.ml.models_dir
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.loaded_bundles: Dict[int, Dict[str, Any]] = {}
        self._load_latest_models()

    def _model_file(self, horizon_minutes: int) -> Path:
        return self.models_dir / f"congestion_h{horizon_minutes}m.joblib"

    def _load_latest_models(self) -> None:
        for h in self.cfg.ml.prediction_horizons_minutes:
            p = self._model_file(h)
            if p.exists():
                try:
                    self.loaded_bundles[h] = joblib.load(p)
                except Exception:
                    pass

    def train(
        self,
        df: pd.DataFrame,
        horizon_minutes: int = 5,
        data_source: str = "simulation_synthetic",
        random_state: int = 42,
    ) -> Dict[str, Any]:
        """
        Train Random Forest and XGBoost on time-ordered data using strict chronological split.
        """
        if len(df) < 60:
            raise ValueError(f"Need at least 60 sequential samples to train horizon={horizon_minutes}m (got {len(df)})")

        horizon_steps = max(1, int(horizon_minutes))
        X, y_cls, y_reg = _build_horizon_targets(df, horizon_steps)
        if len(X) < 50:
            raise ValueError("Insufficient rows after horizon alignment")

        # Strict chronological train/test split (no shuffling -> zero temporal leakage)
        split_idx = int(len(X) * (1.0 - self.cfg.ml.test_fraction))
        split_idx = max(30, min(len(X) - 10, split_idx))

        X_train, X_test = X.iloc[:split_idx], X.iloc[split_idx:]
        y_train, y_test = y_cls.iloc[:split_idx], y_cls.iloc[split_idx:]
        y_reg_train, y_reg_test = y_reg.iloc[:split_idx], y_reg.iloc[split_idx:]

        # Ensure both classes exist in training slice
        if y_train.nunique() < 2:
            raise ValueError("Training split contains only one class; need samples of both normal and congested states.")

        # 1. Random Forest Classifier (primary model)
        rf_cls = RandomForestClassifier(
            n_estimators=140,
            max_depth=12,
            min_samples_leaf=3,
            class_weight="balanced",
            random_state=random_state,
            n_jobs=-1,
        )
        rf_cls.fit(X_train, y_train)

        t0 = time.perf_counter()
        rf_preds = rf_cls.predict(X_test)
        rf_pred_latency_ms = ((time.perf_counter() - t0) * 1000.0) / max(len(X_test), 1)
        rf_metrics = self._compute_classification_metrics(y_test, rf_preds, rf_pred_latency_ms)

        # 2. XGBoost (or GradientBoosting fallback) alternative comparison
        if HAS_XGBOOST:
            alt_name = "XGBoost"
            alt_cls = XGBClassifier(
                n_estimators=120,
                max_depth=5,
                learning_rate=0.08,
                subsample=0.85,
                colsample_bytree=0.85,
                eval_metric="logloss",
                random_state=random_state,
                n_jobs=2,
            )
        else:
            alt_name = "GradientBoosting"
            alt_cls = GradientBoostingClassifier(
                n_estimators=100,
                max_depth=4,
                learning_rate=0.08,
                random_state=random_state,
            )
        alt_cls.fit(X_train, y_train)
        t1 = time.perf_counter()
        alt_preds = alt_cls.predict(X_test)
        alt_pred_latency_ms = ((time.perf_counter() - t1) * 1000.0) / max(len(X_test), 1)
        alt_metrics = self._compute_classification_metrics(y_test, alt_preds, alt_pred_latency_ms)

        # Select better F1 model as active classifier while retaining both for comparison
        best_model_name = "RandomForest"
        active_cls = rf_cls
        active_metrics = rf_metrics
        if alt_metrics["f1_score"] > rf_metrics["f1_score"] + 0.01:
            best_model_name = alt_name
            active_cls = alt_cls
            active_metrics = alt_metrics

        # 3. Multi-output Random Forest Regressor for expected metrics
        reg = RandomForestRegressor(
            n_estimators=100,
            max_depth=10,
            min_samples_leaf=3,
            random_state=random_state,
            n_jobs=-1,
        )
        reg.fit(X_train, y_reg_train)
        reg_preds = reg.predict(X_test)
        mae = np.mean(np.abs(reg_preds - y_reg_test.to_numpy()), axis=0)
        reg_metrics = {
            "mae_bandwidth_pct": round(float(mae[0]), 3),
            "mae_latency_ms": round(float(mae[1]), 3),
            "mae_packet_loss_pct": round(float(mae[2]), 4),
            "mae_traffic_load_mbps": round(float(mae[3]), 3),
        }

        importances = dict(
            sorted(
                {col: round(float(val), 4) for col, val in zip(FEATURE_COLUMNS, active_cls.feature_importances_)}.items(),
                key=lambda kv: kv[1],
                reverse=True,
            )
        )

        is_synthetic_only = bool(df["is_synthetic"].all()) if "is_synthetic" in df.columns else (
            "synthetic" in data_source
        )
        version = f"v{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_h{horizon_minutes}m"

        bundle = {
            "version": version,
            "horizon_minutes": horizon_minutes,
            "selected_model": best_model_name,
            "classifier": active_cls,
            "rf_classifier": rf_cls,
            "alt_classifier": alt_cls,
            "alt_model_name": alt_name,
            "regressor": reg,
            "feature_columns": FEATURE_COLUMNS,
            "feature_importance": importances,
            "rf_metrics": rf_metrics,
            "alt_metrics": alt_metrics,
            "active_metrics": active_metrics,
            "regression_metrics": reg_metrics,
            "data_source": data_source,
            "is_synthetic_only": is_synthetic_only,
            "train_samples": int(len(X_train)),
            "test_samples": int(len(X_test)),
            "trained_at": datetime.now(timezone.utc).isoformat(),
        }

        artifact_path = self._model_file(horizon_minutes)
        joblib.dump(bundle, artifact_path)
        self.loaded_bundles[horizon_minutes] = bundle

        combined_metrics = {
            "selected_model": best_model_name,
            "active_metrics": active_metrics,
            "random_forest": rf_metrics,
            alt_name.lower(): alt_metrics,
            "regression": reg_metrics,
            "train_samples": int(len(X_train)),
            "test_samples": int(len(X_test)),
            "is_synthetic_only": is_synthetic_only,
        }
        get_db().insert_model_version(
            model_name=f"congestion_predictor_{best_model_name}",
            version=version,
            horizon_minutes=horizon_minutes,
            data_source=data_source,
            metrics=combined_metrics,
            feature_importance=importances,
            artifact_path=str(artifact_path),
        )
        return combined_metrics | {"version": version, "horizon_minutes": horizon_minutes, "data_source": data_source}

    def _compute_classification_metrics(
        self, y_true: pd.Series, y_pred: np.ndarray, latency_ms: float
    ) -> Dict[str, float]:
        cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
        tn, fp, fn, tp = cm.ravel()
        fpr = float(fp / max(fp + tn, 1))
        return {
            "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
            "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
            "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
            "f1_score": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
            "false_positive_rate": round(fpr, 4),
            "prediction_latency_ms": round(float(latency_ms), 4),
        }

    def ensure_models_ready(self) -> None:
        """Train reproducible simulation baseline models if none are saved on disk yet."""
        if all(h in self.loaded_bundles for h in self.cfg.ml.prediction_horizons_minutes):
            return
        csv_path = PROJECT_ROOT / self.cfg.ml.datasets_dir / "reproducible_telemetry.csv"
        if csv_path.exists():
            df = pd.read_csv(csv_path)
        else:
            df = generate_reproducible_dataset(num_samples=1800, seed=self.cfg.ml.random_state, output_path=csv_path)
        for h in self.cfg.ml.prediction_horizons_minutes:
            if h not in self.loaded_bundles:
                self.train(df, horizon_minutes=h, data_source="simulation_synthetic", random_state=self.cfg.ml.random_state)

    def predict(self, feature_dict: Dict[str, float], horizon_minutes: int = 5) -> Dict[str, Any]:
        if horizon_minutes not in self.loaded_bundles:
            self.ensure_models_ready()
        bundle = self.loaded_bundles.get(horizon_minutes) or next(iter(self.loaded_bundles.values()))

        X_row = pd.DataFrame([{col: float(feature_dict.get(col, 0.0)) for col in FEATURE_COLUMNS}])
        t0 = time.perf_counter()
        probs = bundle["classifier"].predict_proba(X_row)[0]
        prob_cong = float(probs[1]) if len(probs) > 1 else float(probs[0])
        reg_out = bundle["regressor"].predict(X_row)[0]
        pred_ms = (time.perf_counter() - t0) * 1000.0

        confidence = round(float(max(prob_cong, 1.0 - prob_cong)), 4)
        exp_bw = float(np.clip(reg_out[0], 0.0, 100.0))
        exp_lat = float(max(1.0, reg_out[1]))
        exp_loss = float(np.clip(reg_out[2], 0.0, 100.0))
        exp_tp = float(max(0.0, reg_out[3]))

        if prob_cong >= 0.70:
            window = f"High risk within {max(1, horizon_minutes - 1)}-{horizon_minutes} minutes"
        elif prob_cong >= 0.45:
            window = f"Moderate risk around {horizon_minutes} minutes"
        else:
            window = f"Low risk over next {horizon_minutes} minutes"

        # Explain top contributing features for this specific sample relative to importance
        imp = bundle["feature_importance"]
        top_factors = [
            {
                "feature": fname,
                "importance": weight,
                "current_value": round(float(X_row.iloc[0][fname]), 3),
            }
            for fname, weight in list(imp.items())[:6]
        ]

        return {
            "horizon_minutes": horizon_minutes,
            "congestion_probability": round(prob_cong, 4),
            "confidence": confidence,
            "potential_congestion_window": window,
            "expected_metrics": {
                "expected_bandwidth_utilization_pct": round(exp_bw, 2),
                "expected_latency_ms": round(exp_lat, 2),
                "expected_packet_loss_pct": round(exp_loss, 3),
                "expected_traffic_load_mbps": round(exp_tp, 2),
            },
            "top_contributing_features": top_factors,
            "model_version": bundle["version"],
            "selected_model": bundle["selected_model"],
            "data_source": bundle["data_source"],
            "is_synthetic_only": bundle["is_synthetic_only"],
            "inference_latency_ms": round(pred_ms, 3),
        }

    def get_evaluation_summary(self) -> List[Dict[str, Any]]:
        self.ensure_models_ready()
        out = []
        for h, b in sorted(self.loaded_bundles.items()):
            out.append(
                {
                    "horizon_minutes": h,
                    "version": b["version"],
                    "selected_model": b["selected_model"],
                    "data_source": b["data_source"],
                    "is_synthetic_only": b["is_synthetic_only"],
                    "train_samples": b["train_samples"],
                    "test_samples": b["test_samples"],
                    "active_metrics": b["active_metrics"],
                    "random_forest": b["rf_metrics"],
                    "alt_model_name": b["alt_model_name"],
                    "alt_metrics": b["alt_metrics"],
                    "regression_metrics": b["regression_metrics"],
                    "feature_importance": dict(list(b["feature_importance"].items())[:8]),
                    "trained_at": b["trained_at"],
                }
            )
        return out


_predictor_instance: Optional[CongestionPredictor] = None


def get_congestion_predictor() -> CongestionPredictor:
    global _predictor_instance
    if _predictor_instance is None:
        _predictor_instance = CongestionPredictor()
    return _predictor_instance
