"""UDP LAN discovery helper for RECON AI monitoring agents."""

from __future__ import annotations

import json
import socket
from typing import Optional


def discover_recon_server(port: int = 39810, timeout: float = 1.5) -> Optional[str]:
    """Broadcast a discovery packet over Wi-Fi/LAN and return http://<ip>:<port> if found."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(timeout)
    try:
        sock.sendto(b"RECON_AI_DISCOVER", ("255.255.255.255", port))
        data, addr = sock.recvfrom(1024)
        payload = json.loads(data.decode("utf-8"))
        if payload.get("service") == "RECON_AI":
            api_port = int(payload.get("api_port", 8000))
            return f"http://{addr[0]}:{api_port}"
    except (OSError, ValueError, KeyError):
        return None
    finally:
        sock.close()
    return None
