"""Genetic Algorithm (GA) with tournament selection, crossover, and mutation."""

from __future__ import annotations

import os
import random
import time
from typing import Any, Dict, List, Tuple

import psutil

from backend.optimization.base import BaseOptimizer, OptimizationProblem, OptimizationResult
from backend.optimization.objective import evaluate_candidate, finalize_result, vector_to_routing


class GeneticAlgorithmOptimizer(BaseOptimizer):
    name = "GA"

    def __init__(self, crossover_rate: float = 0.8, mutation_rate: float = 0.16) -> None:
        self.crossover_rate = crossover_rate
        self.mutation_rate = mutation_rate

    def optimize(self, problem: OptimizationProblem) -> OptimizationResult:
        spec = problem.spec
        rng = random.Random(problem.seed + 37)
        proc = psutil.Process(os.getpid())
        cpu_t = proc.cpu_times()
        start_cpu = cpu_t.user + cpu_t.system
        start_rss = proc.memory_info().rss / (1024 * 1024)
        start_wall = time.perf_counter()

        dim = len(spec.flows)
        num_paths = [len(spec.candidate_paths[f.flow_id]) for f in spec.flows]

        population: List[List[int]] = [[0] * dim]
        for _ in range(problem.population_size - 1):
            population.append([rng.randrange(num_paths[d]) for d in range(dim)])

        best_vec = list(population[0])
        best_score = float("inf")
        convergence: List[float] = []
        pareto_pool: List[Dict[str, Any]] = []
        iters_done = 0

        def evaluate_pop(pop: List[List[int]]) -> List[Tuple[float, List[int]]]:
            nonlocal best_score, best_vec
            scored: List[Tuple[float, List[int]]] = []
            for chrom in pop:
                score, _, sim_m, _, _ = evaluate_candidate(
                    problem,
                    vector_to_routing(spec, chrom),
                    elapsed_ms=(time.perf_counter() - start_wall) * 1000.0,
                )
                scored.append((score, chrom))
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
                    best_vec = list(chrom)
            scored.sort(key=lambda x: x[0])
            return scored

        def tournament(scored: List[Tuple[float, List[int]]], k: int = 3) -> List[int]:
            picks = rng.sample(scored, min(k, len(scored)))
            picks.sort(key=lambda x: x[0])
            return list(picks[0][1])

        for it in range(problem.iterations):
            if (time.perf_counter() - start_wall) > problem.constraints.max_optimization_time_seconds:
                break
            iters_done = it + 1
            scored = evaluate_pop(population)
            next_pop: List[List[int]] = [list(scored[0][1]), list(scored[min(1, len(scored) - 1)][1])]

            while len(next_pop) < problem.population_size:
                p1 = tournament(scored)
                p2 = tournament(scored)
                if rng.random() < self.crossover_rate and dim >= 2:
                    child = [p1[d] if rng.random() < 0.5 else p2[d] for d in range(dim)]
                else:
                    child = list(p1)
                for d in range(dim):
                    if rng.random() < self.mutation_rate and num_paths[d] > 1:
                        child[d] = rng.randrange(num_paths[d])
                next_pop.append(child)

            population = next_pop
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
