"""Isolated sandbox runner for applying patches, running Pytest, and verifying recovery."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from core.config import get_settings
from core.security import redact_secrets, validate_safe_path, validate_unified_diff


class SandboxResult(BaseModel):
    execution_mode: str
    container_id: str | None = None
    exit_code: int
    tests_passed: int
    tests_failed: int
    stdout_redacted: str
    stderr_redacted: str
    duration_ms: int
    pre_health: dict[str, Any]
    post_health: dict[str, Any]
    recovery_verified: bool


def apply_unified_diff_to_text(original: str, unified_diff: str) -> str:
    """Apply a standard unified diff to original text safely in Python."""
    orig_lines = original.splitlines(keepends=True)
    diff_lines = unified_diff.splitlines(keepends=True)
    result: list[str] = []
    orig_idx = 0
    i = 0

    # Skip --- and +++ headers
    while i < len(diff_lines) and (diff_lines[i].startswith("---") or diff_lines[i].startswith("+++")):
        i += 1

    hunk_re = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
    while i < len(diff_lines):
        line = diff_lines[i]
        m = hunk_re.match(line)
        if not m:
            i += 1
            continue
        start_old = int(m.group(1))
        target_idx = max(0, start_old - 1)
        while orig_idx < target_idx and orig_idx < len(orig_lines):
            result.append(orig_lines[orig_idx])
            orig_idx += 1
        i += 1
        while i < len(diff_lines) and not diff_lines[i].startswith("@@"):
            hline = diff_lines[i]
            if hline.startswith(" "):
                result.append(orig_lines[orig_idx] if orig_idx < len(orig_lines) else hline[1:])
                orig_idx += 1
            elif hline.startswith("-"):
                orig_idx += 1
            elif hline.startswith("+"):
                result.append(hline[1:])
            elif hline.startswith("\\"):
                pass
            i += 1

    while orig_idx < len(orig_lines):
        result.append(orig_lines[orig_idx])
        orig_idx += 1

    return "".join(result)


def _docker_sandbox_available(image_name: str) -> bool:
    try:
        proc = subprocess.run(
            ["docker", "image", "inspect", image_name],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def _parse_pytest_counts(output: str) -> tuple[int, int]:
    passed = 0
    failed = 0
    m_pass = re.search(r"(\d+)\s+passed", output)
    m_fail = re.search(r"(\d+)\s+failed", output)
    if m_pass:
        passed = int(m_pass.group(1))
    if m_fail:
        failed = int(m_fail.group(1))
    return passed, failed


def _measure_post_patch_health(workspace: Path, fault_type: str) -> dict[str, Any]:
    """Run a quick in-process health check against the patched app in the temporary workspace."""
    script = (
        "import json; from fastapi.testclient import TestClient; "
        "from app.main import app, reset_faults; reset_faults(); "
        "c = TestClient(app); "
        f"c.post('/_fault/inject', json={{'fault_type': {fault_type!r}}}); "
        "h = c.get('/health').json(); "
        "print(json.dumps(h))"
    )
    if fault_type not in {
        "db_pool_exhaustion",
        "api_regression_500",
        "memory_exhaustion",
        "upstream_uncertainty",
    }:
        return {"status": "healthy"}

    try:
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(workspace),
            env={"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(workspace)},
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception as exc:
        return {"status": "error", "detail": str(exc)}
    return {"status": "unknown"}


def run_patch_in_sandbox(
    target_file: str,
    unified_diff: str,
    fault_type: str,
    pre_health: dict[str, Any],
) -> SandboxResult:
    """Apply patch in a temporary workspace and execute Pytest in an isolated sandbox."""
    settings = get_settings()
    validate_unified_diff(target_file, unified_diff)

    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="nightshift-sbx-") as tmpdir:
        workspace = Path(tmpdir) / "app"
        shutil.copytree(settings.vulnerable_app_dir, workspace)

        safe_target = validate_safe_path(workspace, target_file)
        original_text = safe_target.read_text(encoding="utf-8")
        patched_text = apply_unified_diff_to_text(original_text, unified_diff)
        safe_target.write_text(patched_text, encoding="utf-8")

        use_docker = _docker_sandbox_available(settings.sandbox_image)
        container_id: str | None = None

        regression_filter_map = {
            "db_pool_exhaustion": "test_db_pool_exhaustion_regression",
            "api_regression_500": "test_api_regression_500_regression",
            "memory_exhaustion": "test_memory_exhaustion_regression",
        }
        reg_test = regression_filter_map.get(fault_type)
        pytest_targets = ["tests/test_core.py"]
        if reg_test:
            pytest_targets.append(f"tests/test_regressions.py::{reg_test}")

        if use_docker:
            execution_mode = "docker_isolated"
            cmd = [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--read-only",
                "--tmpfs",
                "/tmp:rw,noexec,nosuid,size=64m",
                "--cpus",
                settings.sandbox_cpus,
                "--memory",
                settings.sandbox_memory_limit,
                "--pids-limit",
                "64",
                "-u",
                "10001",
                "-v",
                f"{workspace}:/workspace:ro",
                "-e",
                "PYTHONDONTWRITEBYTECODE=1",
                "-e",
                "HOME=/tmp",
                settings.sandbox_image,
                "-v",
                *pytest_targets,
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=settings.sandbox_timeout_seconds,
                check=False,
            )
            container_id = "ephemeral-docker-run"
        else:
            execution_mode = "process_isolated_fallback"
            # Minimal sanitized environment without host secrets
            clean_env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": tmpdir,
                "TMPDIR": tmpdir,
                "PYTHONPATH": str(workspace),
                "PYTHONDONTWRITEBYTECODE": "1",
            }
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-v",
                    "--tb=short",
                    "-p",
                    "no:cacheprovider",
                    *pytest_targets,
                ],
                cwd=str(workspace),
                env=clean_env,
                capture_output=True,
                text=True,
                timeout=settings.sandbox_timeout_seconds,
                check=False,
            )

        duration_ms = int((time.perf_counter() - start) * 1000)
        stdout = str(redact_secrets(proc.stdout))
        stderr = str(redact_secrets(proc.stderr))
        passed, failed = _parse_pytest_counts(stdout)
        post_health = _measure_post_patch_health(workspace, fault_type)

        recovery_verified = (
            proc.returncode == 0
            and failed == 0
            and passed >= 5
            and post_health.get("status") == "healthy"
        )

        return SandboxResult(
            execution_mode=execution_mode,
            container_id=container_id,
            exit_code=proc.returncode,
            tests_passed=passed,
            tests_failed=failed,
            stdout_redacted=stdout,
            stderr_redacted=stderr,
            duration_ms=duration_ms,
            pre_health=redact_secrets(pre_health),
            post_health=redact_secrets(post_health),
            recovery_verified=recovery_verified,
        )
