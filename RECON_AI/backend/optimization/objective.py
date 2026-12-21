"""Multi-objective cost evaluation, hard constraint checking, and Pareto frontier analysis."""

from __future__ import annotations

import os
import time
from typing import Any, Dict, List, Tuple

import psutil

from backend.optimization.base import OptimizationProblem, OptimizationResult
from backend.simulation.network_sim import (
    NetworkTopologySpec,
    RoutingTable,
    SimulationMetrics,
    run_network_simulation,
)


def validate_routing_constraints(
    spec: NetworkTopologySpec,
    routing: RoutingTable,
    metrics: SimulationMetrics,
    problem: OptimizationProblem,
) -> Tuple[bool, List[str], float]:
    """Validate hard routing constraints and compute penalty if violated."""
    violations: List[str] = []
    penalty = 0.0
    g = spec.graph

    for flow in spec.flows:
        path = routing.get(flow.flow_id)
        if not path or len(path) < 2:
            violations.append(f"Flow {flow.flow_id} missing valid path")
            penalty += 2.0
            continue
        if path[0] != flow.source or path[-1] != flow.destination:
            violations.append(f"Flow {flow.flow_id} endpoints mismatch")
            penalty += 2.0
        if problem.constraints.disallow_loops and len(set(path)) != len(path):
            violations.append(f"Flow {flow.flow_id} contains routing loop")
            penalty += 2.0
        for i in range(len(path) - 1):
            if not g.has_edge(path[i], path[i + 1]):
                violations.append(f"Flow {flow.flow_id} uses non-existent edge {path[i]}-{path[i+1]}")
                penalty += 2.0

    if metrics.max_utilization_pct > problem.constraints.max_link_utilization_pct:
        over = metrics.max_utilization_pct - problem.constraints.max_link_utilization_pct
        violations.append(
            f"Link capacity ceiling exceeded ({metrics.max_utilization_pct:.1f}% > {problem.constraints.max_link_utilization_pct:.1f}%)"
        )
        penalty += 0.35 + (over / 50.0)

    if problem.constraints.preserve_existing_connections:
        change_ratio = metrics.route_changes / max(len(spec.flows), 1)
        if change_ratio > problem.constraints.max_route_changes_ratio:
            violations.append(
                f"Route churn ({change_ratio:.2f}) exceeds stability policy ({problem.constraints.max_route_changes_ratio:.2f})"
            )
            penalty += 0.25 + (change_ratio - problem.constraints.max_route_changes_ratio)

    return len(violations) == 0, violations, penalty


def evaluate_candidate(
    problem: OptimizationProblem,
    routing: RoutingTable,
    elapsed_ms: float = 0.0,
    discrete_event: bool = False,
) -> Tuple[float, Dict[str, float], SimulationMetrics, bool, List[str]]:
    """
    Evaluate multi-objective cost:
    J = w1(Delay) + w2(PacketLoss) + w3(Congestion) + w4(RouteChangeCost) + w5(OptimizationOverhead) + Penalty
    """
    w = problem.weights.normalized()
    metrics = run_network_simulation(
        problem.spec,
        routing=routing,
        baseline_routing=problem.spec.baseline_routes,
        discrete_event=discrete_event,
    )
    ok, violations, penalty = validate_routing_constraints(problem.spec, routing, metrics, problem)

    # Normalize each term onto ~[0, 1] scale
    delay_norm = min(1.5, metrics.avg_latency_ms / 120.0)
    loss_norm = min(1.5, metrics.packet_loss_pct / 10.0)
    cong_norm = min(1.5, metrics.congestion_severity)
    route_change_cost = 1.0 - metrics.route_stability
    overhead_norm = min(1.0, (elapsed_ms / 1000.0) / max(problem.constraints.max_optimization_time_seconds, 0.5))

    j = (
        w.delay * delay_norm
        + w.packet_loss * loss_norm
        + w.congestion * cong_norm
        + w.route_change_cost * route_change_cost
        + w.optimization_overhead * overhead_norm
        + penalty
    )

    breakdown = {
        "delay_term": w.delay * delay_norm,
        "packet_loss_term": w.packet_loss * loss_norm,
        "congestion_term": w.congestion * cong_norm,
        "route_change_term": w.route_change_cost * route_change_cost,
        "overhead_term": w.optimization_overhead * overhead_norm,
        "constraint_penalty": penalty,
    }
    return j, breakdown, metrics, ok, violations


def vector_to_routing(spec: NetworkTopologySpec, indices: List[int]) -> RoutingTable:
    routing: RoutingTable = {}
    for i, flow in enumerate(spec.flows):
        paths = spec.candidate_paths[flow.flow_id]
        idx = int(indices[i]) % len(paths)
        routing[flow.flow_id] = paths[idx]
    return routing


def finalize_result(
    algorithm: str,
    problem: OptimizationProblem,
    best_routing: RoutingTable,
    start_wall: float,
    start_cpu: float,
    start_rss_mb: float,
    iterations_completed: int,
    convergence_history: List[float],
    pareto_pool: List[Dict[str, Any]],
) -> OptimizationResult:
    """Measure real final SimPy discrete-event performance and resource overhead."""
    elapsed_ms = (time.perf_counter() - start_wall) * 1000.0
    proc = psutil.Process(os.getpid())
    cpu_time = proc.cpu_times()
    cpu_delta = max(0.0, (cpu_time.user + cpu_time.system) - start_cpu)
    wall_s = max(elapsed_ms / 1000.0, 0.001)
    cpu_pct = min(100.0, (cpu_delta / wall_s) * 100.0 / max(psutil.cpu_count() or 1, 1))
    mem_mb = max(0.0, (proc.memory_info().rss / (1024 * 1024)) - start_rss_mb)

    j, breakdown, sim_metrics, ok, violations = evaluate_candidate(
        problem,
        best_routing,
        elapsed_ms=elapsed_ms,
        discrete_event=True,
    )

    return OptimizationResult(
        algorithm=algorithm,
        best_routing=best_routing,
        objective_score=j,
        objective_breakdown=breakdown,
        metrics=sim_metrics,
        execution_time_ms=elapsed_ms,
        iterations_completed=iterations_completed,
        cpu_overhead_pct=cpu_pct,
        memory_overhead_mb=mem_mb,
        constraints_satisfied=ok,
        constraint_violations=violations,
        convergence_history=convergence_history,
        pareto_candidates=extract_pareto_frontier(pareto_pool),
    )


def extract_pareto_frontier(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Return non-dominated solutions across (avg_latency_ms minimize, packet_loss_pct minimize, route_stability maximize).
    """
    if not candidates:
        return []
    # Deduplicate by rounded tuple
    unique: Dict[Tuple[float, float, float], Dict[str, Any]] = {}
    for c in candidates:
        key = (round(c["latency_ms"], 2), round(c["packet_loss_pct"], 3), round(c["route_stability"], 3))
        if key not in unique or c["objective_score"] < unique[key]["objective_score"]:
            unique[key] = c

    items = list(unique.values())
    frontier: List[Dict[str, Any]] = []
    for a in items:
        dominated = False
        for b in items:
            if a is b:
                continue
            better_or_eq = (
                b["latency_ms"] <= a["latency_ms"]
                and b["packet_loss_pct"] <= a["packet_loss_pct"]
                and b["route_stability"] >= a["route_stability"]
            )
            strictly_better = (
                b["latency_ms"] < a["latency_ms"]
                or b["packet_loss_pct"] < a["packet_loss_pct"]
                or b["route_stability"] > a["route_stability"]
            )
            if better_or_eq and strictly_better:
                dominated = True
                break
        if not dominated:
            frontier.append(a)

    frontier.sort(key=lambda x: x["objective_score"])
    return frontier[:10]
