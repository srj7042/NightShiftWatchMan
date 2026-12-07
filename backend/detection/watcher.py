"""Autonomous background service watcher for zero-touch 3 AM incident detection and remediation."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from sqlalchemy import select

from core.config import get_settings
from db.models import Incident
from db.session import get_session_factory
from investigation.collectors import fetch_live_health, load_scenarios
from orchestrator.state_machine import run_incident_workflow

logger = logging.getLogger("nightshift.watcher")

_AUTONOMY_STATE: dict[str, Any] = {
    "watcher_enabled": True,
    "auto_remediate_enabled": False,
    "last_poll_at": None,
    "last_status": "idle",
}


def init_autonomy_state() -> None:
    settings = get_settings()
    _AUTONOMY_STATE["watcher_enabled"] = settings.auto_watch_enabled
    _AUTONOMY_STATE["auto_remediate_enabled"] = settings.auto_remediate_enabled


def get_autonomy_state() -> dict[str, Any]:
    return dict(_AUTONOMY_STATE)


def update_autonomy_state(*, watcher_enabled: bool | None = None, auto_remediate_enabled: bool | None = None) -> dict[str, Any]:
    if watcher_enabled is not None:
        _AUTONOMY_STATE["watcher_enabled"] = watcher_enabled
    if auto_remediate_enabled is not None:
        _AUTONOMY_STATE["auto_remediate_enabled"] = auto_remediate_enabled
    return dict(_AUTONOMY_STATE)


def _match_scenario_for_fault(fault_type: str) -> dict[str, Any] | None:
    for sc in load_scenarios():
        if sc.get("fault_type") == fault_type and sc.get("is_live_injectable"):
            return sc
    return None


async def poll_once() -> None:
    """Poll target service health and autonomously trigger incident workflow if degraded."""
    import time

    _AUTONOMY_STATE["last_poll_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if not _AUTONOMY_STATE["watcher_enabled"]:
        _AUTONOMY_STATE["last_status"] = "paused"
        return

    health = await fetch_live_health()
    status = health.get("status", "unreachable")
    active_fault = health.get("active_fault")

    if status == "unreachable":
        _AUTONOMY_STATE["last_status"] = "target_unreachable"
        return

    if status == "healthy" and not active_fault:
        _AUTONOMY_STATE["last_status"] = "nominal"
        return

    fault_type = str(active_fault or "unknown")
    _AUTONOMY_STATE["last_status"] = f"anomaly:{fault_type}"

    db = get_session_factory()()
    try:
        # Deduplicate: skip if an active (non-terminal) incident already exists for this fault
        existing = (
            db.execute(
                select(Incident).where(
                    Incident.fault_type == fault_type,
                    Incident.state.notin_(["APPROVED", "AUTO_APPROVED", "REJECTED", "FAILED"]),
                )
            )
            .scalars()
            .first()
        )
        if existing is not None:
            return

        scenario = _match_scenario_for_fault(fault_type)
        metrics = (
            scenario["metrics_snapshot"]
            if scenario
            else {
                "error_rate_5xx": 0.25,
                "p99_latency_ms": 1800,
                "db_pool_active": health.get("db_pool_active", 0),
                "db_pool_max": health.get("db_pool_max", 5),
                "memory_bytes": health.get("export_cache_bytes", 0),
            }
        )
        logs = (
            scenario["logs"]
            if scenario
            else [{"level": "ERROR", "event": fault_type, "service": health.get("service", "orders-api")}]
        )
        deploys = scenario.get("deployment_history", []) if scenario else []

        logger.info("Watcher detected live fault '%s'; starting autonomous workflow", fault_type)
        await run_incident_workflow(
            db,
            scenario_id=scenario["id"] if scenario else None,
            service=str(health.get("service", "orders-api")),
            metrics=metrics,
            logs=logs,
            health=health,
            deployment_history=deploys,
            actor="nightshift-watcher",
            auto_remediate=bool(_AUTONOMY_STATE["auto_remediate_enabled"]),
        )
    finally:
        db.close()


async def watcher_loop() -> None:
    settings = get_settings()
    interval = max(3, settings.auto_watch_interval_seconds)
    while True:
        try:
            await poll_once()
        except Exception as exc:
            logger.warning("Watcher poll error: %s", exc)
        await asyncio.sleep(interval)
