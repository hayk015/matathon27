"""Adaptive algorithm selector evaluating topology, traffic, hardware, stability, and history."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import psutil

from backend.database.db import get_db
from backend.optimization.abc import ABCOptimizer
from backend.optimization.aco import ACOOptimizer
from backend.optimization.base import BaseOptimizer, OptimizationProblem, OptimizationResult
from backend.optimization.genetic_algorithm import GeneticAlgorithmOptimizer
from backend.optimization.gwo import GWOOptimizer
from backend.optimization.pso import PSOOptimizer
from backend.optimization.simulated_annealing import SimulatedAnnealingOptimizer
from backend.simulation.network_sim import NetworkTopologySpec, run_network_simulation


ALGORITHM_REGISTRY: Dict[str, BaseOptimizer] = {
    "ACO": ACOOptimizer(),
    "PSO": PSOOptimizer(),
    "GA": GeneticAlgorithmOptimizer(),
    "GWO": GWOOptimizer(),
    "SA": SimulatedAnnealingOptimizer(),
    "ABC": ABCOptimizer(),
}


@dataclass
class SelectionDecision:
    selected_algorithm: str
    suitability_scores: Dict[str, float]
    context_features: Dict[str, Any]
    rationale: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "selected_algorithm": self.selected_algorithm,
            "suitability_scores": {k: round(v, 4) for k, v in self.suitability_scores.items()},
            "context_features": self.context_features,
            "rationale": self.rationale,
        }


class AdaptiveAlgorithmSelector:
    """
    Context-aware heuristic + historical-performance selector across ACO, PSO, GA, GWO, SA, and ABC.
    """

    def select_algorithm(
        self,
        problem: OptimizationProblem,
        baseline_congestion_severity: Optional[float] = None,
    ) -> SelectionDecision:
        spec = problem.spec
        n_nodes = spec.graph.number_of_nodes()
        n_links = spec.graph.number_of_edges()
        max_edges = max(n_nodes * (n_nodes - 1) / 2.0, 1.0)
        topology_density = n_links / max_edges

        path_counts = [len(v) for v in spec.candidate_paths.values()]
        avg_paths = sum(path_counts) / max(len(path_counts), 1)

        if baseline_congestion_severity is None:
            base_m = run_network_simulation(spec, discrete_event=False)
            cong_sev = base_m.congestion_severity
        else:
            cong_sev = baseline_congestion_severity

        traffic_intensity = spec.config.traffic_intensity
        time_budget = problem.constraints.max_optimization_time_seconds
        avail_cpu_pct = max(0.0, 100.0 - float(psutil.cpu_percent(interval=None)))
        avail_ram_mb = float(psutil.virtual_memory().available) / (1024 * 1024)
        route_stability_pref = problem.weights.normalized().route_change_cost

        context = {
            "network_nodes": n_nodes,
            "network_links": n_links,
            "topology_density": round(topology_density, 3),
            "avg_available_paths": round(avg_paths, 2),
            "traffic_intensity": round(traffic_intensity, 3),
            "congestion_severity": round(cong_sev, 3),
            "time_budget_sec": round(time_budget, 2),
            "available_cpu_pct": round(avail_cpu_pct, 1),
            "available_ram_mb": round(avail_ram_mb, 1),
            "route_stability_weight": round(route_stability_pref, 3),
        }

        # Multi-criteria suitability scoring (each starts neutral at 0.50)
        scores: Dict[str, float] = {alg: 0.50 for alg in ALGORITHM_REGISTRY}
        reasons: Dict[str, List[str]] = {alg: [] for alg in ALGORITHM_REGISTRY}

        # 1. Tight time or constrained CPU/RAM favors SA (single-trajectory) and GWO (low operator overhead)
        if time_budget <= 1.5 or avail_cpu_pct < 25.0 or avail_ram_mb < 512.0:
            scores["SA"] += 0.30
            scores["GWO"] += 0.18
            scores["GA"] -= 0.10
            reasons["SA"].append("tight compute/time budget favors single-solution annealing")
            reasons["GWO"].append("lightweight leadership update suits limited CPU")

        # 2. High path multiplicity + severe congestion favors population exploration (PSO / GA / ABC)
        if avg_paths >= 3.5 and cong_sev >= 0.55:
            scores["PSO"] += 0.22
            scores["GA"] += 0.20
            scores["ABC"] += 0.18
            reasons["PSO"].append("high path multiplicity and severe congestion fit swarm search")
            reasons["GA"].append("diverse crossover resolves multi-flow congestion")
            reasons["ABC"].append("scout bees escape local congestion traps")

        # 3. Large topologies (nodes >= 12) favor GA / GWO / PSO global search
        if n_nodes >= 12:
            scores["GA"] += 0.16
            scores["GWO"] += 0.14
            scores["SA"] -= 0.08
            reasons["GA"].append("large topology benefits from crossover recombination")
            reasons["GWO"].append("hierarchical exploration scales to larger graphs")

        # 4. Sparse / structured topologies with moderate traffic fit ACO pheromone trails
        if topology_density <= 0.48 and 0.35 <= cong_sev <= 0.78:
            scores["ACO"] += 0.20
            reasons["ACO"].append("structured multi-hop topology aligns with pheromone path reinforcement")

        # 5. High route stability requirement favors SA (local incremental moves) and ACO
        if route_stability_pref >= 0.18:
            scores["SA"] += 0.14
            scores["ACO"] += 0.10
            reasons["SA"].append("incremental neighbor moves preserve existing connection stability")

        # 6. Bursty / uneven traffic spikes favor ABC scout reset and PSO velocity momentum
        if spec.config.traffic_pattern in ("sudden_spike", "bursty", "uneven"):
            scores["ABC"] += 0.16
            scores["PSO"] += 0.12
            reasons["ABC"].append("scout-phase diversification adapts well to uneven/bursty demands")

        # 7. Incorporate real stored historical performance from SQLite
        hist_rows = get_db().get_algorithm_history(limit=200)
        if hist_rows:
            by_alg: Dict[str, List[Dict[str, Any]]] = {}
            for r in hist_rows:
                by_alg.setdefault(r["algorithm"], []).append(r)
            for alg, rows in by_alg.items():
                if alg not in scores:
                    continue
                # Filter roughly similar scale if available
                similar = [r for r in rows if abs(r["network_size"] - n_nodes) <= 6] or rows
                avg_obj = sum(r["objective_score"] for r in similar) / len(similar)
                avg_ms = sum(r["execution_time_ms"] for r in similar) / len(similar)
                # Lower objective and lower runtime boost suitability
                hist_bonus = max(-0.12, min(0.22, (0.65 - avg_obj) * 0.35))
                speed_bonus = max(-0.05, min(0.08, (1500.0 - avg_ms) / 15000.0))
                scores[alg] += hist_bonus + speed_bonus
                reasons[alg].append(f"historical avg objective={avg_obj:.3f} across {len(similar)} runs")

        selected = max(scores, key=scores.get)
        reason_text = "; ".join(reasons[selected]) if reasons[selected] else "balanced multi-criteria score"
        rationale = (
            f"Selected {selected} (score={scores[selected]:.3f}) based on: {reason_text}."
        )
        return SelectionDecision(
            selected_algorithm=selected,
            suitability_scores=scores,
            context_features=context,
            rationale=rationale,
        )

    def run_adaptive(
        self,
        problem: OptimizationProblem,
        forced_algorithm: Optional[str] = None,
    ) -> Tuple[SelectionDecision, OptimizationResult]:
        base_m = run_network_simulation(problem.spec, discrete_event=False)
        decision = self.select_algorithm(problem, baseline_congestion_severity=base_m.congestion_severity)

        chosen_name = forced_algorithm if forced_algorithm in ALGORITHM_REGISTRY else decision.selected_algorithm
        if forced_algorithm in ALGORITHM_REGISTRY and forced_algorithm != decision.selected_algorithm:
            decision.rationale += f" (User explicitly overrode selection to {forced_algorithm}.)"
            decision.selected_algorithm = chosen_name

        optimizer = ALGORITHM_REGISTRY[chosen_name]
        result = optimizer.optimize(problem)
        self._record_history(problem.spec, result, base_m.congestion_severity)
        return decision, result

    def _record_history(
        self, spec: NetworkTopologySpec, res: OptimizationResult, baseline_cong_sev: float
    ) -> None:
        avg_paths = sum(len(v) for v in spec.candidate_paths.values()) / max(len(spec.candidate_paths), 1)
        get_db().insert_algorithm_performance(
            {
                "algorithm": res.algorithm,
                "network_size": spec.graph.number_of_nodes(),
                "num_paths": int(round(avg_paths)),
                "traffic_intensity": spec.config.traffic_intensity,
                "congestion_severity": baseline_cong_sev,
                "objective_score": res.objective_score,
                "execution_time_ms": res.execution_time_ms,
                "latency_ms": res.metrics.avg_latency_ms,
                "packet_loss_pct": res.metrics.packet_loss_pct,
                "throughput_mbps": res.metrics.throughput_mbps,
                "route_stability": res.metrics.route_stability,
                "cpu_pct": res.cpu_overhead_pct,
                "memory_mb": res.memory_overhead_mb,
            }
        )


_selector_instance: Optional[AdaptiveAlgorithmSelector] = None


def get_adaptive_selector() -> AdaptiveAlgorithmSelector:
    global _selector_instance
    if _selector_instance is None:
        _selector_instance = AdaptiveAlgorithmSelector()
    return _selector_instance
