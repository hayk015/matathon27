"""Model 2: Isolation Forest anomaly detection for network and server telemetry."""

from backend.anomaly_detection.isolation_forest import AnomalyDetector, get_anomaly_detector

__all__ = ["AnomalyDetector", "get_anomaly_detector"]
