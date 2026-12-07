"""Incident detection engine evaluating health, metrics, and structured logs."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class DetectionInput(BaseModel):
    service: str = "orders-api"
    metrics: dict[str, Any] = Field(default_factory=dict)
    logs: list[dict[str, Any]] = Field(default_factory=list)
    health: dict[str, Any] = Field(default_factory=dict)


class DetectionResult(BaseModel):
    is_incident: bool
    severity: str
    fault_type: str
    title: str
    signals: list[str]


def evaluate_telemetry(data: DetectionInput) -> DetectionResult:
    """Detect anomalies using explicit, deterministic SRE thresholds."""
    signals: list[str] = []
    error_rate = float(data.metrics.get("error_rate_5xx", 0.0))
    p99_ms = float(data.metrics.get("p99_latency_ms", 0.0))
    db_active = int(data.metrics.get("db_pool_active", data.health.get("db_pool_active", 0)))
    db_max = int(data.metrics.get("db_pool_max", data.health.get("db_pool_max", 5)))
    mem_bytes = int(data.metrics.get("memory_bytes", data.health.get("export_cache_bytes", 0)))

    error_logs = [log for log in data.logs if str(log.get("level", "")).upper() == "ERROR"]
    warn_logs = [log for log in data.logs if str(log.get("level", "")).upper() == "WARN"]

    if db_max > 0 and db_active >= db_max:
        signals.append(f"db_pool_saturated:{db_active}/{db_max}")
    if error_rate >= 0.15:
        signals.append(f"high_5xx_rate:{error_rate:.2f}")
    elif error_rate >= 0.05:
        signals.append(f"elevated_5xx_rate:{error_rate:.2f}")
    if mem_bytes >= 5_000_000:
        signals.append(f"memory_pressure_bytes:{mem_bytes}")
    if p99_ms >= 1500:
        signals.append(f"high_p99_latency_ms:{p99_ms:.0f}")
    if error_logs:
        signals.append(f"error_log_count:{len(error_logs)}")
    if any(log.get("event") == "telemetry_truncated" for log in warn_logs):
        signals.append("telemetry_truncated_warning")

    if not signals:
        return DetectionResult(
            is_incident=False,
            severity="low",
            fault_type="healthy",
            title=f"{data.service}: nominal telemetry",
            signals=[],
        )

    # Classify primary fault signal and severity
    events = {str(log.get("event", "")) for log in data.logs}
    if "db_pool_exhausted" in events or "invalid_quantity_leak" in events or (db_max > 0 and db_active >= db_max):
        return DetectionResult(
            is_incident=True,
            severity="critical",
            fault_type="db_pool_exhaustion",
            title=f"{data.service}: Database Connection Pool Exhaustion",
            signals=signals,
        )
    if "memory_pressure_high" in events or mem_bytes >= 5_000_000:
        return DetectionResult(
            is_incident=True,
            severity="high",
            fault_type="memory_exhaustion",
            title=f"{data.service}: Unbounded Cache Memory Exhaustion",
            signals=signals,
        )
    if "upstream_gateway_timeout" in events or "telemetry_truncated" in events:
        return DetectionResult(
            is_incident=True,
            severity="medium",
            fault_type="upstream_uncertainty",
            title=f"{data.service}: Upstream / Ambiguous Failure (Needs Investigation)",
            signals=signals,
        )
    if error_rate >= 0.10 or error_logs:
        return DetectionResult(
            is_incident=True,
            severity="high",
            fault_type="api_regression_500",
            title=f"{data.service}: API HTTP 500 Regression",
            signals=signals,
        )

    return DetectionResult(
        is_incident=True,
        severity="medium",
        fault_type="unknown",
        title=f"{data.service}: Anomalous Service Degradation",
        signals=signals,
    )
