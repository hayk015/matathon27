"""Root-cause diagnosis engine separating network, server, DB, app, and queue issues."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

from backend.diagnosis.bottleneck_classifier import get_bottleneck_classifier


@dataclass
class RootCauseDiagnosis:
    primary_bottleneck: str
    severity: str  # "healthy", "moderate", "critical", "inconclusive"
    confidence: float
    evidence_sufficient: bool
    evidence: List[str] = field(default_factory=list)
    is_network_solvable: bool = False
    rerouting_explanation: str = ""
    contributing_subsystems: List[str] = field(default_factory=list)
    class_probabilities: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "primary_bottleneck": self.primary_bottleneck,
            "severity": self.severity,
            "confidence": round(self.confidence, 4),
            "evidence_sufficient": self.evidence_sufficient,
            "evidence": self.evidence,
            "is_network_solvable": self.is_network_solvable,
            "rerouting_explanation": self.rerouting_explanation,
            "contributing_subsystems": self.contributing_subsystems,
            "class_probabilities": self.class_probabilities,
        }


def diagnose_root_cause(
    features: Dict[str, float],
    has_alternative_paths: bool = True,
) -> RootCauseDiagnosis:
    """
    Correlate network, server, database, and application metrics with ML bottleneck classification.
    Explicitly prevents recommending network rerouting for CPU, RAM, or DB bottlenecks.
    """
    cls_res = get_bottleneck_classifier().classify(features)
    bottleneck = cls_res["bottleneck"]
    conf = float(cls_res["confidence"])
    sufficient = bool(cls_res["evidence_sufficient"])

    bw = float(features.get("bandwidth_utilization_pct", 0.0))
    loss = float(features.get("packet_loss_pct", 0.0))
    lat = float(features.get("latency_ms", 0.0))
    cpu = float(features.get("cpu_utilization_pct", 0.0))
    ram = float(features.get("ram_utilization_pct", 0.0))
    db_ms = float(features.get("db_response_time_ms", 0.0))
    db_pool = float(features.get("db_pool_usage_pct", 0.0))
    srv_ms = float(features.get("server_response_time_ms", 0.0))
    err = float(features.get("app_error_rate_pct", 0.0))
    q_len = float(features.get("network_queue_length", 0.0))
    conns = float(features.get("active_connections", 0.0))

    evidence: List[str] = []
    subsystems: List[str] = []

    if bw >= 75.0 or loss >= 1.5 or lat >= 100.0:
        subsystems.append("network")
        evidence.append(
            f"Network pressure: bandwidth={bw:.1f}%, latency={lat:.1f}ms, packet_loss={loss:.2f}%."
        )
    if cpu >= 80.0:
        subsystems.append("cpu")
        evidence.append(
            f"Server CPU saturation at {cpu:.1f}% while network bandwidth utilization is {bw:.1f}%."
        )
    if ram >= 82.0:
        subsystems.append("ram")
        evidence.append(
            f"Server memory utilization elevated at {ram:.1f}% (network utilization={bw:.1f}%)."
        )
    if db_ms >= 120.0 or db_pool >= 80.0:
        subsystems.append("database")
        evidence.append(
            f"Database latency={db_ms:.1f}ms and connection-pool usage={db_pool:.1f}%."
        )
    if srv_ms >= 180.0 or err >= 3.0:
        subsystems.append("application")
        evidence.append(
            f"Application response time={srv_ms:.1f}ms with error rate={err:.2f}%."
        )
    if q_len >= 35.0 or conns >= 320.0:
        subsystems.append("queue")
        evidence.append(
            f"Active connections={int(conns)} with queue length={int(q_len)}."
        )

    if not sufficient:
        return RootCauseDiagnosis(
            primary_bottleneck=bottleneck,
            severity="healthy" if not evidence else "inconclusive",
            confidence=conf,
            evidence_sufficient=False,
            evidence=evidence or [cls_res.get("reason", "No threshold breaches detected.")],
            is_network_solvable=False,
            rerouting_explanation="No rerouting recommended because telemetry shows healthy operation or insufficient evidence.",
            contributing_subsystems=subsystems,
            class_probabilities=cls_res.get("class_probabilities", {}),
        )

    # Determine severity & rerouting applicability
    is_net_solvable = bottleneck in ("Network bandwidth congestion", "Connection or queue bottleneck")
    if bottleneck == "CPU bottleneck":
        reroute_note = (
            f"Network rerouting alone will NOT resolve this issue: CPU utilization is {cpu:.1f}% "
            f"while network utilization is only {bw:.1f}%. Compute optimization, worker balancing, "
            f"or request throttling is required."
        )
    elif bottleneck == "RAM bottleneck":
        reroute_note = (
            f"Network rerouting will NOT relieve RAM exhaustion ({ram:.1f}%). Memory-cache tuning, "
            f"connection limits, or vertical/horizontal server scaling is required."
        )
    elif bottleneck == "Database bottleneck":
        reroute_note = (
            f"Database query latency ({db_ms:.1f}ms) / pool usage ({db_pool:.1f}%) is the root cause; "
            f"rerouting network paths will not speed up database execution. Optimize queries, pooling, or caching."
        )
    elif bottleneck == "Application processing bottleneck":
        reroute_note = (
            f"Application handler processing is slow ({srv_ms:.1f}ms, error rate {err:.2f}%). "
            f"Use caching, worker tuning, or endpoint throttling rather than network rerouting."
        )
    elif is_net_solvable and not has_alternative_paths:
        is_net_solvable = False
        reroute_note = (
            "Network congestion detected, but no alternative redundant path is available in the current "
            "topology. Recommend traffic shaping, QoS prioritization, and queue management instead."
        )
    else:
        reroute_note = (
            "Alternative network paths exist and link saturation/queueing is the primary cause; "
            "multi-objective path optimization and load distribution are appropriate."
        )

    is_critical = (
        bw >= 88.0 or loss >= 3.0 or lat >= 160.0 or cpu >= 92.0 or ram >= 92.0 or db_ms >= 220.0 or err >= 6.0
    )
    severity = "critical" if is_critical else "moderate"

    return RootCauseDiagnosis(
        primary_bottleneck=bottleneck,
        severity=severity,
        confidence=conf,
        evidence_sufficient=True,
        evidence=evidence,
        is_network_solvable=is_net_solvable,
        rerouting_explanation=reroute_note,
        contributing_subsystems=subsystems,
        class_probabilities=cls_res.get("class_probabilities", {}),
    )
