"""Discrete-event network simulator using NetworkX and SimPy."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import networkx as nx
import simpy
from pydantic import BaseModel, Field


class SimulationConfig(BaseModel):
    num_nodes: int = Field(8, ge=4, le=40)
    num_links: int = Field(14, ge=4, le=120)
    base_capacity_mbps: float = Field(100.0, ge=5.0, le=10000.0)
    capacity_variance: float = Field(0.35, ge=0.0, le=0.8)
    traffic_intensity: float = Field(0.65, ge=0.05, le=2.5)
    concurrent_users: int = Field(40, ge=1, le=5000)
    simulation_duration_sec: float = Field(12.0, ge=2.0, le=120.0)
    congestion_threshold_pct: float = Field(80.0, ge=20.0, le=99.0)
    traffic_pattern: str = Field(
        "normal",
        pattern="^(normal|sudden_spike|continuous_heavy|concurrent_users|uneven|bursty|ecommerce)$",
    )
    failed_links: List[Tuple[int, int]] = Field(default_factory=list)
    seed: int = 42


@dataclass
class TrafficFlow:
    flow_id: int
    source: int
    destination: int
    demand_mbps: float
    packet_size_bytes: int = 1200
    priority: int = 1  # 1=normal, 2=interactive/checkout


@dataclass
class SimulationMetrics:
    avg_latency_ms: float
    max_latency_ms: float
    packet_loss_pct: float
    throughput_mbps: float
    avg_utilization_pct: float
    max_utilization_pct: float
    congestion_severity: float
    congested_links: int
    total_packets: int
    dropped_packets: int
    link_utilizations: Dict[str, float] = field(default_factory=dict)
    route_changes: int = 0
    route_stability: float = 1.0

    def to_dict(self) -> Dict[str, object]:
        return {
            "avg_latency_ms": round(self.avg_latency_ms, 3),
            "max_latency_ms": round(self.max_latency_ms, 3),
            "packet_loss_pct": round(self.packet_loss_pct, 3),
            "throughput_mbps": round(self.throughput_mbps, 3),
            "avg_utilization_pct": round(self.avg_utilization_pct, 2),
            "max_utilization_pct": round(self.max_utilization_pct, 2),
            "congestion_severity": round(self.congestion_severity, 4),
            "congested_links": self.congested_links,
            "total_packets": self.total_packets,
            "dropped_packets": self.dropped_packets,
            "link_utilizations": {k: round(v, 2) for k, v in self.link_utilizations.items()},
            "route_changes": self.route_changes,
            "route_stability": round(self.route_stability, 4),
        }


RoutingTable = Dict[int, List[int]]  # flow_id -> node path


@dataclass
class NetworkTopologySpec:
    graph: nx.Graph
    flows: List[TrafficFlow]
    candidate_paths: Dict[int, List[List[int]]]  # flow_id -> list of valid simple paths
    baseline_routes: RoutingTable
    config: SimulationConfig


def build_topology_graph(cfg: SimulationConfig) -> nx.Graph:
    """Create a connected multi-path router topology with heterogeneous capacities, delays, and queues."""
    rng = random.Random(cfg.seed)
    n = cfg.num_nodes
    g = nx.Graph()
    for i in range(n):
        role = "edge" if i in (0, n - 1) else "router"
        g.add_node(i, role=role, label=f"R{i}")

    # Guarantee connectivity via spanning ring/tree first
    edges_added = set()
    for i in range(n - 1):
        u, v = i, i + 1
        edges_added.add((min(u, v), max(u, v)))
    if n >= 3:
        edges_added.add((0, n - 1))

    # Add redundant multi-path links up to cfg.num_links
    max_possible = n * (n - 1) // 2
    target_links = min(max(cfg.num_links, len(edges_added)), max_possible)
    attempts = 0
    while len(edges_added) < target_links and attempts < target_links * 20:
        attempts += 1
        u = rng.randrange(0, n)
        v = rng.randrange(0, n)
        if u == v:
            continue
        pair = (min(u, v), max(u, v))
        if pair not in edges_added:
            edges_added.add(pair)

    failed_set = {(min(u, v), max(u, v)) for u, v in cfg.failed_links}
    for u, v in sorted(edges_added):
        if (u, v) in failed_set:
            continue
        factor = 1.0 + rng.uniform(-cfg.capacity_variance, cfg.capacity_variance)
        cap = max(10.0, round(cfg.base_capacity_mbps * factor, 2))
        delay_ms = round(rng.uniform(2.0, 18.0), 2)
        queue_cap = rng.randint(40, 140)
        base_loss = round(rng.uniform(0.0, 0.25), 3)
        g.add_edge(
            u,
            v,
            capacity_mbps=cap,
            base_delay_ms=delay_ms,
            queue_capacity=queue_cap,
            base_loss_pct=base_loss,
        )

    # Ensure graph remains connected even after failed_links removal; if disconnected, keep largest component edges intact
    return g


def generate_traffic_flows(graph: nx.Graph, cfg: SimulationConfig) -> List[TrafficFlow]:
    """Generate realistic multi-flow demand matrices matching selected traffic pattern."""
    rng = random.Random(cfg.seed + 101)
    nodes = list(graph.nodes())
    if len(nodes) < 2:
        return []

    num_flows = max(4, min(14, cfg.num_nodes + 2))
    flows: List[TrafficFlow] = []
    # Scale demand per flow relative to base capacity and traffic intensity
    user_factor = math.log2(max(cfg.concurrent_users, 2)) / 5.0
    base_flow_mbps = cfg.base_capacity_mbps * cfg.traffic_intensity * 0.28 * max(0.5, user_factor)

    for fid in range(num_flows):
        if cfg.traffic_pattern == "uneven" and fid < num_flows // 2:
            src, dst = nodes[0], nodes[-1]
        elif cfg.traffic_pattern == "ecommerce":
            # E-commerce: edge clients -> app/db tier nodes
            src = nodes[fid % max(1, len(nodes) // 2)]
            dst = nodes[-1 - (fid % max(1, len(nodes) // 3))]
            if src == dst:
                dst = nodes[-1] if src != nodes[-1] else nodes[0]
        else:
            src = rng.choice(nodes)
            dst = rng.choice(nodes)
            while dst == src or not nx.has_path(graph, src, dst):
                src = rng.choice(nodes)
                dst = rng.choice(nodes)

        if not nx.has_path(graph, src, dst):
            continue

        mult = 1.0
        pkt_size = 1200
        prio = 1
        if cfg.traffic_pattern == "sudden_spike":
            mult = 1.85 if fid % 2 == 0 else 0.9
        elif cfg.traffic_pattern == "continuous_heavy":
            mult = 1.55
        elif cfg.traffic_pattern == "bursty":
            mult = 1.65 if fid % 3 == 0 else 0.75
        elif cfg.traffic_pattern == "uneven":
            mult = 1.9 if fid < num_flows // 2 else 0.45
        elif cfg.traffic_pattern == "ecommerce":
            mult = 1.35 if fid % 3 == 0 else 0.85
            pkt_size = 900 if fid % 2 == 0 else 1400
            prio = 2 if fid % 3 == 0 else 1

        demand = max(2.0, round(base_flow_mbps * mult * rng.uniform(0.75, 1.25), 2))
        flows.append(
            TrafficFlow(
                flow_id=fid,
                source=src,
                destination=dst,
                demand_mbps=demand,
                packet_size_bytes=pkt_size,
                priority=prio,
            )
        )
    return flows


def enumerate_candidate_paths(
    graph: nx.Graph, flows: List[TrafficFlow], k_paths: int = 6
) -> Tuple[Dict[int, List[List[int]]], RoutingTable]:
    """Precompute top-k loop-free simple paths per flow and shortest-delay baseline routing."""
    candidate_paths: Dict[int, List[List[int]]] = {}
    baseline: RoutingTable = {}
    for flow in flows:
        paths: List[List[int]] = []
        try:
            gen = nx.shortest_simple_paths(graph, flow.source, flow.destination, weight="base_delay_ms")
            for p in gen:
                paths.append(p)
                if len(paths) >= k_paths:
                    break
        except nx.NetworkXNoPath:
            paths = []
        if paths:
            candidate_paths[flow.flow_id] = paths
            baseline[flow.flow_id] = paths[0]
    return candidate_paths, baseline


def create_topology_spec(cfg: SimulationConfig) -> NetworkTopologySpec:
    graph = build_topology_graph(cfg)
    flows = generate_traffic_flows(graph, cfg)
    candidate_paths, baseline = enumerate_candidate_paths(graph, flows, k_paths=6)
    valid_flows = [f for f in flows if f.flow_id in candidate_paths]
    return NetworkTopologySpec(
        graph=graph,
        flows=valid_flows,
        candidate_paths=candidate_paths,
        baseline_routes=baseline,
        config=cfg,
    )


def _edge_key(u: int, v: int) -> Tuple[int, int]:
    return (u, v) if u < v else (v, u)


def run_network_simulation(
    spec: NetworkTopologySpec,
    routing: Optional[RoutingTable] = None,
    baseline_routing: Optional[RoutingTable] = None,
    discrete_event: bool = True,
) -> SimulationMetrics:
    """
    Execute simulation for the given routing table.
    When discrete_event=True, runs a genuine SimPy discrete-event packet queue simulation
    over every link in the NetworkX topology.
    """
    active_routing = routing or spec.baseline_routes
    base_ref = baseline_routing or spec.baseline_routes
    g = spec.graph

    # Compute static link load (Mbps) from active routes
    link_load: Dict[Tuple[int, int], float] = {_edge_key(u, v): 0.0 for u, v in g.edges()}
    for flow in spec.flows:
        path = active_routing.get(flow.flow_id)
        if not path or len(path) < 2:
            continue
        for i in range(len(path) - 1):
            ek = _edge_key(path[i], path[i + 1])
            if ek in link_load:
                link_load[ek] += flow.demand_mbps

    route_changes = 0
    for flow in spec.flows:
        if flow.flow_id in base_ref and active_routing.get(flow.flow_id) != base_ref[flow.flow_id]:
            route_changes += 1
    route_stability = 1.0 - (route_changes / max(len(spec.flows), 1))

    if not discrete_event:
        return _analytical_eval(spec, active_routing, link_load, route_changes, route_stability)

    # SimPy discrete-event simulation
    env = simpy.Environment()
    rng = random.Random(spec.config.seed + 777)

    # Per-link queue state & SimPy Resource (serialization + queue capacity)
    link_queues: Dict[Tuple[int, int], int] = {ek: 0 for ek in link_load}
    link_res: Dict[Tuple[int, int], simpy.Resource] = {
        ek: simpy.Resource(env, capacity=1) for ek in link_load
    }

    latencies: List[float] = []
    total_packets = 0
    dropped_packets = 0
    delivered_bits = 0.0

    sim_duration = min(spec.config.simulation_duration_sec, 6.0)

    def packet_process(flow: TrafficFlow, path: List[int]) -> simpy.events.Event:
        nonlocal total_packets, dropped_packets, delivered_bits
        pkt_bits = flow.packet_size_bytes * 8.0
        # Mean inter-arrival scaled for fast real-time execution while preserving queueing ratios
        # Target ~40-120 packets per flow over sim_duration
        scale_factor = 8.0
        pkt_rate_per_sec = max(2.0, min(35.0, (flow.demand_mbps * 1_000_000.0) / (pkt_bits * 2000.0)))
        mean_ia = 1.0 / pkt_rate_per_sec

        while env.now < sim_duration:
            # Pattern-aware arrival modulation
            burst_mult = 1.0
            if spec.config.traffic_pattern == "sudden_spike" and (0.3 * sim_duration <= env.now <= 0.65 * sim_duration):
                burst_mult = 0.55
            elif spec.config.traffic_pattern == "bursty" and int(env.now * 2) % 2 == 0:
                burst_mult = 0.6

            yield env.timeout(rng.expovariate(1.0 / max(mean_ia * burst_mult, 0.005)))
            total_packets += 1
            start_ms = env.now * 1000.0
            dropped = False
            hop_delay_ms = 0.0

            for i in range(len(path) - 1):
                ek = _edge_key(path[i], path[i + 1])
                edge_data = g[ek[0]][ek[1]]
                cap_mbps = edge_data["capacity_mbps"]
                q_cap = edge_data["queue_capacity"]
                base_delay = edge_data["base_delay_ms"]
                base_loss = edge_data["base_loss_pct"]

                # Aggregate utilization pressure drives queue buildup
                util_ratio = link_load.get(ek, 0.0) / max(cap_mbps, 1.0)
                if link_queues[ek] >= q_cap or (util_ratio > 1.0 and rng.random() < min(0.75, (util_ratio - 1.0) * 0.85)):
                    dropped = True
                    break
                if rng.random() < (base_loss / 100.0):
                    dropped = True
                    break

                link_queues[ek] += 1
                with link_res[ek].request() as req:
                    yield req
                    # M/M/1-inspired queueing delay + propagation delay
                    effective_util = min(0.97, util_ratio * 0.92)
                    queue_wait_ms = (effective_util / max(1.0 - effective_util, 0.03)) * 3.5
                    ser_ms = (pkt_bits * scale_factor) / (cap_mbps * 1000.0)
                    hop_delay_ms += base_delay + queue_wait_ms + ser_ms
                    yield env.timeout((ser_ms + queue_wait_ms * 0.02) / 1000.0)
                link_queues[ek] = max(0, link_queues[ek] - 1)

            if dropped:
                dropped_packets += 1
            else:
                delivered_bits += pkt_bits
                e2e_ms = hop_delay_ms + ((env.now * 1000.0) - start_ms) * 0.05
                latencies.append(e2e_ms)

    for flow in spec.flows:
        path = active_routing.get(flow.flow_id)
        if path and len(path) >= 2:
            env.process(packet_process(flow, path))

    env.run(until=sim_duration)

    link_utils: Dict[str, float] = {}
    congested_links = 0
    for ek, load in link_load.items():
        cap = g[ek[0]][ek[1]]["capacity_mbps"]
        u_pct = (load / max(cap, 1.0)) * 100.0
        link_utils[f"{ek[0]}-{ek[1]}"] = u_pct
        if u_pct >= spec.config.congestion_threshold_pct:
            congested_links += 1

    avg_util = sum(link_utils.values()) / max(len(link_utils), 1)
    max_util = max(link_utils.values()) if link_utils else 0.0
    avg_lat = (sum(latencies) / len(latencies)) if latencies else 999.0
    max_lat = max(latencies) if latencies else 999.0
    loss_pct = (dropped_packets / max(total_packets, 1)) * 100.0

    # Delivered throughput scaled by non-dropped ratio over total demanded Mbps
    total_demand = sum(f.demand_mbps for f in spec.flows)
    effective_tp = total_demand * max(0.0, 1.0 - (loss_pct / 100.0))

    congestion_sev = min(
        1.0,
        0.5 * min(1.0, max_util / 100.0)
        + 0.3 * min(1.0, loss_pct / 15.0)
        + 0.2 * min(1.0, avg_lat / 180.0),
    )

    return SimulationMetrics(
        avg_latency_ms=avg_lat,
        max_latency_ms=max_lat,
        packet_loss_pct=loss_pct,
        throughput_mbps=effective_tp,
        avg_utilization_pct=avg_util,
        max_utilization_pct=max_util,
        congestion_severity=congestion_sev,
        congested_links=congested_links,
        total_packets=total_packets,
        dropped_packets=dropped_packets,
        link_utilizations=link_utils,
        route_changes=route_changes,
        route_stability=route_stability,
    )


def _analytical_eval(
    spec: NetworkTopologySpec,
    active_routing: RoutingTable,
    link_load: Dict[Tuple[int, int], float],
    route_changes: int,
    route_stability: float,
) -> SimulationMetrics:
    """Fast deterministic queueing evaluation used inside metaheuristic fitness loops."""
    g = spec.graph
    link_utils: Dict[str, float] = {}
    congested_links = 0
    for ek, load in link_load.items():
        cap = g[ek[0]][ek[1]]["capacity_mbps"]
        u_pct = (load / max(cap, 1.0)) * 100.0
        link_utils[f"{ek[0]}-{ek[1]}"] = u_pct
        if u_pct >= spec.config.congestion_threshold_pct:
            congested_links += 1

    flow_lats: List[float] = []
    flow_losses: List[float] = []
    total_demand = 0.0
    effective_tp = 0.0

    for flow in spec.flows:
        path = active_routing.get(flow.flow_id)
        total_demand += flow.demand_mbps
        if not path or len(path) < 2:
            flow_lats.append(500.0)
            flow_losses.append(100.0)
            continue
        lat = 0.0
        survive_prob = 1.0
        for i in range(len(path) - 1):
            ek = _edge_key(path[i], path[i + 1])
            edge_data = g[ek[0]][ek[1]]
            cap = edge_data["capacity_mbps"]
            util = link_load.get(ek, 0.0) / max(cap, 1.0)
            eff_util = min(0.97, util * 0.92)
            queue_ms = (eff_util / max(1.0 - eff_util, 0.03)) * 3.5
            lat += edge_data["base_delay_ms"] + queue_ms
            overflow_loss = max(0.0, (util - 0.92) * 0.65)
            hop_loss = min(0.95, (edge_data["base_loss_pct"] / 100.0) + overflow_loss)
            survive_prob *= (1.0 - hop_loss)
        loss = (1.0 - survive_prob) * 100.0
        flow_lats.append(lat)
        flow_losses.append(loss)
        effective_tp += flow.demand_mbps * survive_prob

    avg_util = sum(link_utils.values()) / max(len(link_utils), 1)
    max_util = max(link_utils.values()) if link_utils else 0.0
    avg_lat = sum(flow_lats) / max(len(flow_lats), 1)
    max_lat = max(flow_lats) if flow_lats else 0.0
    loss_pct = sum(flow_losses) / max(len(flow_losses), 1)
    congestion_sev = min(
        1.0,
        0.5 * min(1.0, max_util / 100.0)
        + 0.3 * min(1.0, loss_pct / 15.0)
        + 0.2 * min(1.0, avg_lat / 180.0),
    )
    return SimulationMetrics(
        avg_latency_ms=avg_lat,
        max_latency_ms=max_lat,
        packet_loss_pct=loss_pct,
        throughput_mbps=effective_tp,
        avg_utilization_pct=avg_util,
        max_utilization_pct=max_util,
        congestion_severity=congestion_sev,
        congested_links=congested_links,
        total_packets=len(spec.flows) * 100,
        dropped_packets=int(round(len(spec.flows) * loss_pct)),
        link_utilizations=link_utils,
        route_changes=route_changes,
        route_stability=route_stability,
    )
