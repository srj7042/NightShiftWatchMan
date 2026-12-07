"""Evidence collectors for logs, metrics, deployment history, and allow-listed source code."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from core.config import get_settings
from core.security import ALLOWED_PATCH_TARGETS, redact_secrets, validate_safe_path


def load_scenarios() -> list[dict[str, Any]]:
    settings = get_settings()
    data = json.loads(settings.scenarios_file.read_text(encoding="utf-8"))
    return data.get("scenarios", [])


def get_scenario_by_id(scenario_id: str) -> dict[str, Any] | None:
    for sc in load_scenarios():
        if sc["id"] == scenario_id:
            return sc
    return None


def collect_source_snapshots(base_dir: Path | None = None) -> dict[str, str]:
    """Read allow-listed source files safely for code investigation."""
    settings = get_settings()
    root = base_dir or settings.vulnerable_app_dir
    snapshots: dict[str, str] = {}
    for rel_path in sorted(ALLOWED_PATCH_TARGETS):
        safe_path = validate_safe_path(root, rel_path)
        if safe_path.exists():
            content = safe_path.read_text(encoding="utf-8")
            snapshots[rel_path] = str(redact_secrets(content))
    return snapshots


async def fetch_live_health(base_url: str | None = None) -> dict[str, Any]:
    """Fetch live /health from vulnerable-app if reachable."""
    settings = get_settings()
    url = (base_url or settings.vulnerable_app_url).rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{url}/health")
            if resp.status_code == 200:
                return redact_secrets(resp.json())
    except Exception as exc:
        return {"status": "unreachable", "error": str(exc)}
    return {"status": "unreachable"}


async def inject_live_fault(fault_type: str, base_url: str | None = None) -> dict[str, Any]:
    """Trigger deterministic fault injection on vulnerable-app if reachable."""
    settings = get_settings()
    url = (base_url or settings.vulnerable_app_url).rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                f"{url}/_fault/inject",
                json={"fault_type": fault_type},
            )
            if resp.status_code == 200:
                return redact_secrets(resp.json())
            return {"status": "error", "http_status": resp.status_code}
    except Exception as exc:
        return {"status": "unreachable", "error": str(exc)}


async def reset_live_faults(base_url: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    url = (base_url or settings.vulnerable_app_url).rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.post(f"{url}/_fault/reset")
            if resp.status_code == 200:
                return redact_secrets(resp.json())
    except Exception as exc:
        return {"status": "unreachable", "error": str(exc)}
    return {"status": "unreachable"}
