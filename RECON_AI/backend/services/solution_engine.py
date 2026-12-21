"""Intelligent Congestion Solution Engine selecting appropriate Network, App, or Server actions."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from backend.diagnosis.root_cause import RootCauseDiagnosis
from backend.optimization.adaptive_selector import SelectionDecision
from backend.optimization.base import OptimizationResult
from backend.simulation.network_sim import SimulationMetrics


def build_recommendation(
    client_id: str,
    features: Dict[str, float],
    diagnosis: RootCauseDiagnosis,
    baseline_metrics: Optional[SimulationMetrics] = None,
    opt_decision: Optional[SelectionDecision] = None,
    opt_result: Optional[OptimizationResult] = None,
    has_alternative_paths: bool = True,
) -> Dict[str, Any]:
    """
    Construct a comprehensive, infrastructure-aware corrective recommendation.
    Never recommends rerouting when CPU/RAM/DB/App is the root cause or no alt paths exist.
    """
    rec_id = f"REC-{uuid.uuid4().hex[:8].upper()}"
    bn = diagnosis.primary_bottleneck

    # Default healthy / inconclusive response (no disruptive action recommended)
    if not diagnosis.evidence_sufficient:
        return {
            "id": rec_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "client_id": client_id,
            "bottleneck": bn,
            "identified_problem": "No confirmed congestion or resource bottleneck requiring intervention.",
            "root_cause_evidence": diagnosis.evidence,
            "recommended_action": "Continue passive monitoring (no action required)",
            "action_category": "monitoring",
            "action_params": {},
            "expected_improvement": {"summary": "System operating within healthy thresholds."},
            "estimated_cost": "Zero",
            "risk_level": "None",
            "resource_overhead": "Negligible",
            "confidence_level": round(diagnosis.confidence, 4),
            "rollback_method": "Not applicable",
            "status": "advisory",
            "optimization": {},
            "before_metrics": features,
        }

    # Case 1: Network bandwidth or queue bottleneck WITH alternative paths + optimization result
    if diagnosis.is_network_solvable and has_alternative_paths and opt_result is not None and baseline_metrics is not None:
        lat_imp = baseline_metrics.avg_latency_ms - opt_result.metrics.avg_latency_ms
        loss_imp = baseline_metrics.packet_loss_pct - opt_result.metrics.packet_loss_pct
        cong_imp = (baseline_metrics.congestion_severity - opt_result.metrics.congestion_severity) * 100.0
        alg = opt_result.algorithm

        if opt_result.metrics.avg_latency_ms <= baseline_metrics.avg_latency_ms and opt_result.constraints_satisfied:
            action_name = f"Congestion-aware traffic rerouting & load balancing via {alg}"
            expected = {
                "latency_delta_ms": round(-lat_imp, 2),
                "packet_loss_delta_pct": round(-loss_imp, 3),
                "congestion_reduction_pct": round(cong_imp, 2),
                "throughput_mbps": round(opt_result.metrics.throughput_mbps, 2),
                "route_stability": round(opt_result.metrics.route_stability, 3),
                "summary": (
                    f"Reduces avg latency by {lat_imp:.1f} ms and packet loss by {loss_imp:.2f}% "
                    f"using {opt_result.metrics.route_changes} route adjustment(s)."
                ),
            }
        else:
            # Honest reporting when rerouting alone cannot satisfy capacity limits
            action_name = "Traffic shaping & QoS prioritization + partial load distribution"
            expected = {
                "latency_delta_ms": round(-lat_imp, 2),
                "packet_loss_delta_pct": round(-loss_imp, 3),
                "summary": (
                    f"Rerouting alone ({alg}) hit capacity/stability constraints; combine traffic shaping "
                    f"and QoS queue prioritization for latency-sensitive flows."
                ),
            }

        return {
            "id": rec_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "client_id": client_id,
            "bottleneck": bn,
            "identified_problem": f"{bn} detected with alternative multi-path capacity available.",
            "root_cause_evidence": diagnosis.evidence + [diagnosis.rerouting_explanation],
            "recommended_action": action_name,
            "action_category": "network",
            "action_params": {
                "routes": {str(k): v for k, v in opt_result.best_routing.items()},
                "qos_policy": "prioritize_interactive_and_checkout",
                "selected_algorithm": alg,
            },
            "expected_improvement": expected,
            "estimated_cost": "Low (configuration / flow table update)",
            "risk_level": "Low" if opt_result.metrics.route_stability >= 0.6 else "Medium",
            "resource_overhead": (
                f"CPU {opt_result.cpu_overhead_pct:.1f}%, RAM +{opt_result.memory_overhead_mb:.2f} MB "
                f"({opt_result.execution_time_ms:.0f} ms)"
            ),
            "confidence_level": round(diagnosis.confidence, 4),
            "rollback_method": "Restore pre-action routing & QoS policy snapshot via Rollback control.",
            "status": "pending",
            "optimization": {
                "selection_decision": opt_decision.to_dict() if opt_decision else {},
                "result": opt_result.to_summary_dict(),
                "baseline_metrics": baseline_metrics.to_dict(),
            },
            "before_metrics": features,
        }

    # Case 2: Network bottleneck WITHOUT alternative paths -> Traffic Shaping / QoS / Queue Mgmt
    if bn in ("Network bandwidth congestion", "Connection or queue bottleneck") and not has_alternative_paths:
        return {
            "id": rec_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "client_id": client_id,
            "bottleneck": bn,
            "identified_problem": f"{bn} with single-path topology (no alternative physical/logical route).",
            "root_cause_evidence": diagnosis.evidence + [diagnosis.rerouting_explanation],
            "recommended_action": "Apply QoS prioritization, traffic shaping, and active queue management",
            "action_category": "network_qos",
            "action_params": {
                "qos_policy": "strict_priority_interactive",
                "rate_limit_rps": max(20, int(features.get("requests_per_second", 60) * 0.8)),
            },
            "expected_improvement": {
                "summary": "Protects critical API/checkout/chat packets from tail-drop queueing delay without requiring alt routes."
            },
            "estimated_cost": "Low (software QoS / rate limit policy)",
            "risk_level": "Low",
            "resource_overhead": "Minimal (<1% CPU)",
            "confidence_level": round(diagnosis.confidence, 4),
            "rollback_method": "Revert QoS policy to default FIFO queueing.",
            "status": "pending",
            "optimization": {},
            "before_metrics": features,
        }

    # Case 3: CPU Bottleneck -> Worker allocation / Request throttling / Load distribution
    if bn == "CPU bottleneck":
        rps = float(features.get("requests_per_second", 50.0))
        return {
            "id": rec_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "client_id": client_id,
            "bottleneck": bn,
            "identified_problem": (
                f"Server CPU bottleneck ({features.get('cpu_utilization_pct', 0):.1f}% CPU vs "
                f"{features.get('bandwidth_utilization_pct', 0):.1f}% network utilization)."
            ),
            "root_cause_evidence": diagnosis.evidence + [diagnosis.rerouting_explanation],
            "recommended_action": "Rebalance worker allocation, enable response caching, and throttle non-critical requests",
            "action_category": "server",
            "action_params": {
                "worker_target": "auto_match_physical_cores",
                "rate_limit_rps": max(15, int(rps * 0.78)),
                "qos_policy": "throttle_heavy_endpoints",
            },
            "expected_improvement": {
                "summary": "Reduces CPU contention by shedding/caching expensive endpoints and tuning worker concurrency."
            },
            "estimated_cost": "Low to Moderate (config tuning / optional horizontal worker scaling)",
            "risk_level": "Low",
            "resource_overhead": "Reduces CPU overhead; negligible memory footprint",
            "confidence_level": round(diagnosis.confidence, 4),
            "rollback_method": "Restore previous worker pool count and remove RPS rate cap.",
            "status": "pending",
            "optimization": {},
            "before_metrics": features,
        }

    # Case 4: RAM Bottleneck
    if bn == "RAM bottleneck":
        return {
            "id": rec_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "client_id": client_id,
            "bottleneck": bn,
            "identified_problem": f"Server memory pressure ({features.get('ram_utilization_pct', 0):.1f}% RAM used).",
            "root_cause_evidence": diagnosis.evidence + [diagnosis.rerouting_explanation],
            "recommended_action": "Cap in-memory buffers/connections, prune stale sessions, and scale server memory",
            "action_category": "server",
            "action_params": {
                "worker_target": "reduce_memory_heavy_workers",
                "rate_limit_rps": max(15, int(features.get("requests_per_second", 40) * 0.85)),
            },
            "expected_improvement": {
                "summary": "Prevents OS swapping and OOM kills by bounding per-worker memory and active session buffers."
            },
            "estimated_cost": "Low (config cap) to Moderate (RAM upgrade)",
            "risk_level": "Low",
            "resource_overhead": "Frees RAM immediately",
            "confidence_level": round(diagnosis.confidence, 4),
            "rollback_method": "Restore prior worker count and session buffer limits.",
            "status": "pending",
            "optimization": {},
            "before_metrics": features,
        }

    # Case 5: Database Bottleneck
    if bn == "Database bottleneck":
        return {
            "id": rec_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "client_id": client_id,
            "bottleneck": bn,
            "identified_problem": (
                f"Database contention (query latency={features.get('db_response_time_ms', 0):.1f}ms, "
                f"pool={features.get('db_pool_usage_pct', 0):.1f}%)."
            ),
            "root_cause_evidence": diagnosis.evidence + [diagnosis.rerouting_explanation],
            "recommended_action": "Optimize connection pooling, enable read-query caching, and prioritize checkout queries",
            "action_category": "application_db",
            "action_params": {
                "db_pool_target": "tune_pool_size_and_idle_timeout",
                "qos_policy": "cache_read_heavy_catalog_queries",
            },
            "expected_improvement": {
                "summary": "Relieves DB connection wait queues and offloads repetitive read queries from the database."
            },
            "estimated_cost": "Low (pooling & cache tuning)",
            "risk_level": "Low",
            "resource_overhead": "Small cache RAM allocation (~50-150 MB)",
            "confidence_level": round(diagnosis.confidence, 4),
            "rollback_method": "Revert connection-pool size and disable query cache layer.",
            "status": "pending",
            "optimization": {},
            "before_metrics": features,
        }

    # Case 6: Application processing bottleneck
    return {
        "id": rec_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "client_id": client_id,
        "bottleneck": bn,
        "identified_problem": (
            f"Application tier latency ({features.get('server_response_time_ms', 0):.1f}ms, "
            f"error rate={features.get('app_error_rate_pct', 0):.2f}%)."
        ),
        "root_cause_evidence": diagnosis.evidence + [diagnosis.rerouting_explanation],
        "recommended_action": "Enable API response caching, request prioritization, and slow-endpoint throttling",
        "action_category": "application",
        "action_params": {
            "rate_limit_rps": max(20, int(features.get("requests_per_second", 50) * 0.85)),
            "qos_policy": "prioritize_critical_api_routes",
        },
        "expected_improvement": {
            "summary": "Stabilizes p95 API latency and lowers error rate under burst load."
        },
        "estimated_cost": "Low",
        "risk_level": "Low",
        "resource_overhead": "Minimal (<2% CPU)",
        "confidence_level": round(diagnosis.confidence, 4),
        "rollback_method": "Disable endpoint throttling & restore previous API gateway config.",
        "status": "pending",
        "optimization": {},
        "before_metrics": features,
    }
