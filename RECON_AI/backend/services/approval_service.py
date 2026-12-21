"""Human-in-the-loop approval, execution, before/after comparison, and rollback workflow."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from backend.database.db import get_db
from backend.monitoring.system_monitor import get_live_monitor
from backend.optimization.adaptive_selector import get_adaptive_selector
from backend.optimization.base import OptimizationProblem
from backend.routing.adapters import DeploymentMode, get_routing_adapter
from backend.security.auth import AuthUser
from backend.simulation.network_sim import (
    SimulationConfig,
    create_topology_spec,
    run_network_simulation,
)
from config.settings import ObjectiveWeights, load_config


def approve_and_apply_recommendation(
    rec_id: str,
    user: AuthUser,
    notes: str = "",
) -> Dict[str, Any]:
    db = get_db()
    rec = db.get_recommendation(rec_id)
    if not rec:
        raise ValueError(f"Recommendation '{rec_id}' not found")
    if rec["status"] not in ("pending", "recalculated"):
        raise ValueError(f"Recommendation '{rec_id}' is in status '{rec['status']}' and cannot be applied")

    cfg = load_config()
    mode = DeploymentMode(cfg.deployment_mode)
    adapter = get_routing_adapter()

    exec_outcome = adapter.apply_action(
        action_category=rec["action_category"],
        recommended_action=rec["recommended_action"],
        action_params=rec.get("action_params", {}),
        mode=mode,
    )

    # Measure after-metrics honestly:
    # - If optimization simulation was part of recommendation, capture real post-optimization sim metrics AND current live host telemetry
    after_metrics: Dict[str, Any] = {}
    opt_data = rec.get("optimization", {})
    if opt_data and "result" in opt_data and "metrics" in opt_data["result"]:
        after_metrics["simulated_post_action"] = opt_data["result"]["metrics"]
    live_snap = get_live_monitor().collect_once()
    after_metrics["live_host_snapshot"] = live_snap.to_flat_dict()
    after_metrics["execution_outcome"] = exec_outcome

    now_iso = datetime.now(timezone.utc).isoformat()
    rec["status"] = "applied" if exec_outcome.get("executed") else "approved_runbook"
    rec["after_metrics"] = after_metrics
    rec["approved_by"] = user.username
    rec["approved_at"] = now_iso
    rec["notes"] = notes
    rec.setdefault("action_params", {})["_rollback_snapshot"] = exec_outcome.get("previous_snapshot", {})
    db.save_recommendation(rec)

    # Record into Experiments & History
    exp_id = f"EXP-{uuid.uuid4().hex[:8].upper()}"
    db.save_experiment(
        {
            "experiment_id": exp_id,
            "created_at": now_iso,
            "name": f"Approved Action: {rec['recommended_action'][:60]}",
            "network_config": {"client_id": rec["client_id"], "deployment_mode": mode.value},
            "traffic_conditions": {"bottleneck": rec["bottleneck"]},
            "selected_algorithm": rec.get("action_params", {}).get("selected_algorithm", "none"),
            "prediction_results": {"confidence": rec["confidence_level"]},
            "optimization_results": opt_data,
            "applied_action": {"id": rec_id, "action": rec["recommended_action"], "category": rec["action_category"]},
            "before_metrics": rec["before_metrics"],
            "after_metrics": after_metrics,
            "user_approval": f"approved by {user.username} ({rec['status']})",
            "rollback_history": [],
        }
    )

    db.log_audit(
        actor=user.username,
        role=user.role,
        action="APPROVE_AND_APPLY",
        target=rec_id,
        status="success" if exec_outcome.get("executed") else "logged_only",
        details={"mode": mode.value, "experiment_id": exp_id, "notes": notes},
    )
    return {"recommendation": rec, "execution": exec_outcome, "experiment_id": exp_id}


def reject_recommendation(rec_id: str, user: AuthUser, reason: str = "") -> Dict[str, Any]:
    db = get_db()
    rec = db.get_recommendation(rec_id)
    if not rec:
        raise ValueError(f"Recommendation '{rec_id}' not found")
    rec["status"] = "rejected"
    rec["approved_by"] = user.username
    rec["approved_at"] = datetime.now(timezone.utc).isoformat()
    rec["notes"] = reason or "Rejected by administrator"
    db.save_recommendation(rec)

    db.log_audit(
        actor=user.username,
        role=user.role,
        action="REJECT_RECOMMENDATION",
        target=rec_id,
        status="success",
        details={"reason": rec["notes"]},
    )
    return rec


def recalculate_recommendation(
    rec_id: str,
    user: AuthUser,
    forced_algorithm: Optional[str] = None,
    weights_override: Optional[ObjectiveWeights] = None,
) -> Dict[str, Any]:
    db = get_db()
    rec = db.get_recommendation(rec_id)
    if not rec:
        raise ValueError(f"Recommendation '{rec_id}' not found")

    cfg = load_config()
    weights = weights_override or cfg.optimization.weights
    sim_cfg = SimulationConfig(
        num_nodes=8,
        num_links=14,
        traffic_intensity=0.85,
        traffic_pattern="sudden_spike",
        seed=42,
    )
    spec = create_topology_spec(sim_cfg)
    base_m = run_network_simulation(spec, discrete_event=True)
    problem = OptimizationProblem(
        spec=spec,
        weights=weights,
        constraints=cfg.optimization.constraints,
        iterations=cfg.optimization.default_iterations,
        population_size=cfg.optimization.default_population,
        seed=42,
    )
    decision, result = get_adaptive_selector().run_adaptive(problem, forced_algorithm=forced_algorithm)

    rec["optimization"] = {
        "selection_decision": decision.to_dict(),
        "result": result.to_summary_dict(),
        "baseline_metrics": base_m.to_dict(),
    }
    if rec["action_category"] == "network":
        rec["recommended_action"] = f"Congestion-aware traffic rerouting & load balancing via {result.algorithm}"
        rec["action_params"]["routes"] = {str(k): v for k, v in result.best_routing.items()}
        rec["action_params"]["selected_algorithm"] = result.algorithm
    rec["status"] = "pending"
    db.save_recommendation(rec)

    db.log_audit(
        actor=user.username,
        role=user.role,
        action="RECALCULATE_RECOMMENDATION",
        target=rec_id,
        status="success",
        details={"algorithm": result.algorithm, "objective_score": result.objective_score},
    )
    return rec


def rollback_recommendation(rec_id: str, user: AuthUser, reason: str = "") -> Dict[str, Any]:
    db = get_db()
    rec = db.get_recommendation(rec_id)
    if not rec:
        raise ValueError(f"Recommendation '{rec_id}' not found")

    cfg = load_config()
    mode = DeploymentMode(cfg.deployment_mode)
    adapter = get_routing_adapter()
    snapshot = rec.get("action_params", {}).get("_rollback_snapshot", {})
    rb_res = adapter.rollback_action(snapshot, mode=mode)

    now_iso = datetime.now(timezone.utc).isoformat()
    rec["status"] = "rolled_back"
    rec["rolled_back_at"] = now_iso
    rec["notes"] = f"{rec.get('notes', '')} | Rollback: {reason or 'User initiated rollback'}".strip(" |")
    db.save_recommendation(rec)

    # Update matching experiment if present
    for exp in db.list_experiments(limit=100):
        if exp.get("applied_action", {}).get("id") == rec_id:
            history = list(exp.get("rollback_history", []))
            history.append({"timestamp": now_iso, "actor": user.username, "reason": reason, "outcome": rb_res})
            exp["rollback_history"] = history
            db.save_experiment(exp)
            break

    db.log_audit(
        actor=user.username,
        role=user.role,
        action="ROLLBACK_ACTION",
        target=rec_id,
        status="success" if rb_res.get("rolled_back") else "warning",
        details={"reason": reason, "outcome": rb_res},
    )
    return {"recommendation": rec, "rollback": rb_res}
