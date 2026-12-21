"""Artificial Bee Colony (ABC) optimizer using employed, onlooker, and scout bees."""

from __future__ import annotations

import os
import random
import time
from typing import Any, Dict, List

import psutil

from backend.optimization.base import BaseOptimizer, OptimizationProblem, OptimizationResult
from backend.optimization.objective import evaluate_candidate, finalize_result, vector_to_routing


class ABCOptimizer(BaseOptimizer):
    name = "ABC"

    def __init__(self, abandonment_limit: int = 8) -> None:
        self.abandonment_limit = abandonment_limit

    def optimize(self, problem: OptimizationProblem) -> OptimizationResult:
        spec = problem.spec
        rng = random.Random(problem.seed + 89)
        proc = psutil.Process(os.getpid())
        cpu_t = proc.cpu_times()
        start_cpu = cpu_t.user + cpu_t.system
        start_rss = proc.memory_info().rss / (1024 * 1024)
        start_wall = time.perf_counter()

        dim = len(spec.flows)
        num_paths = [len(spec.candidate_paths[f.flow_id]) for f in spec.flows]
        n_sources = max(4, problem.population_size // 2)

        foods: List[List[int]] = [[0] * dim]
        for _ in range(n_sources - 1):
            foods.append([rng.randrange(num_paths[d]) for d in range(dim)])

        scores: List[float] = []
        trials: List[int] = [0] * n_sources
        best_vec = list(foods[0])
        best_score = float("inf")
        pareto_pool: List[Dict[str, Any]] = []

        for idx, food in enumerate(foods):
            sc, _, sim_m, _, _ = evaluate_candidate(problem, vector_to_routing(spec, food))
            scores.append(sc)
            pareto_pool.append(
                {
                    "algorithm": self.name,
                    "objective_score": round(sc, 5),
                    "latency_ms": round(sim_m.avg_latency_ms, 3),
                    "packet_loss_pct": round(sim_m.packet_loss_pct, 3),
                    "route_stability": round(sim_m.route_stability, 4),
                }
            )
            if sc < best_score:
                best_score = sc
                best_vec = list(food)

        def mutate_neighbor(base: List[int], partner: List[int]) -> List[int]:
            cand = list(base)
            d = rng.randrange(dim)
            if num_paths[d] > 1:
                step = round((base[d] - partner[d]) * rng.uniform(-1.0, 1.0))
                if step == 0:
                    cand[d] = rng.randrange(num_paths[d])
                else:
                    cand[d] = (base[d] + int(step)) % num_paths[d]
            return cand

        convergence: List[float] = []
        iters_done = 0

        for it in range(problem.iterations):
            if (time.perf_counter() - start_wall) > problem.constraints.max_optimization_time_seconds:
                break
            iters_done = it + 1

            # 1. Employed bees phase
            for i in range(n_sources):
                k = rng.choice([j for j in range(n_sources) if j != i])
                cand = mutate_neighbor(foods[i], foods[k])
                sc, _, sim_m, _, _ = evaluate_candidate(
                    problem,
                    vector_to_routing(spec, cand),
                    elapsed_ms=(time.perf_counter() - start_wall) * 1000.0,
                )
                pareto_pool.append(
                    {
                        "algorithm": self.name,
                        "objective_score": round(sc, 5),
                        "latency_ms": round(sim_m.avg_latency_ms, 3),
                        "packet_loss_pct": round(sim_m.packet_loss_pct, 3),
                        "route_stability": round(sim_m.route_stability, 4),
                    }
                )
                if sc < scores[i]:
                    foods[i] = cand
                    scores[i] = sc
                    trials[i] = 0
                    if sc < best_score:
                        best_score = sc
                        best_vec = list(cand)
                else:
                    trials[i] += 1

            # 2. Onlooker bees phase (fitness-proportionate selection)
            fitness = [1.0 / (1.0 + max(0.0, s)) for s in scores]
            total_fit = sum(fitness)
            for _ in range(n_sources):
                pick = rng.uniform(0.0, total_fit)
                acc = 0.0
                sel = 0
                for idx, fit in enumerate(fitness):
                    acc += fit
                    if acc >= pick:
                        sel = idx
                        break
                k = rng.choice([j for j in range(n_sources) if j != sel])
                cand = mutate_neighbor(foods[sel], foods[k])
                sc, _, sim_m, _, _ = evaluate_candidate(
                    problem,
                    vector_to_routing(spec, cand),
                    elapsed_ms=(time.perf_counter() - start_wall) * 1000.0,
                )
                pareto_pool.append(
                    {
                        "algorithm": self.name,
                        "objective_score": round(sc, 5),
                        "latency_ms": round(sim_m.avg_latency_ms, 3),
                        "packet_loss_pct": round(sim_m.packet_loss_pct, 3),
                        "route_stability": round(sim_m.route_stability, 4),
                    }
                )
                if sc < scores[sel]:
                    foods[sel] = cand
                    scores[sel] = sc
                    trials[sel] = 0
                    if sc < best_score:
                        best_score = sc
                        best_vec = list(cand)
                else:
                    trials[sel] += 1

            # 3. Scout bees phase
            for i in range(n_sources):
                if trials[i] >= self.abandonment_limit:
                    foods[i] = [rng.randrange(num_paths[d]) for d in range(dim)]
                    scores[i], _, _, _, _ = evaluate_candidate(problem, vector_to_routing(spec, foods[i]))
                    trials[i] = 0
                    if scores[i] < best_score:
                        best_score = scores[i]
                        best_vec = list(foods[i])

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
