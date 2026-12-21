"""
Modular integration registry + UDP LAN discovery responder for distributed RECON AI deployment.
Supports Wi-Fi, LAN, and authenticated remote endpoints without tight coupling.
"""

from __future__ import annotations

import json
import socket
import threading
from typing import Any, Dict, List, Optional

from backend.database.db import get_db
from config.settings import load_config


class LANDiscoveryResponder:
    """Lightweight UDP responder allowing monitoring agents on Wi-Fi/LAN to auto-discover AI server."""

    def __init__(self, port: int = 39810, api_port: int = 8000) -> None:
        self.port = port
        self.api_port = api_port
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._serve, daemon=True, name="recon-lan-discovery")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _serve(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("0.0.0.0", self.port))
            sock.settimeout(1.0)
        except OSError:
            sock.close()
            return

        while not self._stop_event.is_set():
            try:
                data, addr = sock.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                break
            if data.strip() == b"RECON_AI_DISCOVER":
                reply = json.dumps(
                    {
                        "service": "RECON_AI",
                        "api_port": self.api_port,
                        "hostname": socket.gethostname(),
                    }
                ).encode("utf-8")
                try:
                    sock.sendto(reply, addr)
                except OSError:
                    pass
        sock.close()


SUPPORTED_INTEGRATION_TEMPLATES: List[Dict[str, str]] = [
    {
        "client_type": "group_chat",
        "title": "NetPulse Group Chat (Experimental Client)",
        "description": "Monitors WebSocket connections, message frequency, sizes, delivery latency, and host CPU/RAM without making chat dependent on AI.",
        "transport": "Wi-Fi / LAN / Remote HTTPS+API-Key",
    },
    {
        "client_type": "ecommerce",
        "title": "E-Commerce Web & API Server",
        "description": "Monitors HTTP RPS, checkout/cart endpoint latency, DB query latency, connection pool usage, and error rates.",
        "transport": "LAN / Remote REST Telemetry",
    },
    {
        "client_type": "linux_windows_agent",
        "title": "Server & Network Monitoring Agent",
        "description": "Lightweight psutil agent for 4 GB+ business servers reporting interface, CPU, RAM, disk, and socket queue stats.",
        "transport": "LAN Discovery / Saved Endpoint",
    },
]


def register_client_integration(
    client_id: str,
    client_type: str,
    display_name: str,
    endpoint: str,
    deployment_mode: str = "read_only",
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    get_db().upsert_integration(
        client_id=client_id,
        client_type=client_type,
        display_name=display_name,
        endpoint=endpoint,
        deployment_mode=deployment_mode,
        status="connected",
        metadata=metadata,
    )
    return {
        "client_id": client_id,
        "client_type": client_type,
        "display_name": display_name,
        "endpoint": endpoint,
        "deployment_mode": deployment_mode,
        "status": "connected",
    }
