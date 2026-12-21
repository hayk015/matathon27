"""RECON AI FastAPI application entrypoint with background live monitoring & WebSocket stream."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Set

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.anomaly_detection.isolation_forest import get_anomaly_detector
from backend.api.routes import router as api_router
from backend.database.db import get_db
from backend.diagnosis.bottleneck_classifier import get_bottleneck_classifier
from backend.integrations.connectors import LANDiscoveryResponder
from backend.monitoring.system_monitor import get_live_monitor
from backend.prediction.congestion_model import get_congestion_predictor
from config.settings import PROJECT_ROOT, load_config


class LiveSocketManager:
    def __init__(self) -> None:
        self.clients: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, payload: dict) -> None:
        msg = json.dumps(payload)
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


ws_manager = LiveSocketManager()
_discovery: LANDiscoveryResponder | None = None
_bg_task: asyncio.Task | None = None


async def _monitoring_loop() -> None:
    cfg = load_config()
    monitor = get_live_monitor()
    db = get_db()
    while True:
        try:
            snap = monitor.collect_once()
            db.insert_telemetry(
                client_id=snap.client_id,
                client_type=snap.client_type,
                metrics=snap.model_dump(),
                timestamp=snap.timestamp,
                is_synthetic=False,
            )
            await ws_manager.broadcast({"type": "telemetry", "payload": snap.model_dump()})
        except Exception:
            pass
        await asyncio.sleep(cfg.monitoring.interval_seconds)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _discovery, _bg_task
    cfg = load_config()
    get_db()
    # Ensure baseline ML models are ready on CPU without blocking long
    get_congestion_predictor().ensure_models_ready()
    get_anomaly_detector().ensure_ready()
    get_bottleneck_classifier().ensure_ready()

    _discovery = LANDiscoveryResponder(
        port=cfg.monitoring.lan_discovery_port,
        api_port=cfg.server.port,
    )
    _discovery.start()
    _bg_task = asyncio.create_task(_monitoring_loop())
    try:
        yield
    finally:
        if _bg_task:
            _bg_task.cancel()
        if _discovery:
            _discovery.stop()


def create_app() -> FastAPI:
    cfg = load_config()
    app = FastAPI(
        title="RECON AI — Intelligent Network Congestion Prediction & Optimization",
        version=cfg.version,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.server.cors_origins + ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)

    @app.websocket("/ws/live")
    async def ws_live(ws: WebSocket) -> None:
        await ws_manager.connect(ws)
        try:
            last = get_live_monitor().last_snapshot()
            if last:
                await ws.send_text(json.dumps({"type": "telemetry", "payload": last.model_dump()}))
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            ws_manager.disconnect(ws)
        except Exception:
            ws_manager.disconnect(ws)

    # Serve built React dashboard if present
    frontend_dist = PROJECT_ROOT / "frontend" / "dist"
    if frontend_dist.exists():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

    return app


app = create_app()
