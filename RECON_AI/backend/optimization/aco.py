"""Ant Colony Optimization (ACO) for congestion-aware multi-path routing."""

from __future__ import annotations

import os
import random
import time
from typing import Any, Dict, List

import psutil

from backend.optimization.base import BaseOptimizer, OptimizationProblem, OptimizationResult
from backend.optimization.objective import evaluate_candidate, finalize_result, vector_to_routing


class ACOOptimizer(BaseOptimizer):
    name = "ACO"

    def __init__(self, alpha: float = 1.1, beta: float = 1.8, rho: float = 0.25) -> None:
        self.alpha = alpha
        self.beta = beta
        self.rho = rho

    def optimize(self, problem: OptimizationProblem) -> OptimizationResult:
        spec = problem.spec
        rng = random.Random(problem.seed + 11)
        proc = psutil.Process(os.getpid())
        cpu_t = proc.cpu_times()
        start_cpu = cpu_t.user + cpu_t.system
        start_rss = proc.memory_info().rss / (1024 * 1024)
        start_wall = time.perf_counter()

        flows = spec.flows
        # Pheromone & heuristic desirability per (flow_index, path_index)
        pheromones: List[List[float]] = []
        heuristics: List[List[float]] = []
        for f in flows:
            paths = spec.candidate_paths[f.flow_id]
            pheromones.append([1.0 for _ in paths])
            h_vals = []
            for p in paths:
                delay_sum = sum(
                    spec.graph[p[k]][p[k + 1]]["base_delay_ms"] for k in range(len(p) - 1)
                )
                min_cap = min(
                    spec.graph[p[k]][p[k + 1]]["capacity_mbps"] for k in range(len(p) - 1)
                )
                h_vals.append(min_cap / max(delay_sum, 1.0))
            heuristics.append(h_vals)

        best_vec = [0 for _ in flows]
        best_score = float("inf")
        convergence: List[float] = []
        pareto_pool: List[Dict[str, Any]] = []
        iters_done = 0

        for it in range(problem.iterations):
            if (time.perf_counter() - start_wall) > problem.constraints.max_optimization_time_seconds:
                break
            iters_done = it + 1
            ant_solutions = []

            for _ in range(problem.population_size):
                vec: List[int] = []
                for fi in range(len(flows)):
                    weights = [
                        (pheromones[fi][pi] ** self.alpha) * (heuristics[fi][pi] ** self.beta)
                        for pi in range(len(pheromones[fi]))
                    ]
                    total_w = sum(weights)
                    if total_w <= 0:
                        chosen = rng.randrange(len(weights))
                    else:
                        pick = rng.uniform(0.0, total_w)
                        acc = 0.0
                        chosen = len(weights) - 1
                        for pi, w_val in enumerate(weights):
                            acc += w_val
                            if acc >= pick:
                                chosen = pi
                                break
                    vec.append(chosen)

                routing = vector_to_routing(spec, vec)
                score, _, sim_m, _, _ = evaluate_candidate(
                    problem, routing, elapsed_ms=(time.perf_counter() - start_wall) * 1000.0
                )
                ant_solutions.append((score, vec))
                pareto_pool.append(
                    {
                        "algorithm": self.name,
                        "objective_score": round(score, 5),
                        "latency_ms": round(sim_m.avg_latency_ms, 3),
                        "packet_loss_pct": round(sim_m.packet_loss_pct, 3),
                        "route_stability": round(sim_m.route_stability, 4),
                    }
                )
                if score < best_score:
                    best_score = score
                    best_vec = list(vec)

            # Evaporation
            for fi in range(len(flows)):
                for pi in range(len(pheromones[fi])):
                    pheromones[fi][pi] = max(0.05, pheromones[fi][pi] * (1.0 - self.rho))

            # Deposit by top ants + elitist best
            ant_solutions.sort(key=lambda x: x[0])
            for rank_score, vec in ant_solutions[: max(3, problem.population_size // 4)]:
                deposit = 1.0 / max(rank_score, 0.05)
                for fi, pi in enumerate(vec):
                    pheromones[fi][pi] += deposit

            for fi, pi in enumerate(best_vec):
                pheromones[fi][pi] += 1.5 / max(best_score, 0.05)

            convergence.append(best_score)

        best_routing = vector_to_routing(spec, best_vec)
        return finalize_result(
            self.name,
            problem,
            best_routing,
            start_wall,
            start_cpu,
            start_rss,
            iters_done,
            convergence,
            pareto_pool,
        )
