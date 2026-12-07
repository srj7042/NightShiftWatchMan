"""FastAPI API routes for NightShiftWatchMan."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from api.deps import COOKIE_NAME, check_rate_limit, get_current_user
from core.config import get_settings
from core.security import create_session_token, verify_password
from db.models import (
    ApprovalDecision,
    AuditEvent,
    EvaluationRun,
    EvidenceItem,
    Incident,
    PatchProposal,
    User,
)
from db.session import get_db
from detection.watcher import get_autonomy_state, update_autonomy_state
from investigation.collectors import (
    fetch_live_health,
    get_scenario_by_id,
    inject_live_fault,
    load_scenarios,
    reset_live_faults,
)
from orchestrator.state_machine import run_incident_workflow, transition_state

router = APIRouter(prefix="/api")


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class InjectIncidentRequest(BaseModel):
    scenario_id: str = Field(min_length=1, max_length=128)
    use_live_app: bool = True


class DecisionRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class AutonomyConfigRequest(BaseModel):
    watcher_enabled: bool | None = None
    auto_remediate_enabled: bool | None = None


@router.get("/health")
async def api_health(db: Session = Depends(get_db)) -> dict[str, Any]:
    db.execute(select(1))
    live_health = await fetch_live_health()
    return {
        "status": "healthy",
        "service": "nightshift-backend",
        "target_service_health": live_health,
    }


@router.post("/auth/login")
def login(
    body: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    _: None = Depends(check_rate_limit),
) -> dict[str, Any]:
    settings = get_settings()
    user = db.execute(select(User).where(User.username == body.username)).scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        db.add(
            AuditEvent(
                actor=body.username,
                action="auth.login_failed",
                details_json={"username": body.username},
            )
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    token, csrf_token = create_session_token(user.username, user.role, settings.session_secret)
    is_prod = settings.nightshift_env.lower() == "production"
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        secure=is_prod,
        samesite="lax",
        max_age=3600 * 8,
        path="/",
    )
    db.add(
        AuditEvent(
            actor=user.username,
            action="auth.login_success",
            details_json={"role": user.role},
        )
    )
    db.commit()
    return {"username": user.username, "role": user.role, "csrf_token": csrf_token}


@router.post("/auth/logout")
def logout(response: Response, user: dict[str, Any] = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, str]:
    response.delete_cookie(COOKIE_NAME, path="/")
    db.add(AuditEvent(actor=user["sub"], action="auth.logout", details_json={}))
    db.commit()
    return {"status": "logged_out"}


@router.get("/auth/me")
def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return {"username": user["sub"], "role": user["role"], "csrf_token": user.get("csrf")}


@router.get("/overview")
async def get_overview(
    db: Session = Depends(get_db),
    _: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    incidents = db.execute(select(Incident).order_by(desc(Incident.created_at))).scalars().all()
    total = len(incidents)
    active = sum(1 for i in incidents if i.state not in {"APPROVED", "AUTO_APPROVED", "REJECTED", "FAILED"})
    awaiting = sum(1 for i in incidents if i.state == "AWAITING_APPROVAL")
    escalated = sum(1 for i in incidents if i.state == "ESCALATED_NEEDS_HUMAN")
    approved = sum(1 for i in incidents if i.state in {"APPROVED", "AUTO_APPROVED"})

    durations = []
    for inc in incidents:
        if inc.resolved_at and inc.created_at:
            durations.append((inc.resolved_at - inc.created_at).total_seconds())
    mttr_seconds = round(sum(durations) / len(durations), 2) if durations else None

    target_health = await fetch_live_health()
    return {
        "total_incidents": total,
        "active_incidents": active,
        "awaiting_approval": awaiting,
        "escalated_incidents": escalated,
        "approved_incidents": approved,
        "mttr_seconds": mttr_seconds,
        "target_service": target_health,
        "autonomy": get_autonomy_state(),
    }


@router.get("/autonomy")
def get_autonomy(_: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return get_autonomy_state()


@router.post("/autonomy")
def set_autonomy(
    body: AutonomyConfigRequest,
    db: Session = Depends(get_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    updated = update_autonomy_state(
        watcher_enabled=body.watcher_enabled,
        auto_remediate_enabled=body.auto_remediate_enabled,
    )
    db.add(
        AuditEvent(
            actor=user["sub"],
            action="autonomy.updated",
            details_json=updated,
        )
    )
    db.commit()
    return updated


@router.get("/scenarios")
def list_scenarios(_: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    scenarios = load_scenarios()
    return {
        "synthetic_fixture": True,
        "scenarios": [
            {
                "id": s["id"],
                "title": s["title"],
                "service": s["service"],
                "fault_type": s["fault_type"],
                "severity": s["severity"],
                "is_live_injectable": s["is_live_injectable"],
                "expected_escalate": s["expected_escalate"],
            }
            for s in scenarios
        ],
    }


@router.post("/incidents/inject")
async def inject_incident(
    body: InjectIncidentRequest,
    db: Session = Depends(get_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    scenario = get_scenario_by_id(body.scenario_id)
    if not scenario:
        raise HTTPException(status_code=404, detail="Scenario not found")

    live_health: dict[str, Any] = {"status": "fixture_only"}
    if body.use_live_app and scenario.get("is_live_injectable"):
        await reset_live_faults()
        inject_resp = await inject_live_fault(scenario["fault_type"])
        if inject_resp.get("status") == "injected":
            live_health = inject_resp.get("health", {})
        else:
            live_health = {"status": "degraded_fixture_fallback", "detail": inject_resp}

    # Merge live health with deterministic scenario metrics/logs
    health_payload = (
        live_health
        if live_health.get("status") in {"healthy", "degraded"}
        else {
            "status": "degraded" if scenario["expected_incident"] else "healthy",
            "db_pool_active": scenario["metrics_snapshot"]["db_pool_active"],
            "db_pool_max": scenario["metrics_snapshot"]["db_pool_max"],
            "export_cache_bytes": scenario["metrics_snapshot"]["memory_bytes"],
        }
    )

    incident = await run_incident_workflow(
        db,
        scenario_id=scenario["id"],
        service=scenario["service"],
        metrics=scenario["metrics_snapshot"],
        logs=scenario["logs"],
        health=health_payload,
        deployment_history=scenario.get("deployment_history", []),
        actor=user["sub"],
        auto_remediate=bool(get_autonomy_state()["auto_remediate_enabled"]),
    )

    if incident is None:
        return {"status": "nominal_no_incident", "incident_id": None}

    return {
        "status": "processed",
        "incident_id": incident.id,
        "state": incident.state,
        "severity": incident.severity,
    }


@router.get("/incidents")
def list_incidents(
    state: str | None = None,
    severity: str | None = None,
    db: Session = Depends(get_db),
    _: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    stmt = select(Incident).order_by(desc(Incident.created_at))
    if state:
        stmt = stmt.where(Incident.state == state)
    if severity:
        stmt = stmt.where(Incident.severity == severity)
    rows = db.execute(stmt).scalars().all()
    return [
        {
            "id": inc.id,
            "scenario_id": inc.scenario_id,
            "title": inc.title,
            "service": inc.service,
            "severity": inc.severity,
            "state": inc.state,
            "fault_type": inc.fault_type,
            "confidence": inc.confidence,
            "root_cause_summary": inc.root_cause_summary,
            "created_at": inc.created_at.isoformat(),
            "updated_at": inc.updated_at.isoformat(),
            "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
        }
        for inc in rows
    ]


@router.get("/incidents/{incident_id}")
def get_incident_detail(
    incident_id: str,
    db: Session = Depends(get_db),
    _: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    stmt = (
        select(Incident)
        .where(Incident.id == incident_id)
        .options(
            selectinload(Incident.evidence_items),
            selectinload(Incident.hypotheses),
            selectinload(Incident.agent_runs),
            selectinload(Incident.patches),
            selectinload(Incident.sandbox_runs),
            selectinload(Incident.approvals),
            selectinload(Incident.audit_events),
        )
    )
    inc = db.execute(stmt).scalar_one_or_none()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")

    return {
        "id": inc.id,
        "scenario_id": inc.scenario_id,
        "title": inc.title,
        "service": inc.service,
        "severity": inc.severity,
        "state": inc.state,
        "fault_type": inc.fault_type,
        "confidence": inc.confidence,
        "root_cause_summary": inc.root_cause_summary,
        "escalated_reason": inc.escalated_reason,
        "created_at": inc.created_at.isoformat(),
        "updated_at": inc.updated_at.isoformat(),
        "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
        "evidence": [
            {
                "id": e.id,
                "stage": e.stage,
                "kind": e.kind,
                "source": e.source,
                "payload": e.payload_json,
                "created_at": e.created_at.isoformat(),
            }
            for e in inc.evidence_items
        ],
        "hypotheses": [
            {
                "id": h.id,
                "rank": h.rank,
                "title": h.title,
                "category": h.category,
                "confidence": h.confidence,
                "reasoning": h.reasoning,
                "evidence_refs": h.evidence_refs_json,
                "missing_evidence": h.missing_evidence_json,
            }
            for h in inc.hypotheses
        ],
        "agent_runs": [
            {
                "id": r.id,
                "agent_name": r.agent_name,
                "state": r.state,
                "status": r.status,
                "output": r.output_json,
                "error_message": r.error_message,
                "duration_ms": r.duration_ms,
                "retries": r.retries,
                "started_at": r.started_at.isoformat(),
            }
            for r in inc.agent_runs
        ],
        "patches": [
            {
                "id": p.id,
                "target_file": p.target_file,
                "unified_diff": p.unified_diff,
                "explanation": p.explanation,
                "risk_level": p.risk_level,
                "policy_validated": p.policy_validated,
                "created_at": p.created_at.isoformat(),
            }
            for p in inc.patches
        ],
        "sandbox_runs": [
            {
                "id": s.id,
                "patch_id": s.patch_id,
                "execution_mode": s.execution_mode,
                "container_id": s.container_id,
                "exit_code": s.exit_code,
                "tests_passed": s.tests_passed,
                "tests_failed": s.tests_failed,
                "stdout": s.stdout_redacted,
                "stderr": s.stderr_redacted,
                "duration_ms": s.duration_ms,
                "pre_health": s.pre_health_json,
                "post_health": s.post_health_json,
                "recovery_verified": s.recovery_verified,
                "created_at": s.created_at.isoformat(),
            }
            for s in inc.sandbox_runs
        ],
        "approvals": [
            {
                "id": a.id,
                "decision": a.decision,
                "actor": a.actor,
                "reason": a.reason,
                "created_at": a.created_at.isoformat(),
            }
            for a in inc.approvals
        ],
        "audit_events": [
            {
                "id": a.id,
                "actor": a.actor,
                "action": a.action,
                "details": a.details_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in inc.audit_events
        ],
    }


@router.post("/incidents/{incident_id}/approve")
async def approve_incident(
    incident_id: str,
    body: DecisionRequest,
    db: Session = Depends(get_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    inc = db.execute(select(Incident).where(Incident.id == incident_id)).scalar_one_or_none()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    if inc.state not in {"AWAITING_APPROVAL", "ESCALATED_NEEDS_HUMAN"}:
        raise HTTPException(status_code=409, detail=f"Cannot approve incident in state {inc.state}")

    latest_patch = (
        db.execute(
            select(PatchProposal)
            .where(PatchProposal.incident_id == incident_id)
            .order_by(desc(PatchProposal.created_at))
        )
        .scalars()
        .first()
    )

    db.add(
        ApprovalDecision(
            incident_id=inc.id,
            patch_id=latest_patch.id if latest_patch else None,
            decision="approved",
            actor=user["sub"],
            reason=body.reason,
        )
    )
    inc.resolved_at = datetime.now(timezone.utc)
    transition_state(db, inc, "APPROVED", actor=user["sub"])
    await reset_live_faults()
    return {"incident_id": inc.id, "state": inc.state, "approved_by": user["sub"]}


@router.post("/incidents/{incident_id}/reject")
def reject_incident(
    incident_id: str,
    body: DecisionRequest,
    db: Session = Depends(get_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    inc = db.execute(select(Incident).where(Incident.id == incident_id)).scalar_one_or_none()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    if inc.state not in {"AWAITING_APPROVAL", "ESCALATED_NEEDS_HUMAN"}:
        raise HTTPException(status_code=409, detail=f"Cannot reject incident in state {inc.state}")

    latest_patch = (
        db.execute(
            select(PatchProposal)
            .where(PatchProposal.incident_id == incident_id)
            .order_by(desc(PatchProposal.created_at))
        )
        .scalars()
        .first()
    )
    db.add(
        ApprovalDecision(
            incident_id=inc.id,
            patch_id=latest_patch.id if latest_patch else None,
            decision="rejected",
            actor=user["sub"],
            reason=body.reason,
        )
    )
    transition_state(db, inc, "REJECTED", actor=user["sub"])
    return {"incident_id": inc.id, "state": inc.state, "rejected_by": user["sub"]}


@router.get("/incidents/{incident_id}/report")
def get_incident_report(
    incident_id: str,
    db: Session = Depends(get_db),
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    detail = get_incident_detail(incident_id, db, user)
    lines = [
        f"# NightShiftWatchMan Incident Report: {detail['id']}",
        f"- **Title**: {detail['title']}",
        f"- **Service**: {detail['service']}",
        f"- **Severity**: {detail['severity']}",
        f"- **State**: {detail['state']}",
        f"- **Created**: {detail['created_at']}",
        f"- **Root Cause Summary**: {detail['root_cause_summary'] or 'Escalated / Unresolved'}",
        f"- **Confidence**: {detail['confidence']}",
        "",
        "## Ranked Hypotheses",
    ]
    for h in detail["hypotheses"]:
        lines.append(f"### #{h['rank']} {h['title']} (confidence={h['confidence']})")
        lines.append(f"- Category: `{h['category']}`")
        lines.append(f"- Reasoning: {h['reasoning']}")
        lines.append(f"- Evidence Refs: {', '.join(h['evidence_refs'])}")
        if h["missing_evidence"]:
            lines.append(f"- Missing Evidence: {', '.join(h['missing_evidence'])}")
    if detail["patches"]:
        p = detail["patches"][-1]
        lines.extend(["", "## Proposed Patch", f"Target: `{p['target_file']}`", "", "```diff", p["unified_diff"], "```"])
    if detail["sandbox_runs"]:
        s = detail["sandbox_runs"][-1]
        lines.extend(
            [
                "",
                "## Sandbox Verification",
                f"- Mode: `{s['execution_mode']}`",
                f"- Exit Code: `{s['exit_code']}` | Passed: `{s['tests_passed']}` | Failed: `{s['tests_failed']}`",
                f"- Recovery Verified: `{s['recovery_verified']}`",
            ]
        )
    return {"incident_id": incident_id, "markdown": "\n".join(lines), "data": detail}


@router.get("/logs")
def list_logs(
    level: str | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
    _: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    items = (
        db.execute(
            select(EvidenceItem)
            .where(EvidenceItem.kind == "logs")
            .order_by(desc(EvidenceItem.created_at))
            .limit(50)
        )
        .scalars()
        .all()
    )
    results: list[dict[str, Any]] = []
    for item in items:
        for entry in item.payload_json.get("entries", []):
            if level and str(entry.get("level", "")).upper() != level.upper():
                continue
            if search and search.lower() not in str(entry).lower():
                continue
            results.append({"incident_id": item.incident_id, **entry})
    return results


@router.get("/audit")
def list_audit_events(
    limit: int = 100,
    db: Session = Depends(get_db),
    _: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    rows = (
        db.execute(select(AuditEvent).order_by(desc(AuditEvent.created_at)).limit(min(limit, 250)))
        .scalars()
        .all()
    )
    return [
        {
            "id": a.id,
            "incident_id": a.incident_id,
            "actor": a.actor,
            "action": a.action,
            "details": a.details_json,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@router.get("/evaluation")
def list_evaluations(
    db: Session = Depends(get_db),
    _: dict[str, Any] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    rows = db.execute(select(EvaluationRun).order_by(desc(EvaluationRun.created_at)).limit(10)).scalars().all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "total_scenarios": r.total_scenarios,
            "metrics": r.metrics_json,
            "baseline_metrics": r.baseline_metrics_json,
            "details": r.details_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/evaluation/run")
async def trigger_evaluation(
    db: Session = Depends(get_db),
    _: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    import sys
    from pathlib import Path

    eval_dir = Path(__file__).resolve().parents[2] / "evaluation"
    if str(eval_dir) not in sys.path:
        sys.path.insert(0, str(eval_dir))
    from benchmark import run_benchmark

    return await run_benchmark(db)
