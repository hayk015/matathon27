# RECON AI — Metaheuristic Algorithm Comparison Report
- **Generated:** 2026-12-19T09:23:50.248153+00:00
- **Evaluated Algorithms:** Original Routing, ACO, PSO, GA, GWO, SA, ABC, and Adaptive RECON AI
- **Verification:** Every final routing table evaluated with SimPy discrete-event simulation under identical topology, flows, weights, and constraints.

## Scenario: Sudden Traffic Spike (8 nodes)
- **Adaptive Selector Choice:** `ABC`
- **Rationale:** Selected ABC (score=1.019) based on: scout bees escape local congestion traps; scout-phase diversification adapts well to uneven/bursty demands; historical avg objective=0.366 across 6 runs.
- **Best Observed Objective:** `ACO`

| Algorithm | Objective J | Exec Time (ms) | Avg Latency (ms) | Packet Loss (%) | Throughput (Mbps) | Congestion Sev | Route Stability | CPU (%) |
|---|---|---|---|---|---|---|---|---|
| Original Routing | 0.9400 | 0.0 | 77.19 | 0.69 | 358.14 | 0.600 | 1.000 | 0.00 |
| ACO | 0.1812 | 54.8 | 19.77 | 0.00 | 360.64 | 0.428 | 0.800 | 5.34 |
| PSO | 0.8784 | 37.4 | 50.88 | 0.66 | 358.27 | 0.570 | 0.900 | 5.23 |
| GA | 0.1838 | 38.4 | 20.79 | 0.00 | 360.64 | 0.429 | 0.800 | 7.64 |
| GWO | 0.2240 | 44.5 | 25.62 | 0.00 | 360.64 | 0.493 | 0.700 | 4.39 |
| SA | 0.2441 | 25.1 | 27.52 | 0.00 | 360.64 | 0.460 | 0.500 | 7.78 |
| ABC | 0.1921 | 51.1 | 23.61 | 0.00 | 360.64 | 0.433 | 0.800 | 5.73 |
| Adaptive (ABC) | 0.1921 | 51.1 | 23.61 | 0.00 | 360.64 | 0.433 | 0.800 | 5.73 |

## Scenario: E-Commerce Heavy Load (12 nodes)
- **Adaptive Selector Choice:** `GA`
- **Rationale:** Selected GA (score=1.057) based on: diverse crossover resolves multi-flow congestion; large topology benefits from crossover recombination; historical avg objective=0.316 across 5 runs.
- **Best Observed Objective:** `ACO`

| Algorithm | Objective J | Exec Time (ms) | Avg Latency (ms) | Packet Loss (%) | Throughput (Mbps) | Congestion Sev | Route Stability | CPU (%) |
|---|---|---|---|---|---|---|---|---|
| Original Routing | 2.8666 | 0.0 | 102.19 | 27.74 | 356.80 | 0.913 | 1.000 | 0.00 |
| ACO | 0.2998 | 63.5 | 45.15 | 0.00 | 493.79 | 0.504 | 0.500 | 6.15 |
| PSO | 0.9619 | 61.8 | 70.77 | 1.80 | 484.92 | 0.615 | 0.500 | 6.32 |
| GA | 0.7103 | 59.1 | 54.20 | 0.00 | 493.79 | 0.546 | 0.643 | 6.61 |
| GWO | 1.4263 | 61.3 | 78.96 | 3.01 | 478.92 | 0.648 | 0.357 | 6.37 |
| SA | 1.2103 | 30.6 | 65.92 | 0.00 | 493.79 | 0.573 | 0.286 | 6.39 |
| ABC | 1.1323 | 61.5 | 92.61 | 3.25 | 477.76 | 0.668 | 0.500 | 6.35 |
| Adaptive (GA) | 0.7103 | 59.1 | 54.20 | 0.00 | 493.79 | 0.546 | 0.643 | 6.61 |
