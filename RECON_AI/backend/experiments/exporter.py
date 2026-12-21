"""Experiment export helpers (Markdown & JSON)."""

from __future__ import annotations

import json
from typing import Any, Dict


def format_experiment_markdown(exp: Dict[str, Any]) -> str:
    lines = [
        f"# RECON AI Experiment Report — {exp['experiment_id']}",
        f"- **Name:** {exp.get('name', '')}",
        f"- **Timestamp:** {exp.get('created_at', '')}",
        f"- **Selected Algorithm:** {exp.get('selected_algorithm', '')}",
        f"- **Approval Status:** {exp.get('user_approval', '')}",
        "",
        "## Network Configuration",
        "```json",
        json.dumps(exp.get("network_config", {}), indent=2),
        "```",
        "",
        "## Traffic Conditions",
        "```json",
        json.dumps(exp.get("traffic_conditions", {}), indent=2),
        "```",
        "",
        "## Applied Action",
        "```json",
        json.dumps(exp.get("applied_action", {}), indent=2),
        "```",
        "",
        "## Before Metrics",
        "```json",
        json.dumps(exp.get("before_metrics", {}), indent=2),
        "```",
        "",
        "## After Metrics",
        "```json",
        json.dumps(exp.get("after_metrics", {}), indent=2),
        "```",
        "",
        "## Rollback History",
        "```json",
        json.dumps(exp.get("rollback_history", []), indent=2),
        "```",
    ]
    return "\n".join(lines)
