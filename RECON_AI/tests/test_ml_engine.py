"""Automated tests for RECON AI Machine Learning & Root-Cause Diagnosis Engine."""

from backend.anomaly_detection.isolation_forest import AnomalyDetector
from backend.diagnosis.bottleneck_classifier import BottleneckClassifier
from backend.diagnosis.root_cause import diagnose_root_cause
from backend.prediction.congestion_model import CongestionPredictor
from backend.prediction.dataset import FEATURE_COLUMNS, generate_reproducible_dataset
from backend.services.solution_engine import build_recommendation


def test_reproducible_dataset_and_ml_evaluation(tmp_path):
    csv_file = tmp_path / "test_telemetry.csv"
    df = generate_reproducible_dataset(num_samples=450, seed=42, output_path=csv_file)
    assert csv_file.exists()
    assert len(df) == 450
    assert df["is_synthetic"].all()

    predictor = CongestionPredictor()
    for horizon in (1, 5, 10):
        res = predictor.train(df, horizon_minutes=horizon, data_source="simulation_synthetic", random_state=42)
        assert res["is_synthetic_only"] is True
        m = res["active_metrics"]
        assert 0.0 <= m["accuracy"] <= 1.0
        assert 0.0 <= m["precision"] <= 1.0
        assert 0.0 <= m["recall"] <= 1.0
        assert 0.0 <= m["f1_score"] <= 1.0
        assert 0.0 <= m["false_positive_rate"] <= 1.0
        assert m["prediction_latency_ms"] >= 0.0

    # Test single-sample inference
    sample = {col: float(df.iloc[-1][col]) for col in FEATURE_COLUMNS}
    pred = predictor.predict(sample, horizon_minutes=5)
    assert 0.0 <= pred["congestion_probability"] <= 1.0
    assert len(pred["top_contributing_features"]) >= 3
    assert pred["is_synthetic_only"] is True


def test_isolation_forest_anomaly_detection():
    df = generate_reproducible_dataset(num_samples=350, seed=42)
    detector = AnomalyDetector()
    detector.train(df, data_source="simulation_synthetic")

    normal_sample = {
        "bandwidth_utilization_pct": 30.0,
        "upload_mbps": 12.0,
        "download_mbps": 18.0,
        "available_bandwidth_mbps": 70.0,
        "packet_loss_pct": 0.05,
        "latency_ms": 14.0,
        "jitter_ms": 1.2,
        "throughput_mbps": 30.0,
        "active_connections": 60.0,
        "network_queue_length": 3.0,
        "traffic_burst_ratio": 1.0,
        "connection_failures": 0.0,
        "cpu_utilization_pct": 28.0,
        "ram_utilization_pct": 45.0,
        "disk_utilization_pct": 40.0,
        "requests_per_second": 45.0,
        "server_response_time_ms": 38.0,
        "request_timeout_rate_pct": 0.0,
        "db_response_time_ms": 18.0,
        "db_pool_usage_pct": 22.0,
        "app_error_rate_pct": 0.2,
    }
    res_norm = detector.detect(normal_sample)
    assert res_norm["anomaly_detected"] is False

    spike_sample = dict(normal_sample)
    spike_sample.update({
        "bandwidth_utilization_pct": 96.0,
        "packet_loss_pct": 6.5,
        "latency_ms": 210.0,
        "traffic_burst_ratio": 4.2,
        "connection_failures": 12.0,
    })
    res_anom = detector.detect(spike_sample)
    assert res_anom["anomaly_detected"] is True
    assert len(res_anom["anomaly_types"]) >= 2


def test_bottleneck_separation_and_insufficient_evidence():
    df = generate_reproducible_dataset(num_samples=450, seed=42)
    clf = BottleneckClassifier()
    clf.train(df, data_source="simulation_synthetic")

    # 1. Sparse/insufficient evidence must NOT force a bottleneck
    sparse = {col: 0.0 for col in FEATURE_COLUMNS}
    sparse["cpu_utilization_pct"] = 15.0
    diag_sparse = diagnose_root_cause(sparse)
    assert diag_sparse.primary_bottleneck == "Unknown or insufficient evidence"
    assert diag_sparse.evidence_sufficient is False

    # 2. CPU=98% with Network=35% must NOT blame network or recommend rerouting
    cpu_overload = {col: 15.0 for col in FEATURE_COLUMNS}
    cpu_overload.update({
        "bandwidth_utilization_pct": 35.0,
        "cpu_utilization_pct": 98.0,
        "ram_utilization_pct": 52.0,
        "packet_loss_pct": 0.1,
        "latency_ms": 18.0,
        "server_response_time_ms": 290.0,
        "requests_per_second": 160.0,
    })
    diag_cpu = diagnose_root_cause(cpu_overload, has_alternative_paths=True)
    assert diag_cpu.primary_bottleneck == "CPU bottleneck"
    assert diag_cpu.is_network_solvable is False
    assert "will not" in diag_cpu.rerouting_explanation.lower()
    rec_cpu = build_recommendation("srv-1", cpu_overload, diag_cpu, has_alternative_paths=True)
    assert rec_cpu["action_category"] == "server"

    # 3. Database bottleneck must recommend DB optimization, not rerouting
    db_stall = {col: 20.0 for col in FEATURE_COLUMNS}
    db_stall.update({
        "bandwidth_utilization_pct": 38.0,
        "cpu_utilization_pct": 50.0,
        "db_response_time_ms": 260.0,
        "db_pool_usage_pct": 91.0,
        "server_response_time_ms": 340.0,
    })
    diag_db = diagnose_root_cause(db_stall, has_alternative_paths=True)
    assert diag_db.primary_bottleneck == "Database bottleneck"
    assert diag_db.is_network_solvable is False
    rec_db = build_recommendation("ecom-1", db_stall, diag_db, has_alternative_paths=True)
    assert rec_db["action_category"] == "application_db"

    # 4. Network congestion with no alt paths -> QoS/shaping instead of rerouting
    net_cong = {col: 25.0 for col in FEATURE_COLUMNS}
    net_cong.update({
        "bandwidth_utilization_pct": 91.0,
        "packet_loss_pct": 3.5,
        "latency_ms": 160.0,
        "cpu_utilization_pct": 42.0,
        "network_queue_length": 44.0,
    })
    diag_no_alt = diagnose_root_cause(net_cong, has_alternative_paths=False)
    assert diag_no_alt.is_network_solvable is False
    rec_no_alt = build_recommendation("edge-1", net_cong, diag_no_alt, has_alternative_paths=False)
    assert rec_no_alt["action_category"] == "network_qos"
