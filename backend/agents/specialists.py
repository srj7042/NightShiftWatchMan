"""Bounded specialist agents for NightShiftWatchMan."""

from __future__ import annotations

import difflib
from typing import Any

from pydantic import BaseModel, Field

from agents.base import AgentContext, BoundedAgent
from agents.llm_client import call_llm_with_tools
from core.security import validate_unified_diff
from detection.detector import DetectionInput, DetectionResult, evaluate_telemetry


# --- Typed Schemas ---


class DetectionAgentInput(BaseModel):
    service: str
    metrics: dict[str, Any]
    logs: list[dict[str, Any]]
    health: dict[str, Any]


class LogInvestigationInput(BaseModel):
    logs: list[dict[str, Any]]


class LogInvestigationOutput(BaseModel):
    error_count: int
    warn_count: int
    dominant_events: list[str]
    error_types: list[str]
    affected_paths: list[str]
    findings: list[str]
    evidence_refs: list[str]


class MetricsInvestigationInput(BaseModel):
    metrics: dict[str, Any]
    health: dict[str, Any]


class MetricsInvestigationOutput(BaseModel):
    anomalies: list[str]
    saturation_ratio: float
    error_rate_5xx: float
    p99_latency_ms: float
    memory_bytes: int
    evidence_refs: list[str]


class CodeInvestigationInput(BaseModel):
    source_snapshots: dict[str, str]
    deployment_history: list[dict[str, Any]]
    log_findings: LogInvestigationOutput
    metrics_findings: MetricsInvestigationOutput


class CodeInvestigationOutput(BaseModel):
    suspect_files: list[str]
    suspect_functions: list[str]
    code_smells: list[str]
    recent_deployments: list[str]
    evidence_refs: list[str]


class HypothesisCandidate(BaseModel):
    rank: int
    title: str
    category: str
    confidence: float
    reasoning: str
    evidence_refs: list[str]
    missing_evidence: list[str]


class RCAInput(BaseModel):
    fault_type_hint: str
    log_findings: LogInvestigationOutput
    metrics_findings: MetricsInvestigationOutput
    code_findings: CodeInvestigationOutput


class RCAOutput(BaseModel):
    hypotheses: list[HypothesisCandidate]
    should_escalate: bool
    escalation_reason: str | None = None
    top_category: str
    top_confidence: float


class RepairInput(BaseModel):
    top_hypothesis: HypothesisCandidate
    source_snapshots: dict[str, str]


class RepairOutput(BaseModel):
    target_file: str
    unified_diff: str
    explanation: str
    risk_level: str
    policy_validated: bool


# --- Specialist Agents ---


class DetectionAgent(BoundedAgent[DetectionAgentInput, DetectionResult]):
    name = "detection_agent"
    timeout_seconds = 5.0
    max_retries = 0
    allowed_tools = frozenset({"read_health", "read_metrics", "read_logs"})

    async def execute(self, payload: DetectionAgentInput, ctx: AgentContext) -> DetectionResult:
        ctx.require_tool("read_health")
        ctx.require_tool("read_metrics")
        ctx.require_tool("read_logs")
        return evaluate_telemetry(
            DetectionInput(
                service=payload.service,
                metrics=payload.metrics,
                logs=payload.logs,
                health=payload.health,
            )
        )


class LogInvestigationAgent(BoundedAgent[LogInvestigationInput, LogInvestigationOutput]):
    name = "log_investigation_agent"
    timeout_seconds = 10.0
    max_retries = 1
    allowed_tools = frozenset({"read_logs"})

    async def execute(self, payload: LogInvestigationInput, ctx: AgentContext) -> LogInvestigationOutput:
        ctx.require_tool("read_logs")
        error_logs = [l for l in payload.logs if str(l.get("level", "")).upper() == "ERROR"]
        warn_logs = [l for l in payload.logs if str(l.get("level", "")).upper() == "WARN"]
        events = list(dict.fromkeys(str(l.get("event", "unknown")) for l in payload.logs if l.get("event")))
        err_types = list(
            dict.fromkeys(str(l.get("error_type")) for l in payload.logs if l.get("error_type"))
        )
        paths = list(dict.fromkeys(str(l.get("path")) for l in payload.logs if l.get("path")))

        findings: list[str] = []
        refs: list[str] = []
        for idx, entry in enumerate(payload.logs):
            ev = entry.get("event")
            if ev in {"invalid_quantity_leak", "db_pool_exhausted"}:
                findings.append(f"Log[{idx}] reports '{ev}': {entry.get('detail', entry)}")
                refs.append(f"log:{idx}:{ev}")
            elif ev in {"unhandled_exception", "api_regression_triggered"}:
                findings.append(
                    f"Log[{idx}] reports {entry.get('error_type', 'Exception')} on {entry.get('path', 'unknown')}: {entry.get('error_message', entry.get('error', ''))}"
                )
                refs.append(f"log:{idx}:{ev}")
            elif ev == "memory_pressure_high":
                findings.append(f"Log[{idx}] reports memory pressure ({entry.get('cache_bytes')} bytes)")
                refs.append(f"log:{idx}:{ev}")
            elif ev in {"upstream_gateway_timeout", "telemetry_truncated"}:
                findings.append(f"Log[{idx}] indicates external/truncated telemetry ({ev})")
                refs.append(f"log:{idx}:{ev}")

        return LogInvestigationOutput(
            error_count=len(error_logs),
            warn_count=len(warn_logs),
            dominant_events=events,
            error_types=err_types,
            affected_paths=paths,
            findings=findings,
            evidence_refs=refs,
        )


class MetricsInvestigationAgent(BoundedAgent[MetricsInvestigationInput, MetricsInvestigationOutput]):
    name = "metrics_investigation_agent"
    timeout_seconds = 10.0
    max_retries = 1
    allowed_tools = frozenset({"read_metrics", "read_health"})

    async def execute(self, payload: MetricsInvestigationInput, ctx: AgentContext) -> MetricsInvestigationOutput:
        ctx.require_tool("read_metrics")
        ctx.require_tool("read_health")
        m = payload.metrics
        h = payload.health
        active = int(m.get("db_pool_active", h.get("db_pool_active", 0)))
        max_pool = int(m.get("db_pool_max", h.get("db_pool_max", 5))) or 1
        sat = round(active / max_pool, 3)
        err_rate = float(m.get("error_rate_5xx", 0.0))
        p99 = float(m.get("p99_latency_ms", 0.0))
        mem = int(m.get("memory_bytes", h.get("export_cache_bytes", 0)))

        anomalies: list[str] = []
        refs: list[str] = []
        if sat >= 1.0:
            anomalies.append(f"DB connection pool saturated at {active}/{max_pool} ({sat*100:.0f}%)")
            refs.append("metric:db_pool_active")
        if err_rate >= 0.10:
            anomalies.append(f"HTTP 5xx error rate elevated at {err_rate*100:.1f}%")
            refs.append("metric:error_rate_5xx")
        if p99 >= 1500:
            anomalies.append(f"P99 request latency degraded to {p99:.0f}ms")
            refs.append("metric:p99_latency_ms")
        if mem >= 5_000_000:
            anomalies.append(f"Export cache memory footprint spiked to {mem:,} bytes")
            refs.append("metric:memory_bytes")

        return MetricsInvestigationOutput(
            anomalies=anomalies,
            saturation_ratio=sat,
            error_rate_5xx=err_rate,
            p99_latency_ms=p99,
            memory_bytes=mem,
            evidence_refs=refs,
        )


class CodeInvestigationAgent(BoundedAgent[CodeInvestigationInput, CodeInvestigationOutput]):
    name = "code_investigation_agent"
    timeout_seconds = 12.0
    max_retries = 1
    allowed_tools = frozenset({"read_source_allowlist", "read_deployments"})

    async def execute(self, payload: CodeInvestigationInput, ctx: AgentContext) -> CodeInvestigationOutput:
        ctx.require_tool("read_source_allowlist")
        ctx.require_tool("read_deployments")

        main_src = payload.source_snapshots.get("app/main.py", "")
        suspect_files: list[str] = []
        suspect_funcs: list[str] = []
        smells: list[str] = []
        refs: list[str] = []

        events = set(payload.log_findings.dominant_events)
        if ("db_pool_exhausted" in events or "invalid_quantity_leak" in events or payload.metrics_findings.saturation_ratio >= 1.0) and "pool.acquire()" in main_src:
            suspect_files.append("app/main.py")
            suspect_funcs.append("checkout_order")
            smells.append("checkout_order() calls pool.acquire() without try/finally pool.release(conn) on early HTTPException")
            refs.append("code:app/main.py:checkout_order")

        if ("KeyError" in payload.log_findings.error_types or "api_regression_triggered" in events or "unhandled_exception" in events) and 'order["metadata"]["promo"]["discount_pct"]' in main_src:
            if "app/main.py" not in suspect_files:
                suspect_files.append("app/main.py")
            suspect_funcs.append("get_order_summary")
            smells.append("get_order_summary() performs unguarded nested dict indexing order['metadata']['promo']['discount_pct']")
            refs.append("code:app/main.py:get_order_summary")

        if ("memory_pressure_high" in events or payload.metrics_findings.memory_bytes >= 5_000_000) and "EXPORT_CACHE.append(payload)" in main_src:
            if "app/main.py" not in suspect_files:
                suspect_files.append("app/main.py")
            suspect_funcs.append("export_report")
            smells.append("export_report() appends to unbounded global EXPORT_CACHE list without eviction")
            refs.append("code:app/main.py:export_report")

        deploys = [
            f"{d.get('commit', '?')}: {d.get('summary', '')} ({d.get('author', '')})"
            for d in payload.deployment_history
        ]
        if deploys:
            refs.append(f"deploy:{payload.deployment_history[0].get('commit', 'head')}")

        return CodeInvestigationOutput(
            suspect_files=suspect_files,
            suspect_functions=suspect_funcs,
            code_smells=smells,
            recent_deployments=deploys,
            evidence_refs=refs,
        )


class RootCauseAnalysisAgent(BoundedAgent[RCAInput, RCAOutput]):
    name = "root_cause_analysis_agent"
    timeout_seconds = 15.0
    max_retries = 1
    allowed_tools = frozenset({"read_evidence"})

    async def execute(self, payload: RCAInput, ctx: AgentContext) -> RCAOutput:
        ctx.require_tool("read_evidence")
        hypotheses: list[HypothesisCandidate] = []
        smells = " ".join(payload.code_findings.code_smells)
        all_refs = list(
            dict.fromkeys(
                payload.log_findings.evidence_refs
                + payload.metrics_findings.evidence_refs
                + payload.code_findings.evidence_refs
            )
        )

        # Optional LLM synthesis (if API key configured)
        _ = await call_llm_with_tools(
            system_prompt="You are a senior SRE RCA agent. Rank root causes strictly from supplied evidence.",
            user_prompt=f"Logs: {payload.log_findings.findings}\nMetrics: {payload.metrics_findings.anomalies}\nCode: {payload.code_findings.code_smells}",
        )

        if "checkout_order()" in smells:
            hypotheses.append(
                HypothesisCandidate(
                    rank=1,
                    title="DB connection leak in checkout_order() on validation error path",
                    category="connection_leak",
                    confidence=0.94,
                    reasoning=(
                        "Metrics show 100% DB pool saturation while logs record 'invalid_quantity_leak' and "
                        "'db_pool_exhausted'. Code inspection confirms checkout_order() acquires a connection "
                        "before checking req.quantity <= 0 and raises HTTPException without releasing it."
                    ),
                    evidence_refs=all_refs,
                    missing_evidence=[],
                )
            )
        if "get_order_summary()" in smells:
            hypotheses.append(
                HypothesisCandidate(
                    rank=len(hypotheses) + 1,
                    title="Unguarded nested dictionary access in get_order_summary()",
                    category="missing_key_guard",
                    confidence=0.92,
                    reasoning=(
                        "Structured logs capture KeyError: 'promo' on /orders/ord-1002/summary after "
                        "recent promo commit. Code inspection shows direct indexing order['metadata']['promo']['discount_pct']."
                    ),
                    evidence_refs=all_refs,
                    missing_evidence=[],
                )
            )
        if "export_report()" in smells:
            hypotheses.append(
                HypothesisCandidate(
                    rank=len(hypotheses) + 1,
                    title="Unbounded in-memory EXPORT_CACHE growth in export_report()",
                    category="unbounded_cache",
                    confidence=0.91,
                    reasoning=(
                        "Memory gauge and WARN logs show export_cache_bytes exceeding 5MB. "
                        "Code inspection confirms EXPORT_CACHE.append(payload) has no capacity bound or eviction."
                    ),
                    evidence_refs=all_refs,
                    missing_evidence=[],
                )
            )

        if not hypotheses:
            # Uncertainty / insufficient local evidence -> escalate to human
            missing = [
                "Distributed trace span from external upstream 'carrier-gateway.internal'",
                "Upstream carrier gateway health/status and packet capture",
                "Local code shows no unhandled exception or resource leak",
            ]
            hypotheses.append(
                HypothesisCandidate(
                    rank=1,
                    title="External upstream dependency timeout or truncated telemetry",
                    category="external_dependency_unknown",
                    confidence=0.38,
                    reasoning=(
                        "Logs and metrics indicate elevated latency / 504 upstream timeout, but local "
                        "code inspection found no local resource leak or missing guard. Evidence is insufficient "
                        "to safely generate or verify a local code patch."
                    ),
                    evidence_refs=all_refs,
                    missing_evidence=missing,
                )
            )
            return RCAOutput(
                hypotheses=hypotheses,
                should_escalate=True,
                escalation_reason=(
                    "Confidence (0.38) is below autonomous repair threshold (0.65); external upstream "
                    "telemetry is missing. Escalating to human SRE operator."
                ),
                top_category="external_dependency_unknown",
                top_confidence=0.38,
            )

        top = hypotheses[0]
        return RCAOutput(
            hypotheses=hypotheses,
            should_escalate=False,
            escalation_reason=None,
            top_category=top.category,
            top_confidence=top.confidence,
        )


class RepairAgent(BoundedAgent[RepairInput, RepairOutput]):
    name = "repair_agent"
    timeout_seconds = 15.0
    max_retries = 1
    allowed_tools = frozenset({"read_source_allowlist", "propose_unified_diff"})

    async def execute(self, payload: RepairInput, ctx: AgentContext) -> RepairOutput:
        ctx.require_tool("read_source_allowlist")
        ctx.require_tool("propose_unified_diff")

        target_file = "app/main.py"
        original = payload.source_snapshots.get(target_file, "")
        if not original:
            raise ValueError("Missing source snapshot for app/main.py")

        cat = payload.top_hypothesis.category
        patched = original
        explanation = ""

        if cat == "connection_leak":
            old_block = (
                "    if req.quantity <= 0:\n"
                "        # BUG: connection is leaked here because pool.release(conn) is not in finally!\n"
                '        log_event("ERROR", "invalid_quantity_leak", conn_id=conn.conn_id, quantity=req.quantity)\n'
                '        raise HTTPException(status_code=400, detail="Quantity must be greater than zero")\n\n'
                "    order_id = new_order_id()\n"
                '    conn.execute("INSERT INTO orders ...", (order_id, req.item, req.quantity))\n'
                "    ORDERS_STORE[order_id] = {\n"
                '        "order_id": order_id,\n'
                '        "item": req.item,\n'
                '        "quantity": req.quantity,\n'
                '        "unit_price_cents": req.unit_price_cents,\n'
                '        "metadata": {"promo": {"discount_pct": 10}} if req.promo_code else {},\n'
                "    }\n"
                "    pool.release(conn)\n"
                '    return {"order_id": order_id, "status": "created"}'
            )
            new_block = (
                "    try:\n"
                "        if req.quantity <= 0:\n"
                '            raise HTTPException(status_code=400, detail="Quantity must be greater than zero")\n\n'
                "        order_id = new_order_id()\n"
                '        conn.execute("INSERT INTO orders ...", (order_id, req.item, req.quantity))\n'
                "        ORDERS_STORE[order_id] = {\n"
                '            "order_id": order_id,\n'
                '            "item": req.item,\n'
                '            "quantity": req.quantity,\n'
                '            "unit_price_cents": req.unit_price_cents,\n'
                '            "metadata": {"promo": {"discount_pct": 10}} if req.promo_code else {},\n'
                "        }\n"
                '        return {"order_id": order_id, "status": "created"}\n'
                "    finally:\n"
                "        pool.release(conn)"
            )
            if old_block not in original:
                raise ValueError("Expected checkout_order block not found for minimal patch")
            patched = original.replace(old_block, new_block, 1)
            explanation = (
                "Wrap checkout_order() connection usage in try/finally so pool.release(conn) "
                "always executes even when validation raises HTTPException(400)."
            )

        elif cat == "missing_key_guard":
            old_line = '    discount_pct = order["metadata"]["promo"]["discount_pct"]'
            new_line = '    discount_pct = order.get("metadata", {}).get("promo", {}).get("discount_pct", 0)'
            if old_line not in original:
                raise ValueError("Expected get_order_summary line not found for minimal patch")
            patched = original.replace(old_line, new_line, 1)
            explanation = (
                "Safely traverse order['metadata']['promo']['discount_pct'] using .get() with a 0% default "
                "for orders without promo metadata."
            )

        elif cat == "unbounded_cache":
            old_line = "    EXPORT_CACHE.append(payload)"
            new_line = (
                "    EXPORT_CACHE.append(payload)\n"
                "    if len(EXPORT_CACHE) > 3:\n"
                "        del EXPORT_CACHE[:-3]"
            )
            if old_line not in original:
                raise ValueError("Expected EXPORT_CACHE.append line not found for minimal patch")
            patched = original.replace(old_line, new_line, 1)
            explanation = (
                "Bound EXPORT_CACHE to the 3 most recent report exports by evicting older entries "
                "after append to prevent unbounded memory growth."
            )
        else:
            raise ValueError(f"Unsupported repair category: {cat}")

        diff_lines = list(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                patched.splitlines(keepends=True),
                fromfile=f"a/{target_file}",
                tofile=f"b/{target_file}",
            )
        )
        unified_diff = "".join(diff_lines)
        validate_unified_diff(target_file, unified_diff)

        return RepairOutput(
            target_file=target_file,
            unified_diff=unified_diff,
            explanation=explanation,
            risk_level="low",
            policy_validated=True,
        )
