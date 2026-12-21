"""Identical-condition comparison benchmark across Baseline, ACO, PSO, GA, GWO, SA, ABC, and Adaptive."""

from __future__ import annotations

from typing import Any, Dict, List

from backend.optimization.adaptive_selector import ALGORITHM_REGISTRY, get_adaptive_selector
from backend.optimization.base import OptimizationProblem
from backend.optimization.objective import evaluate_candidate, extract_pareto_frontier
from backend.simulation.network_sim import (
    SimulationConfig,
    create_topology_spec,
)
from config.settings import ObjectiveWeights, OptimizationConstraints, load_config


def run_algorithm_comparison(
    sim_cfg: SimulationConfig,
    weights: ObjectiveWeights | None = None,
    constraints: OptimizationConstraints | None = None,
    iterations: int = 30,
    population_size: int = 16,
) -> Dict[str, Any]:
    """
    Evaluate Original Routing + all 6 metaheuristics + Adaptive RECON AI selection
    on the exact same topology, flows, constraints, and seed.
    """
    cfg = load_config()
    w = weights or cfg.optimization.weights
    c = constraints or cfg.optimization.constraints

    spec = create_topology_spec(sim_cfg)
    problem = OptimizationProblem(
        spec=spec,
        weights=w,
        constraints=c,
        iterations=iterations,
        population_size=population_size,
        seed=sim_cfg.seed,
    )

    # 1. Original baseline routing via SimPy discrete-event simulation
    base_j, base_breakdown, base_metrics, base_ok, base_violations = evaluate_candidate(
        problem, spec.baseline_routes, elapsed_ms=0.0, discrete_event=True
    )
    baseline_entry = {
        "algorithm": "Original Routing",
        "objective_score": round(base_j, 5),
        "objective_breakdown": {k: round(v, 5) for k, v in base_breakdown.items()},
        "execution_time_ms": 0.0,
        "iterations_completed": 0,
        "cpu_overhead_pct": 0.0,
        "memory_overhead_mb": 0.0,
        "constraints_satisfied": base_ok,
        "constraint_violations": base_violations,
        "metrics": base_metrics.to_dict(),
        "convergence_history": [round(base_j, 5)],
        "routes": {str(fid): path for fid, path in spec.baseline_routes.items()},
    }

    selector = get_adaptive_selector()
    decision = selector.select_algorithm(problem, baseline_congestion_severity=base_metrics.congestion_severity)

    results_list: List[Dict[str, Any]] = [baseline_entry]
    pareto_pool: List[Dict[str, Any]] = [
        {
            "algorithm": "Original Routing",
            "objective_score": round(base_j, 5),
            "latency_ms": round(base_metrics.avg_latency_ms, 3),
            "packet_loss_pct": round(base_metrics.packet_loss_pct, 3),
            "route_stability": round(base_metrics.route_stability, 4),
        }
    ]

    adaptive_entry = None
    for alg_name, optimizer in ALGORITHM_REGISTRY.items():
        res = optimizer.optimize(problem)
        selector._record_history(spec, res, base_metrics.congestion_severity)
        summary = res.to_summary_dict()
        results_list.append(summary)
        pareto_pool.extend(res.pareto_candidates)
        if alg_name == decision.selected_algorithm:
            adaptive_entry = dict(summary)
            adaptive_entry["algorithm"] = f"Adaptive ({alg_name})"

    if adaptive_entry is not None:
        results_list.append(adaptive_entry)

    # Identify best observed algorithm (lowest objective score among the 6 metaheuristics)
    meta_only = [r for r in results_list if r["algorithm"] in ALGORITHM_REGISTRY]
    best_observed = min(meta_only, key=lambda r: r["objective_score"]) if meta_only else baseline_entry

    return {
        "topology_summary": {
            "num_nodes": spec.graph.number_of_nodes(),
            "num_links": spec.graph.number_of_edges(),
            "num_flows": len(spec.flows),
            "traffic_pattern": sim_cfg.traffic_pattern,
            "traffic_intensity": sim_cfg.traffic_intensity,
            "seed": sim_cfg.seed,
        },
        "adaptive_selection": decision.to_dict(),
        "best_observed_algorithm": best_observed["algorithm"],
        "comparisons": results_list,
        "pareto_frontier": extract_pareto_frontier(pareto_pool),
    }
