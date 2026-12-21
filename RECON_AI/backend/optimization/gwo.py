"""Grey Wolf Optimization (GWO) for multi-path congestion-aware routing."""

from __future__ import annotations

import os
import random
import time
from typing import Any, Dict, List

import psutil

from backend.optimization.base import BaseOptimizer, OptimizationProblem, OptimizationResult
from backend.optimization.objective import evaluate_candidate, finalize_result, vector_to_routing


class GWOOptimizer(BaseOptimizer):
    name = "GWO"

    def optimize(self, problem: OptimizationProblem) -> OptimizationResult:
        spec = problem.spec
        rng = random.Random(problem.seed + 53)
        proc = psutil.Process(os.getpid())
        cpu_t = proc.cpu_times()
        start_cpu = cpu_t.user + cpu_t.system
        start_rss = proc.memory_info().rss / (1024 * 1024)
        start_wall = time.perf_counter()

        dim = len(spec.flows)
        max_bounds = [max(0, len(spec.candidate_paths[f.flow_id]) - 1) for f in spec.flows]

        wolves: List[List[float]] = [[0.0] * dim]
        for _ in range(problem.population_size - 1):
            wolves.append([rng.uniform(0.0, float(max_bounds[d])) for d in range(dim)])

        alpha_pos = list(wolves[0])
        beta_pos = list(wolves[0])
        delta_pos = list(wolves[0])
        alpha_score = float("inf")
        beta_score = float("inf")
        delta_score = float("inf")

        convergence: List[float] = []
        pareto_pool: List[Dict[str, Any]] = []
        iters_done = 0

        for it in range(problem.iterations):
            if (time.perf_counter() - start_wall) > problem.constraints.max_optimization_time_seconds:
                break
            iters_done = it + 1

            for wolf in wolves:
                vec = [int(round(wolf[d])) for d in range(dim)]
                score, _, sim_m, _, _ = evaluate_candidate(
                    problem,
                    vector_to_routing(spec, vec),
                    elapsed_ms=(time.perf_counter() - start_wall) * 1000.0,
                )
                pareto_pool.append(
                    {
                        "algorithm": self.name,
                        "objective_score": round(score, 5),
                        "latency_ms": round(sim_m.avg_latency_ms, 3),
                        "packet_loss_pct": round(sim_m.packet_loss_pct, 3),
                        "route_stability": round(sim_m.route_stability, 4),
                    }
                )
                if score < alpha_score:
                    delta_score, delta_pos = beta_score, list(beta_pos)
                    beta_score, beta_pos = alpha_score, list(alpha_pos)
                    alpha_score, alpha_pos = score, list(wolf)
                elif score < beta_score:
                    delta_score, delta_pos = beta_score, list(beta_pos)
                    beta_score, beta_pos = score, list(wolf)
                elif score < delta_score:
                    delta_score, delta_pos = score, list(wolf)

            a = 2.0 - (2.0 * (it / max(problem.iterations - 1, 1)))
            for i in range(len(wolves)):
                for d in range(dim):
                    r1, r2 = rng.random(), rng.random()
                    A1 = 2.0 * a * r1 - a
                    C1 = 2.0 * r2
                    X1 = alpha_pos[d] - A1 * abs(C1 * alpha_pos[d] - wolves[i][d])

                    r1, r2 = rng.random(), rng.random()
                    A2 = 2.0 * a * r1 - a
                    C2 = 2.0 * r2
                    X2 = beta_pos[d] - A2 * abs(C2 * beta_pos[d] - wolves[i][d])

                    r1, r2 = rng.random(), rng.random()
                    A3 = 2.0 * a * r1 - a
                    C3 = 2.0 * r2
                    X3 = delta_pos[d] - A3 * abs(C3 * delta_pos[d] - wolves[i][d])

                    new_pos = (X1 + X2 + X3) / 3.0
                    wolves[i][d] = max(0.0, min(float(max_bounds[d]), new_pos))

            convergence.append(alpha_score)

        best_vec = [int(round(alpha_pos[d])) for d in range(dim)]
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
