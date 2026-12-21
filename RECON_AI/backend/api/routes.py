"""REST & WebSocket API router for RECON AI."""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from backend.anomaly_detection.isolation_forest import get_anomaly_detector
from backend.database.db import get_db
from backend.diagnosis.root_cause import diagnose_root_cause
from backend.experiments.exporter import format_experiment_markdown
from backend.integrations.connectors import (
    SUPPORTED_INTEGRATION_TEMPLATES,
    register_client_integration,
)
from backend.monitoring.schemas import TelemetryPayload
from backend.monitoring.system_monitor import get_live_monitor
from backend.optimization.adaptive_selector import get_adaptive_selector
from backend.optimization.base import OptimizationProblem
from backend.optimization.benchmark import run_algorithm_comparison
from backend.prediction.congestion_model import get_congestion_predictor
from backend.prediction.dataset import (
    FEATURE_COLUMNS,
    generate_reproducible_dataset,
    telemetry_dict_to_features,
    telemetry_rows_to_dataframe,
)
from backend.routing.adapters import ADAPTER_CAPABILITIES, get_routing_adapter
from backend.security.auth import (
    AuthUser,
    authenticate_user,
    create_access_token,
    enforce_rate_limit,
    get_current_user,
    require_role,
)
from backend.services.approval_service import (
    approve_and_apply_recommendation,
    recalculate_recommendation,
    reject_recommendation,
    rollback_recommendation,
)
from backend.services.solution_engine import build_recommendation
from backend.simulation.network_sim import (
    SimulationConfig,
    create_topology_spec,
    run_network_simulation,
)
from config.settings import (
    ObjectiveWeights,
    OptimizationConstraints,
    ReconConfig,
    load_config,
    save_runtime_config,
)

router = APIRouter(prefix="/api", dependencies=[Depends(enforce_rate_limit)])


class LoginRequest(BaseModel):
    username: str
    password: str


class AnalyzeRequest(BaseModel):
    client_id: Optional[str] = None
    horizon_minutes: int = Field(5, ge=1, le=60)
    has_alternative_paths: bool = True
    features_override: Optional[Dict[str, float]] = None
    sim_config: Optional[SimulationConfig] = None


class OptimizationRunRequest(BaseModel):
    sim_config: SimulationConfig = Field(default_factory=SimulationConfig)
    algorithm: Optional[str] = None  # None -> adaptive selection
    iterations: int = Field(35, ge=5, le=200)
    population_size: int = Field(18, ge=6, le=80)
    weights: Optional[ObjectiveWeights] = None
    constraints: Optional[OptimizationConstraints] = None


class DecisionActionRequest(BaseModel):
    notes: str = ""
    forced_algorithm: Optional[str] = None
    weights_override: Optional[ObjectiveWeights] = None


class TrainRequest(BaseModel):
    source: str = Field("csv_reproducible", pattern="^(csv_reproducible|live_db)$")
    horizon_minutes: int = Field(5, ge=1, le=60)


class IntegrationRegisterRequest(BaseModel):
    client_id: str
    client_type: str
    display_name: str
    endpoint: str
    deployment_mode: str = "read_only"
    metadata: Dict[str, Any] = Field(default_factory=dict)


# --- Health & Auth ---
@router.get("/health")
async def health() -> Dict[str, Any]:
    cfg = load_config()
    return {
        "status": "healthy",
        "app": cfg.app_name,
        "version": cfg.version,
        "deployment_mode": cfg.deployment_mode,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/auth/login")
async def login(req: LoginRequest) -> Dict[str, Any]:
    user = authenticate_user(req.username, req.password)
    if not user:
        get_db().log_audit(req.username, "anonymous", "LOGIN_FAILED", "auth", "failed", {})
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    token = create_access_token(user.username, user.role)
    get_db().log_audit(user.username, user.role, "LOGIN_SUCCESS", "auth", "success", {})
    return {"access_token": token, "token_type": "bearer", "username": user.username, "role": user.role}


@router.get("/auth/me")
async def auth_me(user: AuthUser = Depends(get_current_user)) -> Dict[str, Any]:
    return user.model_dump()


# --- Live Monitoring & Telemetry ---
@router.post("/telemetry/ingest")
async def ingest_telemetry(
    payload: TelemetryPayload,
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    db = get_db()
    ts = payload.timestamp or datetime.now(timezone.utc).isoformat()
    row_id = db.insert_telemetry(
        client_id=payload.client_id,
        client_type=payload.client_type,
        metrics=payload.model_dump(),
        timestamp=ts,
        is_synthetic=payload.is_synthetic,
    )
    db.upsert_integration(
        client_id=payload.client_id,
        client_type=payload.client_type,
        display_name=payload.client_id,
        endpoint="telemetry-push",
        status="connected",
        metadata={"last_app_type": payload.application.app_type},
    )

    feats = telemetry_dict_to_features(payload.model_dump())
    cfg = load_config()
    pred = get_congestion_predictor().predict(feats, horizon_minutes=cfg.ml.default_horizon_minutes)
    anom = get_anomaly_detector().detect(feats)
    diag = diagnose_root_cause(feats, has_alternative_paths=True)

    db.insert_prediction(
        {
            "timestamp": ts,
            "client_id": payload.client_id,
            "horizon_minutes": cfg.ml.default_horizon_minutes,
            "congestion_probability": pred["congestion_probability"],
            "expected": pred["expected_metrics"],
            "bottleneck": diag.primary_bottleneck,
            "confidence": pred["confidence"],
            "anomaly_detected": anom["anomaly_detected"],
            "anomaly_score": anom["anomaly_score"],
            "model_version": pred["model_version"],
        }
    )

    return {
        "ingested_id": row_id,
        "client_id": payload.client_id,
        "prediction": pred,
        "anomaly": anom,
        "diagnosis": diag.to_dict(),
    }


@router.get("/telemetry/clients")
async def list_clients() -> Dict[str, Any]:
    clients = get_db().list_monitored_clients()
    return {"clients": clients}


@router.get("/telemetry/history")
async def telemetry_history(
    client_id: Optional[str] = Query(default=None),
    limit: int = Query(default=60, ge=1, le=500),
) -> Dict[str, Any]:
    rows = get_db().get_recent_telemetry(client_id=client_id, limit=limit)
    return {"samples": rows}


@router.get("/overview")
async def get_overview(client_id: Optional[str] = Query(default=None)) -> Dict[str, Any]:
    db = get_db()
    cfg = load_config()
    recent = db.get_recent_telemetry(client_id=client_id, limit=1)
    if recent:
        sample = recent[-1]
        metrics_data = sample["metrics"]
        active_client = sample["client_id"]
    else:
        snap = get_live_monitor().collect_once()
        metrics_data = snap.model_dump()
        active_client = snap.client_id

    feats = telemetry_dict_to_features(metrics_data)
    pred = get_congestion_predictor().predict(feats, horizon_minutes=cfg.ml.default_horizon_minutes)
    anom = get_anomaly_detector().detect(feats)
    diag = diagnose_root_cause(feats, has_alternative_paths=True)
    recs = db.list_recommendations(limit=5)
    latest_rec = recs[0] if recs else None

    net = metrics_data.get("network", {})
    srv = metrics_data.get("server", {})
    bw = float(net.get("bandwidth_utilization_pct", 0.0))
    lat = float(net.get("latency_ms", 0.0))
    loss = float(net.get("packet_loss_pct", 0.0))

    if diag.severity == "critical" or pred["congestion_probability"] >= 0.75:
        status_label = "Critical"
    elif diag.severity == "moderate" or pred["congestion_probability"] >= 0.45 or anom["anomaly_detected"]:
        status_label = "Warning"
    else:
        status_label = "Healthy"

    return {
        "client_id": active_client,
        "deployment_mode": cfg.deployment_mode,
        "network_status": status_label,
        "congestion_severity": diag.severity,
        "predicted_congestion_risk": pred["congestion_probability"],
        "bandwidth_utilization_pct": bw,
        "latency_ms": lat,
        "packet_loss_pct": loss,
        "cpu_utilization_pct": float(srv.get("cpu_utilization_pct", 0.0)),
        "ram_utilization_pct": float(srv.get("ram_utilization_pct", 0.0)),
        "active_connections": int(net.get("active_connections", 0)),
        "current_bottleneck": diag.primary_bottleneck,
        "bottleneck_confidence": diag.confidence,
        "anomaly": anom,
        "prediction": pred,
        "diagnosis": diag.to_dict(),
        "latest_recommendation": latest_rec,
        "monitored_clients_count": len(db.list_monitored_clients()),
    }


# --- Diagnosis & Full Pipeline Analysis ---
@router.post("/diagnosis/analyze")
async def analyze_and_recommend(
    req: AnalyzeRequest,
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    db = get_db()
    cfg = load_config()
    if req.features_override:
        feats = {col: float(req.features_override.get(col, 0.0)) for col in FEATURE_COLUMNS}
        client_id = req.client_id or "custom-diagnostic"
    else:
        recent = db.get_recent_telemetry(client_id=req.client_id, limit=1)
        if recent:
            feats = telemetry_dict_to_features(recent[-1]["metrics"])
            client_id = recent[-1]["client_id"]
        else:
            snap = get_live_monitor().collect_once()
            feats = telemetry_dict_to_features(snap.model_dump())
            client_id = snap.client_id

    pred = get_congestion_predictor().predict(feats, horizon_minutes=req.horizon_minutes)
    anom = get_anomaly_detector().detect(feats)
    diag = diagnose_root_cause(feats, has_alternative_paths=req.has_alternative_paths)

    baseline_m = None
    opt_decision = None
    opt_res = None
    if diag.is_network_solvable and req.has_alternative_paths:
        sim_cfg = req.sim_config or SimulationConfig(
            num_nodes=8,
            num_links=14,
            traffic_intensity=max(0.7, min(1.5, feats.get("bandwidth_utilization_pct", 75.0) / 85.0)),
            traffic_pattern="sudden_spike" if anom["anomaly_detected"] else "normal",
            seed=42,
        )
        spec = create_topology_spec(sim_cfg)
        baseline_m = run_network_simulation(spec, discrete_event=True)
        problem = OptimizationProblem(
            spec=spec,
            weights=cfg.optimization.weights,
            constraints=cfg.optimization.constraints,
            iterations=cfg.optimization.default_iterations,
            population_size=cfg.optimization.default_population,
            seed=sim_cfg.seed,
        )
        opt_decision, opt_res = get_adaptive_selector().run_adaptive(problem)

    rec = build_recommendation(
        client_id=client_id,
        features=feats,
        diagnosis=diag,
        baseline_metrics=baseline_m,
        opt_decision=opt_decision,
        opt_result=opt_res,
        has_alternative_paths=req.has_alternative_paths,
    )
    db.save_recommendation(rec)
    db.log_audit(
        actor=user.username,
        role=user.role,
        action="DIAGNOSE_AND_RECOMMEND",
        target=rec["id"],
        status="success",
        details={"bottleneck": diag.primary_bottleneck, "client_id": client_id},
    )
    return {
        "prediction": pred,
        "anomaly": anom,
        "diagnosis": diag.to_dict(),
        "recommendation": rec,
    }


# --- Machine Learning Endpoints ---
@router.get("/predictions/models")
async def get_model_metrics() -> Dict[str, Any]:
    predictor = get_congestion_predictor()
    summaries = predictor.get_evaluation_summary()
    versions = get_db().list_model_versions()
    return {"evaluations": summaries, "model_versions": versions[:30]}


@router.get("/predictions/latest")
async def get_latest_predictions(
    client_id: Optional[str] = Query(default=None),
    horizon_minutes: int = Query(default=5, ge=1, le=60),
) -> Dict[str, Any]:
    db = get_db()
    recent = db.get_recent_telemetry(client_id=client_id, limit=1)
    if recent:
        feats = telemetry_dict_to_features(recent[-1]["metrics"])
        cid = recent[-1]["client_id"]
    else:
        snap = get_live_monitor().collect_once()
        feats = telemetry_dict_to_features(snap.model_dump())
        cid = snap.client_id

    pred = get_congestion_predictor().predict(feats, horizon_minutes=horizon_minutes)
    anom = get_anomaly_detector().detect(feats)
    diag = diagnose_root_cause(feats)
    history = db.list_predictions(client_id=client_id, limit=30)
    return {
        "client_id": cid,
        "current_prediction": pred,
        "anomaly": anom,
        "diagnosis": diag.to_dict(),
        "history": history,
    }


@router.post("/predictions/train")
async def train_ml_models(
    req: TrainRequest,
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    db = get_db()
    if req.source == "live_db":
        rows = db.get_recent_telemetry(limit=2000)
        real_rows = [r for r in rows if not r.get("is_synthetic", False)]
        if len(real_rows) < 60:
            raise HTTPException(
                status_code=400,
                detail=f"Need at least 60 non-synthetic live telemetry samples to train on live data (currently have {len(real_rows)}).",
            )
        df = telemetry_rows_to_dataframe(real_rows)
        data_source = "live_monitoring"
    else:
        df = generate_reproducible_dataset(num_samples=1800, seed=42)
        data_source = "simulation_synthetic"

    res_cong = get_congestion_predictor().train(df, horizon_minutes=req.horizon_minutes, data_source=data_source)
    res_anom = get_anomaly_detector().train(df, data_source=data_source)
    from backend.diagnosis.bottleneck_classifier import get_bottleneck_classifier
    if "bottleneck_label" not in df.columns:
        from backend.prediction.dataset import _infer_bottleneck_row
        df["bottleneck_label"] = df.apply(_infer_bottleneck_row, axis=1)
    res_bn = get_bottleneck_classifier().train(df, data_source=data_source)

    db.log_audit(user.username, user.role, "TRAIN_MODELS", data_source, "success", {"horizon": req.horizon_minutes})
    return {
        "congestion_model": res_cong,
        "anomaly_model": res_anom,
        "bottleneck_model": res_bn,
    }


@router.post("/predictions/upload-csv")
async def upload_csv_training(
    file: UploadFile = File(...),
    horizon_minutes: int = Query(default=5, ge=1, le=60),
    is_synthetic: bool = Query(default=False),
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    raw = await file.read()
    df = pd.read_csv(io.BytesIO(raw))
    for col in FEATURE_COLUMNS:
        if col not in df.columns:
            df[col] = 0.0
    if "congestion_label" not in df.columns:
        df["congestion_label"] = (
            (df["bandwidth_utilization_pct"] >= 80.0)
            | (df["packet_loss_pct"] >= 2.0)
            | (df["latency_ms"] >= 120.0)
        ).astype(int)
    df["is_synthetic"] = is_synthetic
    data_source = "csv_synthetic" if is_synthetic else "csv_imported"
    res = get_congestion_predictor().train(df, horizon_minutes=horizon_minutes, data_source=data_source)
    get_db().log_audit(user.username, user.role, "UPLOAD_CSV_TRAIN", file.filename or "csv", "success", {"rows": len(df)})
    return res


# --- Simulation & Metaheuristic Optimization ---
@router.post("/simulation/run")
async def run_simulation_endpoint(sim_cfg: SimulationConfig) -> Dict[str, Any]:
    spec = create_topology_spec(sim_cfg)
    metrics = run_network_simulation(spec, discrete_event=True)
    nodes = [{"id": n, "label": spec.graph.nodes[n].get("label", f"R{n}")} for n in spec.graph.nodes()]
    links = [
        {
            "source": u,
            "target": v,
            "capacity_mbps": d["capacity_mbps"],
            "base_delay_ms": d["base_delay_ms"],
            "utilization_pct": round(metrics.link_utilizations.get(f"{min(u,v)}-{max(u,v)}", 0.0), 2),
        }
        for u, v, d in spec.graph.edges(data=True)
    ]
    return {
        "config": sim_cfg.model_dump(),
        "metrics": metrics.to_dict(),
        "topology": {"nodes": nodes, "links": links, "flow_count": len(spec.flows)},
    }


@router.post("/optimization/run")
async def run_optimization(
    req: OptimizationRunRequest,
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    cfg = load_config()
    weights = req.weights or cfg.optimization.weights
    constraints = req.constraints or cfg.optimization.constraints

    spec = create_topology_spec(req.sim_config)
    baseline = run_network_simulation(spec, discrete_event=True)
    problem = OptimizationProblem(
        spec=spec,
        weights=weights,
        constraints=constraints,
        iterations=req.iterations,
        population_size=req.population_size,
        seed=req.sim_config.seed,
    )
    decision, result = get_adaptive_selector().run_adaptive(problem, forced_algorithm=req.algorithm)

    exp_id = f"EXP-{uuid.uuid4().hex[:8].upper()}"
    get_db().save_experiment(
        {
            "experiment_id": exp_id,
            "name": f"Optimization Run ({result.algorithm})",
            "network_config": req.sim_config.model_dump(),
            "traffic_conditions": {"pattern": req.sim_config.traffic_pattern, "intensity": req.sim_config.traffic_intensity},
            "selected_algorithm": result.algorithm,
            "prediction_results": {},
            "optimization_results": {"decision": decision.to_dict(), "summary": result.to_summary_dict()},
            "applied_action": {"status": "simulated_only_awaiting_approval"},
            "before_metrics": baseline.to_dict(),
            "after_metrics": result.metrics.to_dict(),
            "user_approval": "simulation_only",
            "rollback_history": [],
        }
    )

    get_db().log_audit(
        user.username,
        user.role,
        "RUN_OPTIMIZATION",
        result.algorithm,
        "success",
        {"objective_score": result.objective_score, "experiment_id": exp_id},
    )
    return {
        "experiment_id": exp_id,
        "baseline": baseline.to_dict(),
        "selection_decision": decision.to_dict(),
        "result": result.to_summary_dict(),
        "pareto_candidates": result.pareto_candidates,
    }


@router.post("/optimization/compare")
async def compare_algorithms(
    req: OptimizationRunRequest,
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    cfg = load_config()
    comparison = run_algorithm_comparison(
        sim_cfg=req.sim_config,
        weights=req.weights or cfg.optimization.weights,
        constraints=req.constraints or cfg.optimization.constraints,
        iterations=req.iterations,
        population_size=req.population_size,
    )
    exp_id = f"EXP-CMP-{uuid.uuid4().hex[:6].upper()}"
    get_db().save_experiment(
        {
            "experiment_id": exp_id,
            "name": f"Algorithm Benchmark ({req.sim_config.traffic_pattern})",
            "network_config": req.sim_config.model_dump(),
            "traffic_conditions": {"pattern": req.sim_config.traffic_pattern, "intensity": req.sim_config.traffic_intensity},
            "selected_algorithm": comparison["adaptive_selection"]["selected_algorithm"],
            "prediction_results": {},
            "optimization_results": comparison,
            "applied_action": {"status": "benchmark_comparison"},
            "before_metrics": comparison["comparisons"][0]["metrics"],
            "after_metrics": comparison["comparisons"][-1]["metrics"],
            "user_approval": "benchmark_only",
            "rollback_history": [],
        }
    )
    get_db().log_audit(user.username, user.role, "COMPARE_ALGORITHMS", exp_id, "success", {})
    comparison["experiment_id"] = exp_id
    return comparison


@router.get("/optimization/history")
async def optimization_history(limit: int = Query(default=100, ge=1, le=500)) -> Dict[str, Any]:
    return {"history": get_db().get_algorithm_history(limit=limit)}


# --- Recommendations & Human Approval Workflow ---
@router.get("/recommendations")
async def list_recommendations(limit: int = Query(default=40, ge=1, le=200)) -> Dict[str, Any]:
    return {"recommendations": get_db().list_recommendations(limit=limit)}


@router.post("/recommendations/{rec_id}/approve")
async def approve_recommendation(
    rec_id: str,
    body: DecisionActionRequest,
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    try:
        return approve_and_apply_recommendation(rec_id, user, notes=body.notes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/recommendations/{rec_id}/reject")
async def reject_rec(
    rec_id: str,
    body: DecisionActionRequest,
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    try:
        return {"recommendation": reject_recommendation(rec_id, user, reason=body.notes)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/recommendations/{rec_id}/recalculate")
async def recalculate_rec(
    rec_id: str,
    body: DecisionActionRequest,
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    try:
        return {
            "recommendation": recalculate_recommendation(
                rec_id,
                user,
                forced_algorithm=body.forced_algorithm,
                weights_override=body.weights_override,
            )
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/recommendations/{rec_id}/rollback")
async def rollback_rec(
    rec_id: str,
    body: DecisionActionRequest,
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    try:
        return rollback_recommendation(rec_id, user, reason=body.notes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- Experiments & Export ---
@router.get("/experiments")
async def list_experiments(limit: int = Query(default=100, ge=1, le=500)) -> Dict[str, Any]:
    return {"experiments": get_db().list_experiments(limit=limit)}


@router.get("/experiments/{experiment_id}/export")
async def export_experiment(experiment_id: str, fmt: str = Query(default="markdown", pattern="^(markdown|json)$")):
    exp = get_db().get_experiment(experiment_id)
    if not exp:
        raise HTTPException(status_code=404, detail="Experiment not found")
    if fmt == "json":
        return exp
    return PlainTextResponse(format_experiment_markdown(exp), media_type="text/markdown")


# --- Integrations & Routing Adapters ---
@router.get("/integrations")
async def list_integrations() -> Dict[str, Any]:
    return {
        "connected": get_db().list_integrations(),
        "templates": SUPPORTED_INTEGRATION_TEMPLATES,
        "routing_adapters": ADAPTER_CAPABILITIES,
        "active_policy_state": get_routing_adapter().get_current_state(),
    }


@router.post("/integrations/register")
async def register_integration(
    req: IntegrationRegisterRequest,
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    res = register_client_integration(
        client_id=req.client_id,
        client_type=req.client_type,
        display_name=req.display_name,
        endpoint=req.endpoint,
        deployment_mode=req.deployment_mode,
        metadata=req.metadata,
    )
    get_db().log_audit(user.username, user.role, "REGISTER_INTEGRATION", req.client_id, "success", res)
    return res


@router.delete("/integrations/{client_id}")
async def disconnect_integration(
    client_id: str,
    user: AuthUser = Depends(require_role(["operator", "admin"])),
) -> Dict[str, Any]:
    get_db().remove_integration(client_id)
    get_db().log_audit(user.username, user.role, "DISCONNECT_INTEGRATION", client_id, "success", {})
    return {"disconnected": client_id}


# --- Settings & Audit ---
@router.get("/settings")
async def get_settings() -> Dict[str, Any]:
    return load_config().model_dump()


@router.put("/settings")
async def update_settings(
    new_cfg: ReconConfig,
    user: AuthUser = Depends(require_role(["admin"])),
) -> Dict[str, Any]:
    save_runtime_config(new_cfg)
    get_db().log_audit(user.username, user.role, "UPDATE_SETTINGS", "runtime_config", "success", {"mode": new_cfg.deployment_mode})
    return new_cfg.model_dump()


@router.get("/audit-logs")
async def get_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    user: AuthUser = Depends(get_current_user),
) -> Dict[str, Any]:
    return {"logs": get_db().list_audit_logs(limit=limit)}
