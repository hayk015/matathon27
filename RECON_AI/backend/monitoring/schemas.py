"""Unified telemetry schemas for network, server, and modular application layers."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class NetworkMetrics(BaseModel):
    bandwidth_utilization_pct: float = Field(0.0, ge=0.0, le=100.0)
    upload_mbps: float = Field(0.0, ge=0.0)
    download_mbps: float = Field(0.0, ge=0.0)
    available_bandwidth_mbps: float = Field(100.0, ge=0.0)
    link_capacity_mbps: float = Field(100.0, ge=0.1)
    packet_loss_pct: float = Field(0.0, ge=0.0, le=100.0)
    latency_ms: float = Field(0.0, ge=0.0)
    jitter_ms: float = Field(0.0, ge=0.0)
    throughput_mbps: float = Field(0.0, ge=0.0)
    active_connections: int = Field(0, ge=0)
    network_queue_length: int = Field(0, ge=0)
    traffic_burst_ratio: float = Field(1.0, ge=0.0)
    connection_failures: int = Field(0, ge=0)
    interface_utilization_pct: float = Field(0.0, ge=0.0, le=100.0)
    interface_name: str = "default"


class ServerMetrics(BaseModel):
    cpu_utilization_pct: float = Field(0.0, ge=0.0, le=100.0)
    ram_utilization_pct: float = Field(0.0, ge=0.0, le=100.0)
    ram_used_mb: float = Field(0.0, ge=0.0)
    ram_total_mb: float = Field(0.0, ge=0.0)
    disk_utilization_pct: float = Field(0.0, ge=0.0, le=100.0)
    active_processes: int = Field(0, ge=0)
    request_count: int = Field(0, ge=0)
    requests_per_second: float = Field(0.0, ge=0.0)
    server_response_time_ms: float = Field(0.0, ge=0.0)
    request_timeout_rate_pct: float = Field(0.0, ge=0.0, le=100.0)
    db_response_time_ms: float = Field(0.0, ge=0.0)
    db_pool_usage_pct: float = Field(0.0, ge=0.0, le=100.0)
    app_error_rate_pct: float = Field(0.0, ge=0.0, le=100.0)


class ApplicationMetrics(BaseModel):
    app_type: str = "system"  # e.g., "group_chat", "ecommerce", "generic_http"
    incoming_http_requests: int = Field(0, ge=0)
    request_response_time_ms: float = Field(0.0, ge=0.0)
    concurrent_users: int = Field(0, ge=0)
    api_latency_ms: float = Field(0.0, ge=0.0)
    failed_requests: int = Field(0, ge=0)
    db_query_latency_ms: float = Field(0.0, ge=0.0)
    request_queue_length: int = Field(0, ge=0)
    slow_endpoints: List[Dict[str, Any]] = Field(default_factory=list)
    endpoint_distribution: Dict[str, int] = Field(default_factory=dict)
    # Chat-specific optional metrics (modular extra dictionary)
    custom_metrics: Dict[str, Any] = Field(default_factory=dict)


class TelemetryPayload(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=128)
    client_type: str = Field("server", min_length=1, max_length=64)
    timestamp: Optional[str] = None
    is_synthetic: bool = False
    network: NetworkMetrics = Field(default_factory=NetworkMetrics)
    server: ServerMetrics = Field(default_factory=ServerMetrics)
    application: ApplicationMetrics = Field(default_factory=ApplicationMetrics)

    def to_flat_dict(self) -> Dict[str, Any]:
        flat: Dict[str, Any] = {
            "client_id": self.client_id,
            "client_type": self.client_type,
            "timestamp": self.timestamp,
            "is_synthetic": self.is_synthetic,
        }
        flat.update(self.network.model_dump())
        flat.update(self.server.model_dump())
        app_dump = self.application.model_dump()
        flat.update({f"app_{k}": v for k, v in app_dump.items()})
        return flat
