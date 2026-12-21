"""Configuration loader and validator for RECON AI."""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Any, Dict, List

from pydantic import BaseModel, Field, field_validator


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "default_config.json"
RUNTIME_CONFIG_PATH = PROJECT_ROOT / "config" / "runtime_config.json"
SECRET_KEY_PATH = PROJECT_ROOT / "config" / ".secret_key"


class ObjectiveWeights(BaseModel):
    delay: float = Field(0.30, ge=0.0, le=1.0)
    packet_loss: float = Field(0.25, ge=0.0, le=1.0)
    congestion: float = Field(0.25, ge=0.0, le=1.0)
    route_change_cost: float = Field(0.12, ge=0.0, le=1.0)
    optimization_overhead: float = Field(0.08, ge=0.0, le=1.0)

    def normalized(self) -> "ObjectiveWeights":
        total = (
            self.delay
            + self.packet_loss
            + self.congestion
            + self.route_change_cost
            + self.optimization_overhead
        )
        if total <= 0:
            return ObjectiveWeights()
        return ObjectiveWeights(
            delay=self.delay / total,
            packet_loss=self.packet_loss / total,
            congestion=self.congestion / total,
            route_change_cost=self.route_change_cost / total,
            optimization_overhead=self.optimization_overhead / total,
        )


class OptimizationConstraints(BaseModel):
    max_link_utilization_pct: float = Field(95.0, ge=50.0, le=100.0)
    max_optimization_time_seconds: float = Field(5.0, ge=0.2, le=60.0)
    max_route_changes_ratio: float = Field(0.6, ge=0.0, le=1.0)
    preserve_existing_connections: bool = True
    disallow_loops: bool = True


class ServerConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = Field(8000, ge=1024, le=65535)
    cors_origins: List[str] = Field(default_factory=lambda: ["http://localhost:5173", "http://localhost:8000"])
    rate_limit_per_minute: int = Field(240, ge=10, le=10000)
    request_timeout_seconds: int = Field(30, ge=2, le=300)


class MonitoringConfig(BaseModel):
    interval_seconds: float = Field(2.0, ge=0.5, le=60.0)
    history_window_size: int = Field(1000, ge=50, le=50000)
    batch_size: int = Field(25, ge=1, le=500)
    max_workers: int = Field(4, ge=1, le=16)
    lan_discovery_port: int = Field(39810, ge=1024, le=65535)
    congestion_bandwidth_threshold_pct: float = Field(80.0, ge=10.0, le=100.0)
    congestion_latency_threshold_ms: float = Field(120.0, ge=5.0, le=5000.0)
    congestion_packet_loss_threshold_pct: float = Field(2.0, ge=0.01, le=100.0)


class MLConfig(BaseModel):
    prediction_horizons_minutes: List[int] = Field(default_factory=lambda: [1, 5, 10])
    default_horizon_minutes: int = 5
    test_fraction: float = Field(0.2, ge=0.1, le=0.4)
    random_state: int = 42
    isolation_forest_contamination: float = Field(0.06, ge=0.01, le=0.3)
    bottleneck_min_confidence: float = Field(0.52, ge=0.2, le=0.95)
    models_dir: str = "ml_models"
    datasets_dir: str = "datasets"


class OptimizationConfig(BaseModel):
    weights: ObjectiveWeights = Field(default_factory=ObjectiveWeights)
    constraints: OptimizationConstraints = Field(default_factory=OptimizationConstraints)
    default_iterations: int = Field(40, ge=5, le=500)
    default_population: int = Field(20, ge=6, le=200)


class DatabaseConfig(BaseModel):
    backend: str = "sqlite"
    sqlite_path: str = "recon_ai.db"
    postgres_dsn: str = ""

    @field_validator("backend")
    @classmethod
    def check_backend(cls, v: str) -> str:
        if v not in ("sqlite", "postgresql"):
            raise ValueError("Database backend must be 'sqlite' or 'postgresql'")
        return v


class SecurityConfig(BaseModel):
    jwt_algorithm: str = "HS256"
    token_expiry_minutes: int = Field(720, ge=15, le=10080)
    require_auth_for_write: bool = True
    require_auth_for_telemetry: bool = True


class ReconConfig(BaseModel):
    app_name: str = "RECON AI"
    version: str = "1.0.0"
    deployment_mode: str = "recommendation"
    server: ServerConfig = Field(default_factory=ServerConfig)
    monitoring: MonitoringConfig = Field(default_factory=MonitoringConfig)
    ml: MLConfig = Field(default_factory=MLConfig)
    optimization: OptimizationConfig = Field(default_factory=OptimizationConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)

    @field_validator("deployment_mode")
    @classmethod
    def validate_mode(cls, v: str) -> str:
        allowed = {"simulation", "read_only", "recommendation", "approval_execution"}
        if v not in allowed:
            raise ValueError(f"deployment_mode must be one of {sorted(allowed)}")
        return v


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = v
    return merged


def get_or_create_secret_key() -> str:
    env_key = os.environ.get("RECON_SECRET_KEY")
    if env_key:
        return env_key
    if SECRET_KEY_PATH.exists():
        return SECRET_KEY_PATH.read_text(encoding="utf-8").strip()
    SECRET_KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    generated = secrets.token_urlsafe(48)
    SECRET_KEY_PATH.write_text(generated, encoding="utf-8")
    return generated


def load_config() -> ReconConfig:
    data: Dict[str, Any] = {}
    if DEFAULT_CONFIG_PATH.exists():
        data = json.loads(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
    if RUNTIME_CONFIG_PATH.exists():
        runtime_data = json.loads(RUNTIME_CONFIG_PATH.read_text(encoding="utf-8"))
        data = _deep_merge(data, runtime_data)
    return ReconConfig(**data)


def save_runtime_config(config: ReconConfig) -> None:
    RUNTIME_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    RUNTIME_CONFIG_PATH.write_text(config.model_dump_json(indent=2), encoding="utf-8")
