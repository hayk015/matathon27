# RECON AI — Technical Architecture

## 1. Distributed Hybrid Architecture
RECON AI separates telemetry collection from AI inference and optimization so resource-constrained application servers (e.g., 4 GB RAM) remain responsive even if the AI server (e.g., 16 GB RAM CPU host) disconnects.

```
+-----------------------------------+        Wi-Fi / LAN / HTTPS + X-API-Key        +-----------------------------------+
| Application Layer (4 GB RAM)      | --------------------------------------------> | AI Layer (16 GB RAM, CPU-only)    |
| - NetPulse Group Chat / E-Com App |   Telemetry Push /metrics + LAN UDP Discovery | - FastAPI + Uvicorn (:8000)       |
| - monitoring_agent/agent.py       | <-------------------------------------------- | - Random Forest / XGBoost / IF    |
| - Independent operation if AI down|   Approval-Gated Policy Recommendations       | - 6 Metaheuristics + Selector     |
+-----------------------------------+                                               | - SimPy + NetworkX Simulator      |
                                                                                    | - SQLite (PostgreSQL-ready)       |
                                                                                    | - React Dashboard                 |
                                                                                    +-----------------------------------+
```

## 2. Module Separation
- `backend/monitoring/`: Real `psutil` OS/NIC/socket telemetry + modular `ApplicationMetrics` schema for group chat, e-commerce, and generic HTTP apps.
- `backend/prediction/`: Chronological time-split ML congestion prediction (`1`, `5`, `10` min horizons) comparing Random Forest & XGBoost/GradientBoosting without data leakage; CSV import & live retraining.
- `backend/anomaly_detection/`: Isolation Forest + z-score attribution identifying sudden spikes, packet loss, latency spikes, connection growth, CPU/RAM stress, and request anomalies.
- `backend/diagnosis/`: Multi-class Bottleneck Classifier (`Network`, `CPU`, `RAM`, `Database`, `Application`, `Queue`, `Unknown/Insufficient Evidence`) + Root-Cause Engine preventing network rerouting for server/DB bottlenecks.
- `backend/optimization/`: Common `BaseOptimizer` interface (`aco.py`, `pso.py`, `genetic_algorithm.py`, `gwo.py`, `simulated_annealing.py`, `abc.py`), normalized multi-objective cost `J = w1(Delay) + w2(PacketLoss) + w3(Congestion) + w4(RouteChangeCost) + w5(OptimizationOverhead)`, hard constraints, Pareto frontier extraction, and `AdaptiveAlgorithmSelector` using topology, traffic, CPU/RAM, stability, and SQLite historical performance.
- `backend/simulation/`: Discrete-event packet queueing simulator (`SimPy`) over multi-path topologies (`NetworkX`).
- `backend/routing/` & `backend/services/`: Safe deployment abstraction (`simulation`, `read_only`, `recommendation`, `approval_execution`), solution selection, and mandatory human approval/rollback workflow.
- `backend/security/`: PBKDF2 password hashing, JWT tokens, API keys for agents, RBAC (`viewer`, `operator`, `admin`), per-IP rate limiting, and SQLite audit logging.
- `monitoring_agent/`: Standalone `agent.py`, UDP LAN discovery (`lan_discovery.py`), and `netpulse_chat/` experimental client + multi-user WebSocket load generator.
