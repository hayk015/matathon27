"""Optional RECON AI telemetry export & control endpoints for NetPulse Group Chat."""

from __future__ import annotations

from typing import Optional
from fastapi import APIRouter
from pydantic import BaseModel

from ..recon_connector import recon_connector

router = APIRouter(prefix="/api/recon", tags=["recon"])


class ReconControlRequest(BaseModel):
    enabled: bool
    ai_server_url: Optional[str] = None
    api_key: Optional[str] = None
    client_id: Optional[str] = None


@router.get("/telemetry")
async def get_recon_telemetry():
    """Return live RECON AI formatted telemetry without requiring AI server connectivity."""
    return recon_connector.build_telemetry_payload()


@router.get("/status")
async def get_recon_status():
    return {
        "enabled": recon_connector.enabled,
        "client_id": recon_connector.client_id,
        "ai_server_url": recon_connector.ai_server_url,
        "last_push_status": recon_connector.last_push_status,
        "last_push_at": recon_connector.last_push_at,
        "chat_status": "healthy_independent",
    }


@router.post("/control")
async def control_recon_monitoring(body: ReconControlRequest):
    """Connect, retarget, or disconnect RECON AI monitoring without stopping the chat room."""
    recon_connector.enabled = body.enabled
    if body.ai_server_url is not None:
        recon_connector.ai_server_url = body.ai_server_url.strip().rstrip("/")
    if body.api_key is not None:
        recon_connector.api_key = body.api_key.strip()
    if body.client_id is not None:
        recon_connector.client_id = body.client_id.strip()
    return {
        "enabled": recon_connector.enabled,
        "ai_server_url": recon_connector.ai_server_url,
        "client_id": recon_connector.client_id,
        "chat_status": "unaffected_running",
    }
