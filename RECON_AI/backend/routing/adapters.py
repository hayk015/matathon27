"""
Safe routing and infrastructure control adapters.

IMPORTANT ARCHITECTURAL NOTE:
A Python service cannot directly reroute arbitrary public internet traffic.
Actual rerouting requires administrative control over routers, OS routing tables,
SDN controllers, cloud VPC route tables, or L4/L7 reverse proxies.
RECON AI enforces explicit human approval before any adapter applies changes
and preserves pre-action state snapshots for deterministic rollback.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.settings import PROJECT_ROOT, load_config


class DeploymentMode(str, Enum):
    SIMULATION = "simulation"
    READ_ONLY = "read_only"
    RECOMMENDATION = "recommendation"
    APPROVAL_EXECUTION = "approval_execution"


ADAPTER_CAPABILITIES: List[Dict[str, str]] = [
    {
        "adapter_id": "simulation_routing",
        "name": "SimPy + NetworkX Simulation Adapter",
        "scope": "Virtual topology & traffic experiments",
        "requirements": "None (always available locally)",
        "supports_rollback": "Yes (instant routing table revert)",
    },
    {
        "adapter_id": "local_policy_state",
        "name": "Local Traffic Policy & Application Config Adapter",
        "scope": "Local test environment (upstream weights, rate-limit/pool config JSON)",
        "requirements": "Write permission to local policy state file & operator/admin role",
        "supports_rollback": "Yes (restores previous policy JSON snapshot)",
    },
    {
        "adapter_id": "linux_iproute2_tc",
        "name": "Linux iproute2 / tc QoS Adapter (Documented)",
        "scope": "Linux gateway / router interfaces",
        "requirements": "CAP_NET_ADMIN or root + Linux ip/tc binaries on target host",
        "supports_rollback": "Yes (deletes added qdisc / restores previous route)",
    },
    {
        "adapter_id": "windows_netsh_route",
        "name": "Windows NetRoute / QoS Policy Adapter (Documented)",
        "scope": "Windows Server local routing & QoS",
        "requirements": "Elevated Administrator privileges on Windows host",
        "supports_rollback": "Yes (removes added metric route)",
    },
    {
        "adapter_id": "reverse_proxy_upstream",
        "name": "L7 Reverse Proxy Upstream Weighting (Nginx/HAProxy)",
        "scope": "Web & e-commerce backend load distribution",
        "requirements": "Proxy reload / socket API access on application tier",
        "supports_rollback": "Yes (reloads previous upstream weights)",
    },
]


class RoutingAdapter(ABC):
    @abstractmethod
    def apply_action(
        self,
        action_category: str,
        recommended_action: str,
        action_params: Dict[str, Any],
        mode: DeploymentMode,
    ) -> Dict[str, Any]:
        """Apply an approved action and return snapshot + execution details."""

    @abstractmethod
    def rollback_action(self, snapshot: Dict[str, Any], mode: DeploymentMode) -> Dict[str, Any]:
        """Restore system state from a prior snapshot."""


class LocalPolicyExecutionAdapter(RoutingAdapter):
    """
    Safe local execution adapter that records active policy state in config/active_policy.json.
    Never modifies host OS kernel routes or public network devices autonomously.
    """

    def __init__(self, state_path: Optional[Path] = None) -> None:
        self.state_path = state_path or (PROJECT_ROOT / "config" / "active_policy.json")
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.state_path.exists():
            self._write_state(
                {
                    "active_routes": {},
                    "qos_policy": "default",
                    "rate_limit_rps": None,
                    "db_pool_target": None,
                    "worker_target": None,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            )

    def _read_state(self) -> Dict[str, Any]:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _write_state(self, data: Dict[str, Any]) -> None:
        self.state_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def get_current_state(self) -> Dict[str, Any]:
        return self._read_state()

    def apply_action(
        self,
        action_category: str,
        recommended_action: str,
        action_params: Dict[str, Any],
        mode: DeploymentMode,
    ) -> Dict[str, Any]:
        if mode == DeploymentMode.READ_ONLY:
            return {
                "executed": False,
                "mode": mode.value,
                "message": "Read-only monitoring mode active: infrastructure execution blocked.",
                "previous_snapshot": self._read_state(),
            }

        prev = self._read_state()
        if mode == DeploymentMode.RECOMMENDATION:
            return {
                "executed": False,
                "mode": mode.value,
                "message": (
                    "Recommendation mode: action approved and logged for operator runbook; "
                    "switch deployment_mode to 'simulation' or 'approval_execution' to apply automatically after approval."
                ),
                "previous_snapshot": prev,
            }

        # Simulation or approval_execution mode (both require prior human approval)
        new_state = dict(prev)
        if "routes" in action_params:
            new_state["active_routes"] = action_params["routes"]
        if "qos_policy" in action_params:
            new_state["qos_policy"] = action_params["qos_policy"]
        if "rate_limit_rps" in action_params:
            new_state["rate_limit_rps"] = action_params["rate_limit_rps"]
        if "db_pool_target" in action_params:
            new_state["db_pool_target"] = action_params["db_pool_target"]
        if "worker_target" in action_params:
            new_state["worker_target"] = action_params["worker_target"]

        new_state["last_applied_action"] = recommended_action
        new_state["last_applied_category"] = action_category
        new_state["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._write_state(new_state)

        return {
            "executed": True,
            "mode": mode.value,
            "message": f"Approved action '{recommended_action}' applied to safe {mode.value} policy layer.",
            "previous_snapshot": prev,
            "new_state": new_state,
        }

    def rollback_action(self, snapshot: Dict[str, Any], mode: DeploymentMode) -> Dict[str, Any]:
        if mode == DeploymentMode.READ_ONLY:
            return {"rolled_back": False, "message": "Read-only mode active; no state to revert."}
        if not snapshot:
            return {"rolled_back": False, "message": "No previous state snapshot available."}
        restored = dict(snapshot)
        restored["rolled_back_at"] = datetime.now(timezone.utc).isoformat()
        self._write_state(restored)
        return {
            "rolled_back": True,
            "message": "Previous configuration state restored successfully.",
            "restored_state": restored,
        }


_adapter_instance: Optional[LocalPolicyExecutionAdapter] = None


def get_routing_adapter() -> LocalPolicyExecutionAdapter:
    global _adapter_instance
    if _adapter_instance is None:
        _adapter_instance = LocalPolicyExecutionAdapter()
    return _adapter_instance
