# RECON AI — Intelligent Network Congestion Prediction, Diagnosis & Optimization

RECON AI is an affordable, CPU-only, modular AI platform that monitors network, server, and application telemetry, predicts congestion across configurable horizons, separates network congestion from server/database bottlenecks, compares six metaheuristic optimizers, and waits for explicit human approval before executing or rolling back corrective actions.

## Quick Start (Windows)
1. Double-click `Start.bat` (works from any folder location; dynamically creates `.venv`, installs dependencies, initializes SQLite + ML models, and starts the backend + dashboard).
2. Open the printed Dashboard URL (`http://localhost:8000` or `http://localhost:5173`).
3. Default dashboard accounts:
   - **Admin:** `admin` / `recon-admin-2026`
   - **Operator:** `operator` / `recon-operator-2026`
   - **Viewer:** `viewer` / `recon-viewer-2026`

## Distributed Deployment (Application Laptop + AI Laptop)
1. **AI Laptop (16 GB RAM):** Run `Start.bat`. Note its Wi-Fi/LAN IP (e.g., `192.168.1.50`).
2. **Application Laptop (4 GB RAM) — NetPulse Group Chat:**
   ```bat
   StartNetPulseChat.bat http://192.168.1.50:8000
   ```
   Test 12 simultaneous participants:
   ```bat
   .venv\Scripts\python.exe monitoring_agent\netpulse_chat\load_tester.py --users 12 --duration 15 --rate 3 --size 1024
   ```
   NetPulse Group Chat continues operating normally even if the AI laptop disconnects or monitoring is disabled via `/monitoring/control`.
3. **Standalone Monitoring Agent (Linux/Windows):**
   ```bat
   StartAgent.bat http://192.168.1.50:8000 ecommerce-node-1
   ```
   Or omit the URL to auto-discover the AI server via UDP LAN broadcast (port `39810`).

## Running Automated Tests & Benchmarks
```bat
.venv\Scripts\python.exe -m pytest tests -v
.venv\Scripts\python.exe scripts\generate_evaluation_reports.py
```

## Safe Routing & Approval Policy
RECON AI **never** automatically modifies production routing tables. Every corrective recommendation requires explicit operator/admin approval (`Approve & Apply`, `Reject`, `Recalculate`, `View Comparison`, `Rollback`) and respects the configured `deployment_mode` (`simulation`, `read_only`, `recommendation`, `approval_execution`).
