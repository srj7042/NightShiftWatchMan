"""Controlled finite-state-machine orchestrator for NightShiftWatchMan incident response."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from agents.specialists import (
    CodeInvestigationAgent,
    CodeInvestigationInput,
    DetectionAgent,
    DetectionAgentInput,
    LogInvestigationAgent,
    LogInvestigationInput,
    MetricsInvestigationAgent,
    MetricsInvestigationInput,
    RepairAgent,
    RepairInput,
    RootCauseAnalysisAgent,
    RCAInput,
)
from core.security import redact_secrets
from db.models import (
    AgentRun,
    ApprovalDecision,
    AuditEvent,
    EvidenceItem,
    Hypothesis,
    Incident,
    PatchProposal,
    SandboxTestRun,
)
from investigation.collectors import collect_source_snapshots, reset_live_faults
from verification.sandbox_runner import run_patch_in_sandbox

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "DETECTED": {"COLLECTING_EVIDENCE", "FAILED"},
    "COLLECTING_EVIDENCE": {"INVESTIGATING_LOGS", "FAILED"},
    "INVESTIGATING_LOGS": {"INVESTIGATING_METRICS", "FAILED"},
    "INVESTIGATING_METRICS": {"INVESTIGATING_CODE", "FAILED"},
    "INVESTIGATING_CODE": {"ANALYZING_ROOT_CAUSE", "FAILED"},
    "ANALYZING_ROOT_CAUSE": {"GENERATING_PATCH", "ESCALATED_NEEDS_HUMAN", "FAILED"},
    "GENERATING_PATCH": {"TESTING_IN_SANDBOX", "FAILED"},
    "TESTING_IN_SANDBOX": {"VERIFYING_RECOVERY", "FAILED"},
    "VERIFYING_RECOVERY": {"AWAITING_APPROVAL", "ESCALATED_NEEDS_HUMAN", "FAILED"},
    "AWAITING_APPROVAL": {"APPROVED", "AUTO_APPROVED", "REJECTED"},
    "ESCALATED_NEEDS_HUMAN": {"APPROVED", "REJECTED"},
    "APPROVED": set(),
    "AUTO_APPROVED": set(),
    "REJECTED": set(),
    "FAILED": set(),
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def transition_state(db: Session, incident: Incident, new_state: str, actor: str = "orchestrator") -> None:
    allowed = ALLOWED_TRANSITIONS.get(incident.state, set())
    if new_state not in allowed:
        raise ValueError(f"Illegal state transition: {incident.state} -> {new_state}")
    old_state = incident.state
    incident.state = new_state
    incident.updated_at = _utcnow()
    db.add(
        AuditEvent(
            incident_id=incident.id,
            actor=actor,
            action="incident.state_changed",
            details_json={"from": old_state, "to": new_state},
        )
    )
    db.commit()


def _record_agent_run(
    db: Session,
    incident_id: str,
    agent_name: str,
    state: str,
    status: str,
    input_data: dict[str, Any],
    output_data: dict[str, Any],
    meta: dict[str, Any],
    error_message: str | None = None,
) -> None:
    now = _utcnow()
    db.add(
        AgentRun(
            incident_id=incident_id,
            agent_name=agent_name,
            state=state,
            status=status,
            input_json=redact_secrets(input_data),
            output_json=redact_secrets(output_data),
            error_message=error_message,
            duration_ms=int(meta.get("duration_ms", 0)),
            retries=int(meta.get("retries", 0)),
            started_at=now,
            finished_at=now,
        )
    )
    db.commit()


async def run_incident_workflow(
    db: Session,
    *,
    scenario_id: str | None,
    service: str,
    metrics: dict[str, Any],
    logs: list[dict[str, Any]],
    health: dict[str, Any],
    deployment_history: list[dict[str, Any]],
    actor: str = "system",
    auto_remediate: bool = False,
) -> Incident | None:
    """Execute the full bounded incident-response state machine."""
    safe_logs = redact_secrets(logs)
    safe_metrics = redact_secrets(metrics)
    safe_health = redact_secrets(health)

    # 1. Detection Stage
    det_agent = DetectionAgent()
    det_input = DetectionAgentInput(
        service=service, metrics=safe_metrics, logs=safe_logs, health=safe_health
    )
    det_result, det_meta = await det_agent.run(det_input)
    if not det_result.is_incident:
        db.add(
            AuditEvent(
                actor=actor,
                action="detection.nominal",
                details_json={"service": service, "scenario_id": scenario_id},
            )
        )
        db.commit()
        return None

    incident = Incident(
        scenario_id=scenario_id,
        title=det_result.title,
        service=service,
        severity=det_result.severity,
        state="DETECTED",
        fault_type=det_result.fault_type,
    )
    db.add(incident)
    db.flush()
    db.add(
        AuditEvent(
            incident_id=incident.id,
            actor=actor,
            action="incident.detected",
            details_json={
                "severity": det_result.severity,
                "fault_type": det_result.fault_type,
                "signals": det_result.signals,
            },
        )
    )
    db.commit()
    _record_agent_run(
        db,
        incident.id,
        det_agent.name,
        "DETECTED",
        "completed",
        det_input.model_dump(),
        det_result.model_dump(),
        det_meta,
    )

    try:
        # 2. Collect Evidence
        transition_state(db, incident, "COLLECTING_EVIDENCE")
        source_snapshots = collect_source_snapshots()
        db.add_all(
            [
                EvidenceItem(
                    incident_id=incident.id,
                    stage="collection",
                    kind="logs",
                    source=service,
                    payload_json={"entries": safe_logs},
                ),
                EvidenceItem(
                    incident_id=incident.id,
                    stage="collection",
                    kind="metrics",
                    source=service,
                    payload_json={"metrics": safe_metrics, "health": safe_health},
                ),
                EvidenceItem(
                    incident_id=incident.id,
                    stage="collection",
                    kind="deployments",
                    source="git-history",
                    payload_json={"commits": deployment_history},
                ),
                EvidenceItem(
                    incident_id=incident.id,
                    stage="collection",
                    kind="source_code",
                    source="sandbox/vulnerable-app",
                    payload_json={"files": list(source_snapshots.keys())},
                ),
            ]
        )
        db.commit()

        # 3. Log Investigation
        transition_state(db, incident, "INVESTIGATING_LOGS")
        log_agent = LogInvestigationAgent()
        log_in = LogInvestigationInput(logs=safe_logs)
        log_out, log_meta = await log_agent.run(log_in)
        _record_agent_run(
            db,
            incident.id,
            log_agent.name,
            "INVESTIGATING_LOGS",
            "completed",
            {"log_count": len(safe_logs)},
            log_out.model_dump(),
            log_meta,
        )

        # 4. Metrics Investigation
        transition_state(db, incident, "INVESTIGATING_METRICS")
        met_agent = MetricsInvestigationAgent()
        met_in = MetricsInvestigationInput(metrics=safe_metrics, health=safe_health)
        met_out, met_meta = await met_agent.run(met_in)
        _record_agent_run(
            db,
            incident.id,
            met_agent.name,
            "INVESTIGATING_METRICS",
            "completed",
            met_in.model_dump(),
            met_out.model_dump(),
            met_meta,
        )

        # 5. Code Investigation
        transition_state(db, incident, "INVESTIGATING_CODE")
        code_agent = CodeInvestigationAgent()
        code_in = CodeInvestigationInput(
            source_snapshots=source_snapshots,
            deployment_history=deployment_history,
            log_findings=log_out,
            metrics_findings=met_out,
        )
        code_out, code_meta = await code_agent.run(code_in)
        _record_agent_run(
            db,
            incident.id,
            code_agent.name,
            "INVESTIGATING_CODE",
            "completed",
            {"files_scanned": list(source_snapshots.keys())},
            code_out.model_dump(),
            code_meta,
        )

        # 6. Root Cause Analysis
        transition_state(db, incident, "ANALYZING_ROOT_CAUSE")
        rca_agent = RootCauseAnalysisAgent()
        rca_in = RCAInput(
            fault_type_hint=det_result.fault_type,
            log_findings=log_out,
            metrics_findings=met_out,
            code_findings=code_out,
        )
        rca_out, rca_meta = await rca_agent.run(rca_in)
        _record_agent_run(
            db,
            incident.id,
            rca_agent.name,
            "ANALYZING_ROOT_CAUSE",
            "completed",
            {"fault_type_hint": det_result.fault_type},
            rca_out.model_dump(),
            rca_meta,
        )

        for h in rca_out.hypotheses:
            db.add(
                Hypothesis(
                    incident_id=incident.id,
                    rank=h.rank,
                    title=h.title,
                    category=h.category,
                    confidence=h.confidence,
                    reasoning=h.reasoning,
                    evidence_refs_json=h.evidence_refs,
                    missing_evidence_json=h.missing_evidence,
                )
            )
        incident.confidence = rca_out.top_confidence
        incident.root_cause_summary = rca_out.hypotheses[0].title if rca_out.hypotheses else None
        db.commit()

        if rca_out.should_escalate:
            incident.escalated_reason = rca_out.escalation_reason
            transition_state(db, incident, "ESCALATED_NEEDS_HUMAN")
            return incident

        # 7. Patch Generation
        transition_state(db, incident, "GENERATING_PATCH")
        repair_agent = RepairAgent()
        repair_in = RepairInput(
            top_hypothesis=rca_out.hypotheses[0],
            source_snapshots=source_snapshots,
        )
        repair_out, repair_meta = await repair_agent.run(repair_in)
        _record_agent_run(
            db,
            incident.id,
            repair_agent.name,
            "GENERATING_PATCH",
            "completed",
            {"target_file": repair_out.target_file},
            repair_out.model_dump(),
            repair_meta,
        )

        patch = PatchProposal(
            incident_id=incident.id,
            target_file=repair_out.target_file,
            unified_diff=repair_out.unified_diff,
            explanation=repair_out.explanation,
            risk_level=repair_out.risk_level,
            policy_validated=repair_out.policy_validated,
        )
        db.add(patch)
        db.commit()

        # 8. Isolated Sandbox Execution & Pytest
        transition_state(db, incident, "TESTING_IN_SANDBOX")
        sbx_start = time.perf_counter()
        sbx_res = run_patch_in_sandbox(
            target_file=repair_out.target_file,
            unified_diff=repair_out.unified_diff,
            fault_type=det_result.fault_type,
            pre_health=safe_health,
        )
        sbx_dur = int((time.perf_counter() - sbx_start) * 1000)

        sbx_run = SandboxTestRun(
            incident_id=incident.id,
            patch_id=patch.id,
            execution_mode=sbx_res.execution_mode,
            container_id=sbx_res.container_id,
            exit_code=sbx_res.exit_code,
            tests_passed=sbx_res.tests_passed,
            tests_failed=sbx_res.tests_failed,
            stdout_redacted=sbx_res.stdout_redacted,
            stderr_redacted=sbx_res.stderr_redacted,
            duration_ms=sbx_res.duration_ms,
            pre_health_json=sbx_res.pre_health,
            post_health_json=sbx_res.post_health,
            recovery_verified=sbx_res.recovery_verified,
        )
        db.add(sbx_run)
        db.commit()

        _record_agent_run(
            db,
            incident.id,
            "verification_agent",
            "TESTING_IN_SANDBOX",
            "completed",
            {"patch_id": patch.id, "execution_mode": sbx_res.execution_mode},
            {
                "exit_code": sbx_res.exit_code,
                "tests_passed": sbx_res.tests_passed,
                "tests_failed": sbx_res.tests_failed,
                "recovery_verified": sbx_res.recovery_verified,
            },
            {"duration_ms": sbx_dur, "retries": 0},
        )

        # 9. Verify Recovery & Require Human Approval (or Auto-Ship if policy met)
        transition_state(db, incident, "VERIFYING_RECOVERY")
        if sbx_res.recovery_verified:
            transition_state(db, incident, "AWAITING_APPROVAL")
            if auto_remediate and (incident.confidence or 0.0) >= 0.85 and patch.policy_validated:
                reason = (
                    f"Autonomous policy satisfied: confidence={incident.confidence:.2f} >= 0.85, "
                    f"policy_validated=True, sandbox_tests={sbx_res.tests_passed} passed / "
                    f"{sbx_res.tests_failed} failed, recovery_verified=True."
                )
                db.add(
                    ApprovalDecision(
                        incident_id=incident.id,
                        patch_id=patch.id,
                        decision="auto_approved",
                        actor="nightshift-autonomous",
                        reason=reason,
                    )
                )
                incident.resolved_at = _utcnow()
                transition_state(db, incident, "AUTO_APPROVED", actor="nightshift-autonomous")
                await reset_live_faults()
        else:
            incident.escalated_reason = (
                f"Sandbox verification did not confirm recovery (exit_code={sbx_res.exit_code}, "
                f"failed={sbx_res.tests_failed}). Escalating to human."
            )
            transition_state(db, incident, "ESCALATED_NEEDS_HUMAN")

        return incident

    except Exception as exc:
        incident.escalated_reason = f"Orchestrator error: {exc}"
        if incident.state != "FAILED":
            transition_state(db, incident, "FAILED")
        return incident
