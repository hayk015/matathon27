"""Simulated Annealing (SA) for fast low-overhead route optimization."""

from __future__ import annotations

import math
import os
import random
import time
from typing import Any, Dict, List

import psutil

from backend.optimization.base import BaseOptimizer, OptimizationProblem, OptimizationResult
from backend.optimization.objective import evaluate_candidate, finalize_result, vector_to_routing


class SimulatedAnnealingOptimizer(BaseOptimizer):
    name = "SA"

    def __init__(self, initial_temp: float = 0.85, cooling_rate: float = 0.93) -> None:
        self.initial_temp = initial_temp
        self.cooling_rate = cooling_rate

    def optimize(self, problem: OptimizationProblem) -> OptimizationResult:
        spec = problem.spec
        rng = random.Random(problem.seed + 71)
        proc = psutil.Process(os.getpid())
        cpu_t = proc.cpu_times()
        start_cpu = cpu_t.user + cpu_t.system
        start_rss = proc.memory_info().rss / (1024 * 1024)
        start_wall = time.perf_counter()

        dim = len(spec.flows)
        num_paths = [len(spec.candidate_paths[f.flow_id]) for f in spec.flows]

        current = [0] * dim
        current_score, _, sim_m, _, _ = evaluate_candidate(problem, vector_to_routing(spec, current))
        best = list(current)
        best_score = current_score
        temp = self.initial_temp

        convergence: List[float] = []
        pareto_pool: List[Dict[str, Any]] = [
            {
                "algorithm": self.name,
                "objective_score": round(current_score, 5),
                "latency_ms": round(sim_m.avg_latency_ms, 3),
                "packet_loss_pct": round(sim_m.packet_loss_pct, 3),
                "route_stability": round(sim_m.route_stability, 4),
            }
        ]
        iters_done = 0
        inner_steps = max(4, problem.population_size // 2)

        for it in range(problem.iterations):
            if (time.perf_counter() - start_wall) > problem.constraints.max_optimization_time_seconds:
                break
            iters_done = it + 1

            for _ in range(inner_steps):
                neighbor = list(current)
                mut_count = 1 if rng.random() < 0.7 else min(2, dim)
                for d in rng.sample(range(dim), mut_count):
                    if num_paths[d] > 1:
                        choices = [idx for idx in range(num_paths[d]) if idx != neighbor[d]]
                        neighbor[d] = rng.choice(choices)

                cand_score, _, cand_m, _, _ = evaluate_candidate(
                    problem,
                    vector_to_routing(spec, neighbor),
                    elapsed_ms=(time.perf_counter() - start_wall) * 1000.0,
                )
                pareto_pool.append(
                    {
                        "algorithm": self.name,
                        "objective_score": round(cand_score, 5),
                        "latency_ms": round(cand_m.avg_latency_ms, 3),
                        "packet_loss_pct": round(cand_m.packet_loss_pct, 3),
                        "route_stability": round(cand_m.route_stability, 4),
                    }
                )
                delta = cand_score - current_score
                if delta < 0 or (temp > 1e-6 and rng.random() < math.exp(-delta / temp)):
                    current = neighbor
                    current_score = cand_score
                    if cand_score < best_score:
                        best_score = cand_score
                        best = list(cand_score and neighbor)
                        best = list(neighbor)

            temp *= self.cooling_rate
            convergence.append(best_score)

        best_routing = vector_to_routing(spec, best)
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
