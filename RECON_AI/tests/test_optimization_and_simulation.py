"""Automated tests for SimPy+NetworkX simulator, all 6 metaheuristics, and Adaptive Selector."""

from backend.optimization.adaptive_selector import ALGORITHM_REGISTRY, AdaptiveAlgorithmSelector
from backend.optimization.base import OptimizationProblem
from backend.optimization.benchmark import run_algorithm_comparison
from backend.simulation.network_sim import (
    SimulationConfig,
    create_topology_spec,
    run_network_simulation,
)
from config.settings import ObjectiveWeights, OptimizationConstraints


def test_simulation_patterns_and_link_failure():
    for pattern in ("normal", "sudden_spike", "continuous_heavy", "ecommerce", "bursty"):
        cfg = SimulationConfig(
            num_nodes=8,
            num_links=14,
            traffic_intensity=0.85,
            traffic_pattern=pattern,
            simulation_duration_sec=4.0,
            seed=42,
        )
        spec = create_topology_spec(cfg)
        metrics = run_network_simulation(spec, discrete_event=True)
        assert metrics.total_packets > 0
        assert metrics.avg_latency_ms > 0.0
        assert 0.0 <= metrics.packet_loss_pct <= 100.0

    # Link failure tolerance check
    fail_cfg = SimulationConfig(
        num_nodes=8,
        num_links=14,
        failed_links=[(1, 2)],
        simulation_duration_sec=3.0,
        seed=42,
    )
    fail_spec = create_topology_spec(fail_cfg)
    assert not fail_spec.graph.has_edge(1, 2)
    fail_m = run_network_simulation(fail_spec, discrete_event=True)
    assert fail_m.total_packets > 0


def test_all_six_optimizers_and_identical_comparison():
    sim_cfg = SimulationConfig(
        num_nodes=8,
        num_links=15,
        traffic_intensity=0.95,
        traffic_pattern="sudden_spike",
        simulation_duration_sec=4.0,
        seed=42,
    )
    comp = run_algorithm_comparison(
        sim_cfg=sim_cfg,
        weights=ObjectiveWeights(),
        constraints=OptimizationConstraints(),
        iterations=12,
        population_size=10,
    )
    names = {c["algorithm"] for c in comp["comparisons"]}
    assert "Original Routing" in names
    for alg in ALGORITHM_REGISTRY:
        assert alg in names
    assert any(n.startswith("Adaptive (") for n in names)
    assert len(comp["pareto_frontier"]) >= 1


def test_adaptive_selector_varies_with_context():
    selector = AdaptiveAlgorithmSelector()
    # Context A: Tight time budget -> favors SA
    spec_a = create_topology_spec(SimulationConfig(num_nodes=7, num_links=11, traffic_intensity=0.7, seed=42))
    prob_a = OptimizationProblem(
        spec=spec_a,
        weights=ObjectiveWeights(route_change_cost=0.30),
        constraints=OptimizationConstraints(max_optimization_time_seconds=1.0),
        iterations=10,
        population_size=8,
    )
    dec_a = selector.select_algorithm(prob_a, baseline_congestion_severity=0.55)

    # Context B: Larger topology + bursty/spike + generous time budget -> should NOT blindly pick SA or always ACO
    spec_b = create_topology_spec(
        SimulationConfig(num_nodes=14, num_links=32, traffic_intensity=1.2, traffic_pattern="sudden_spike", seed=42)
    )
    prob_b = OptimizationProblem(
        spec=spec_b,
        weights=ObjectiveWeights(delay=0.4, congestion=0.4, packet_loss=0.2, route_change_cost=0.0, optimization_overhead=0.0),
        constraints=OptimizationConstraints(max_optimization_time_seconds=10.0),
        iterations=15,
        population_size=12,
    )
    dec_b = selector.select_algorithm(prob_b, baseline_congestion_severity=0.82)

    assert dec_a.selected_algorithm in ALGORITHM_REGISTRY
    assert dec_b.selected_algorithm in ALGORITHM_REGISTRY
    assert dec_a.selected_algorithm != dec_b.selected_algorithm
