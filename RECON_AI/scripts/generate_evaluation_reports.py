"""
Generate genuine, reproducible ML evaluation, Algorithm Comparison, and System Experiment reports
from actual model evaluations, SimPy+NetworkX simulations, and NetPulse Group Chat load tests.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.anomaly_detection.isolation_forest import get_anomaly_detector
from backend.diagnosis.bottleneck_classifier import get_bottleneck_classifier
from backend.diagnosis.root_cause import diagnose_root_cause
from backend.optimization.benchmark import run_algorithm_comparison
from backend.prediction.congestion_model import get_congestion_predictor
from backend.prediction.dataset import FEATURE_COLUMNS, generate_reproducible_dataset
from backend.simulation.network_sim import SimulationConfig
from config.settings import ObjectiveWeights, OptimizationConstraints


def main() -> None:
    reports_dir = ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()

    # 1. Reproducible dataset & ML Evaluation
    csv_path = ROOT / "datasets" / "reproducible_telemetry.csv"
    df = generate_reproducible_dataset(num_samples=1800, seed=42, output_path=csv_path)

    predictor = get_congestion_predictor()
    horizons_out = []
    for h in (1, 5, 10):
        horizons_out.append(predictor.train(df, horizon_minutes=h, data_source="simulation_synthetic", random_state=42))

    anom_res = get_anomaly_detector().train(df, data_source="simulation_synthetic")
    bn_res = get_bottleneck_classifier().train(df, data_source="simulation_synthetic")

    ml_lines = [
        "# RECON AI — Machine Learning Evaluation Report",
        f"- **Generated:** {now}",
        "- **Dataset:** `datasets/reproducible_telemetry.csv` (1,800 sequential samples, seed=42, **explicitly tagged simulation_synthetic**)",
        "- **Split Policy:** Strict chronological 80% train / 20% test (zero random shuffling, zero future feature leakage)",
        "",
        "## Model 1: Congestion Prediction (Random Forest vs Alternative Gradient Boosting)",
        "| Horizon | Selected | Accuracy | Precision | Recall | F1-Score | FPR | Inference Latency (ms/sample) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in horizons_out:
        m = r["active_metrics"]
        ml_lines.append(
            f"| {r['horizon_minutes']} min | {r['selected_model']} | {m['accuracy']:.4f} | {m['precision']:.4f} | "
            f"{m['recall']:.4f} | {m['f1_score']:.4f} | {m['false_positive_rate']:.4f} | {m['prediction_latency_ms']:.4f} |"
        )
    ml_lines.extend(
        [
            "",
            "## Model 2: Anomaly Detection (Isolation Forest)",
            f"- **Version:** `{anom_res['version']}`",
            f"- **Baseline Train Samples:** {anom_res['train_samples']}",
            f"- **Observed Anomaly Rate on Mixed Dataset:** {anom_res['observed_anomaly_rate']:.4f}",
            "",
            "## Model 3: Bottleneck Classification (7-Class with Insufficient-Evidence Gate)",
            f"- **Version:** `{bn_res['version']}`",
            f"- **Accuracy:** {bn_res['accuracy']:.4f}",
            f"- **Macro Precision / Recall / F1:** {bn_res['precision_macro']:.4f} / {bn_res['recall_macro']:.4f} / {bn_res['f1_macro']:.4f}",
            f"- **Classes Observed:** {', '.join(bn_res['classes_seen'])}",
        ]
    )
    (reports_dir / "ml_evaluation_report.md").write_text("\n".join(ml_lines), encoding="utf-8")

    # 2. Identical-Condition Optimization Algorithm Comparison
    scenarios = [
        ("Sudden Traffic Spike (8 nodes)", SimulationConfig(num_nodes=8, num_links=15, traffic_intensity=0.95, traffic_pattern="sudden_spike", simulation_duration_sec=5.0, seed=42)),
        ("E-Commerce Heavy Load (12 nodes)", SimulationConfig(num_nodes=12, num_links=24, traffic_intensity=1.05, traffic_pattern="ecommerce", simulation_duration_sec=5.0, seed=77)),
    ]
    cmp_lines = [
        "# RECON AI — Metaheuristic Algorithm Comparison Report",
        f"- **Generated:** {now}",
        "- **Evaluated Algorithms:** Original Routing, ACO, PSO, GA, GWO, SA, ABC, and Adaptive RECON AI",
        "- **Verification:** Every final routing table evaluated with SimPy discrete-event simulation under identical topology, flows, weights, and constraints.",
        "",
    ]
    for title, scfg in scenarios:
        res = run_algorithm_comparison(
            sim_cfg=scfg,
            weights=ObjectiveWeights(),
            constraints=OptimizationConstraints(),
            iterations=25,
            population_size=14,
        )
        cmp_lines.extend(
            [
                f"## Scenario: {title}",
                f"- **Adaptive Selector Choice:** `{res['adaptive_selection']['selected_algorithm']}`",
                f"- **Rationale:** {res['adaptive_selection']['rationale']}",
                f"- **Best Observed Objective:** `{res['best_observed_algorithm']}`",
                "",
                "| Algorithm | Objective J | Exec Time (ms) | Avg Latency (ms) | Packet Loss (%) | Throughput (Mbps) | Congestion Sev | Route Stability | CPU (%) |",
                "|---|---|---|---|---|---|---|---|---|",
            ]
        )
        for row in res["comparisons"]:
            m = row["metrics"]
            cmp_lines.append(
                f"| {row['algorithm']} | {row['objective_score']:.4f} | {row['execution_time_ms']:.1f} | "
                f"{m['avg_latency_ms']:.2f} | {m['packet_loss_pct']:.2f} | {m['throughput_mbps']:.2f} | "
                f"{m['congestion_severity']:.3f} | {m['route_stability']:.3f} | {row['cpu_overhead_pct']:.2f} |"
            )
        cmp_lines.append("")
    (reports_dir / "algorithm_comparison_report.md").write_text("\n".join(cmp_lines), encoding="utf-8")

    # 3. Root-Cause Separation & Experiment Report
    cpu_case = {col: 18.0 for col in FEATURE_COLUMNS}
    cpu_case.update({"bandwidth_utilization_pct": 35.0, "cpu_utilization_pct": 98.0, "latency_ms": 19.0, "packet_loss_pct": 0.1, "server_response_time_ms": 280.0})
    diag_cpu = diagnose_root_cause(cpu_case, has_alternative_paths=True)

    net_case = {col: 25.0 for col in FEATURE_COLUMNS}
    net_case.update({"bandwidth_utilization_pct": 92.0, "cpu_utilization_pct": 45.0, "latency_ms": 158.0, "packet_loss_pct": 3.8, "network_queue_length": 48.0})
    diag_net = diagnose_root_cause(net_case, has_alternative_paths=True)

    exp_lines = [
        "# RECON AI — System Experiment & Root-Cause Validation Report",
        f"- **Generated:** {now}",
        "",
        "## Experiment 1: CPU Bottleneck vs Network Congestion Separation",
        f"- **Input:** CPU=98.0%, Network Bandwidth=35.0%, Latency=19.0 ms",
        f"- **Diagnosed Bottleneck:** `{diag_cpu.primary_bottleneck}` (confidence={diag_cpu.confidence:.2f})",
        f"- **Network Rerouting Recommended?** `{diag_cpu.is_network_solvable}`",
        f"- **Explanation:** {diag_cpu.rerouting_explanation}",
        "",
        "## Experiment 2: True Network Bandwidth Congestion",
        f"- **Input:** Bandwidth=92.0%, Loss=3.8%, Latency=158.0 ms, CPU=45.0%",
        f"- **Diagnosed Bottleneck:** `{diag_net.primary_bottleneck}` (confidence={diag_net.confidence:.2f})",
        f"- **Network Rerouting Recommended?** `{diag_net.is_network_solvable}`",
        f"- **Explanation:** {diag_net.rerouting_explanation}",
    ]
    (reports_dir / "experiment_report.md").write_text("\n".join(exp_lines), encoding="utf-8")
    print("Reports generated successfully in", reports_dir)


if __name__ == "__main__":
    main()
