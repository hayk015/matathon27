"""Common optimization interface, problem definition, and result structures."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List

from backend.simulation.network_sim import (
    NetworkTopologySpec,
    RoutingTable,
    SimulationMetrics,
)
from config.settings import ObjectiveWeights, OptimizationConstraints


@dataclass
class OptimizationProblem:
    spec: NetworkTopologySpec
    weights: ObjectiveWeights
    constraints: OptimizationConstraints
    iterations: int = 35
    population_size: int = 18
    seed: int = 42


@dataclass
class OptimizationResult:
    algorithm: str
    best_routing: RoutingTable
    objective_score: float
    objective_breakdown: Dict[str, float]
    metrics: SimulationMetrics
    execution_time_ms: float
    iterations_completed: int
    cpu_overhead_pct: float
    memory_overhead_mb: float
    constraints_satisfied: bool
    constraint_violations: List[str] = field(default_factory=list)
    convergence_history: List[float] = field(default_factory=list)
    pareto_candidates: List[Dict[str, Any]] = field(default_factory=list)

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "objective_score": round(self.objective_score, 5),
            "objective_breakdown": {k: round(v, 5) for k, v in self.objective_breakdown.items()},
            "execution_time_ms": round(self.execution_time_ms, 2),
            "iterations_completed": self.iterations_completed,
            "cpu_overhead_pct": round(self.cpu_overhead_pct, 2),
            "memory_overhead_mb": round(self.memory_overhead_mb, 3),
            "constraints_satisfied": self.constraints_satisfied,
            "constraint_violations": self.constraint_violations,
            "metrics": self.metrics.to_dict(),
            "convergence_history": [round(x, 5) for x in self.convergence_history],
            "routes": {str(fid): path for fid, path in self.best_routing.items()},
        }


class BaseOptimizer(ABC):
    """Unified interface implemented by ACO, PSO, GA, GWO, SA, and ABC."""

    name: str = "Base"

    @abstractmethod
    def optimize(self, problem: OptimizationProblem) -> OptimizationResult:
        """Run optimization and return an OptimizationResult verified by simulation."""
