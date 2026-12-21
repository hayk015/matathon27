"""Particle Swarm Optimization (PSO) for multi-objective traffic routing."""

from __future__ import annotations

import os
import random
import time
from typing import Any, Dict, List

import psutil

from backend.optimization.base import BaseOptimizer, OptimizationProblem, OptimizationResult
from backend.optimization.objective import evaluate_candidate, finalize_result, vector_to_routing


class PSOOptimizer(BaseOptimizer):
    name = "PSO"

    def __init__(self, w_inertia: float = 0.65, c1: float = 1.45, c2: float = 1.55) -> None:
        self.w_inertia = w_inertia
        self.c1 = c1
        self.c2 = c2

    def optimize(self, problem: OptimizationProblem) -> OptimizationResult:
        spec = problem.spec
        rng = random.Random(problem.seed + 23)
        proc = psutil.Process(os.getpid())
        cpu_t = proc.cpu_times()
        start_cpu = cpu_t.user + cpu_t.system
        start_rss = proc.memory_info().rss / (1024 * 1024)
        start_wall = time.perf_counter()

        dim = len(spec.flows)
        max_bounds = [max(0, len(spec.candidate_paths[f.flow_id]) - 1) for f in spec.flows]

        positions: List[List[float]] = []
        velocities: List[List[float]] = []
        pbest_pos: List[List[float]] = []
        pbest_score: List[float] = []
        gbest_pos: List[float] = [0.0] * dim
        gbest_score = float("inf")
        pareto_pool: List[Dict[str, Any]] = []

        for p_idx in range(problem.population_size):
            if p_idx == 0:
                pos = [0.0] * dim  # seed baseline
            else:
                pos = [rng.uniform(0.0, float(max_bounds[d])) for d in range(dim)]
            vel = [rng.uniform(-1.0, 1.0) for _ in range(dim)]
            vec = [int(round(pos[d])) for d in range(dim)]
            score, _, sim_m, _, _ = evaluate_candidate(problem, vector_to_routing(spec, vec))
            positions.append(pos)
            velocities.append(vel)
            pbest_pos.append(list(pos))
            pbest_score.append(score)
            pareto_pool.append(
                {
                    "algorithm": self.name,
                    "objective_score": round(score, 5),
                    "latency_ms": round(sim_m.avg_latency_ms, 3),
                    "packet_loss_pct": round(sim_m.packet_loss_pct, 3),
                    "route_stability": round(sim_m.route_stability, 4),
                }
            )
            if score < gbest_score:
                gbest_score = score
                gbest_pos = list(pos)

        convergence: List[float] = []
        iters_done = 0
        for it in range(problem.iterations):
            if (time.perf_counter() - start_wall) > problem.constraints.max_optimization_time_seconds:
                break
            iters_done = it + 1
            for i in range(problem.population_size):
                for d in range(dim):
                    r1, r2 = rng.random(), rng.random()
                    v_new = (
                        self.w_inertia * velocities[i][d]
                        + self.c1 * r1 * (pbest_pos[i][d] - positions[i][d])
                        + self.c2 * r2 * (gbest_pos[d] - positions[i][d])
                    )
                    v_new = max(-2.5, min(2.5, v_new))
                    velocities[i][d] = v_new
                    p_new = max(0.0, min(float(max_bounds[d]), positions[i][d] + v_new))
                    positions[i][d] = p_new

                vec = [int(round(positions[i][d])) for d in range(dim)]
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
                if score < pbest_score[i]:
                    pbest_score[i] = score
                    pbest_pos[i] = list(positions[i])
                if score < gbest_score:
                    gbest_score = score
                    gbest_pos = list(positions[i])
            convergence.append(gbest_score)

        best_vec = [int(round(gbest_pos[d])) for d in range(dim)]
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
