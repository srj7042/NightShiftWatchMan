"""Backend integration, security, and state-machine tests for NightShiftWatchMan."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Configure isolated test environment before importing app
os.environ["NIGHTSHIFT_ENV"] = "test"
os.environ["NIGHTSHIFT_ADMIN_USER"] = "sre-tester"
os.environ["NIGHTSHIFT_ADMIN_PASSWORD"] = "TestPassw0rd!2026"
os.environ["NIGHTSHIFT_SESSION_SECRET"] = "test-session-secret-0123456789abcdef"
os.environ["DATABASE_URL"] = "sqlite:///./test_nightshift.db"

from core.security import (
    redact_secrets,
    validate_safe_path,
    validate_unified_diff,
)
from main import app


@pytest.fixture(scope="module", autouse=True)
def cleanup_test_db():
    yield
    db_file = Path("./test_nightshift.db")
    if db_file.exists():
        db_file.unlink()


def _login(client: TestClient) -> str:
    resp = client.post(
        "/api/auth/login",
        json={"username": "sre-tester", "password": "TestPassw0rd!2026"},
    )
    assert resp.status_code == 200
    return resp.json()["csrf_token"]


def test_secrets_redaction() -> None:
    sample = {
        "Authorization": "Bearer super-secret-jwt-token",
        "password": "my-db-password",
        "msg": "Failed with key sk-1234567890abcdef1234567890",
        "dsn": "postgresql://user:secretpass@localhost:5432/db",
    }
    redacted = redact_secrets(sample)
    assert redacted["password"] == "[REDACTED]"
    assert "[REDACTED]" in redacted["Authorization"]
    assert "[REDACTED_KEY]" in redacted["msg"]
    assert "secretpass" not in redacted["dsn"]


def test_path_traversal_and_diff_policy() -> None:
    base = Path("/tmp/safe_dir")
    with pytest.raises(ValueError):
        validate_safe_path(base, "../etc/passwd")
    with pytest.raises(ValueError):
        validate_unified_diff("etc/passwd", "@@ -1 +1 @@\n+bad")
    with pytest.raises(ValueError):
        validate_unified_diff("app/main.py", "@@ -1 +1 @@\n+import subprocess")


def test_auth_and_csrf_enforced() -> None:
    with TestClient(app) as client:
        # Unauthenticated request rejected
        assert client.get("/api/incidents").status_code == 401

        csrf = _login(client)
        # Missing CSRF on POST rejected
        r_no_csrf = client.post(
            "/api/incidents/inject",
            json={"scenario_id": "db_pool_exhaustion_checkout", "use_live_app": False},
        )
        assert r_no_csrf.status_code == 403

        # Valid CSRF succeeds
        r_ok = client.get("/api/overview", headers={"X-CSRF-Token": csrf})
        assert r_ok.status_code == 200


def test_full_end_to_end_incident_and_approval() -> None:
    with TestClient(app) as client:
        csrf = _login(client)
        headers = {"X-CSRF-Token": csrf}

        # 1. Inject DB pool exhaustion incident
        inj = client.post(
            "/api/incidents/inject",
            json={"scenario_id": "db_pool_exhaustion_checkout", "use_live_app": False},
            headers=headers,
        )
        assert inj.status_code == 200
        data = inj.json()
        assert data["state"] == "AWAITING_APPROVAL"
        inc_id = data["incident_id"]

        # 2. Inspect detail: hypotheses, patch, sandbox run, audit trail
        detail = client.get(f"/api/incidents/{inc_id}").json()
        assert len(detail["hypotheses"]) >= 1
        assert detail["hypotheses"][0]["category"] == "connection_leak"
        assert len(detail["patches"]) == 1
        assert detail["patches"][0]["policy_validated"] is True
        assert len(detail["sandbox_runs"]) == 1
        sbx = detail["sandbox_runs"][0]
        assert sbx["exit_code"] == 0
        assert sbx["tests_passed"] >= 5
        assert sbx["recovery_verified"] is True

        # 3. Approve incident
        apr = client.post(
            f"/api/incidents/{inc_id}/approve",
            json={"reason": "Verified sandbox tests and health recovery"},
            headers=headers,
        )
        assert apr.status_code == 200
        assert apr.json()["state"] == "APPROVED"

        # 4. Report generation works
        rep = client.get(f"/api/incidents/{inc_id}/report")
        assert rep.status_code == 200
        assert "NightShiftWatchMan Incident Report" in rep.json()["markdown"]


def test_uncertainty_scenario_escalates_to_human() -> None:
    with TestClient(app) as client:
        csrf = _login(client)
        inj = client.post(
            "/api/incidents/inject",
            json={"scenario_id": "upstream_uncertainty_shipping_504", "use_live_app": False},
            headers={"X-CSRF-Token": csrf},
        )
        assert inj.status_code == 200
        data = inj.json()
        assert data["state"] == "ESCALATED_NEEDS_HUMAN"
        detail = client.get(f"/api/incidents/{data['incident_id']}").json()
        assert len(detail["patches"]) == 0
        assert len(detail["hypotheses"][0]["missing_evidence"]) >= 1


def test_false_positive_healthy_scenario_not_flagged() -> None:
    with TestClient(app) as client:
        csrf = _login(client)
        inj = client.post(
            "/api/incidents/inject",
            json={"scenario_id": "false_positive_healthy_spike", "use_live_app": False},
            headers={"X-CSRF-Token": csrf},
        )
        assert inj.status_code == 200
        assert inj.json()["status"] == "nominal_no_incident"
