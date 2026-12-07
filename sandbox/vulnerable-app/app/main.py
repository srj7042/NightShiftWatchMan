"""Vulnerable Orders API — deliberately contains realistic SRE incident bugs."""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, Field

from app.db_pool import ConnectionPool, PoolExhaustedError, new_order_id

# Structured JSON logger
logger = logging.getLogger("orders-api")
logger.setLevel(logging.INFO)
_handler = logging.StreamHandler(sys.stdout)
_handler.setFormatter(logging.Formatter("%(message)s"))
if not logger.handlers:
    logger.addHandler(_handler)

# Prometheus metrics
REQUEST_COUNT = Counter(
    "orders_api_requests_total",
    "Total HTTP requests",
    ["method", "path", "status"],
)
ERROR_COUNT = Counter(
    "orders_api_errors_total",
    "Total HTTP 5xx errors",
    ["path", "error_type"],
)
REQUEST_LATENCY = Histogram(
    "orders_api_request_duration_seconds",
    "Request latency in seconds",
    ["path"],
)
ACTIVE_DB_CONNECTIONS = Gauge(
    "orders_api_db_pool_active_connections",
    "Active database connections in pool",
)
CACHE_MEMORY_BYTES = Gauge(
    "orders_api_export_cache_bytes",
    "Approximate bytes held in export cache",
)

app = FastAPI(title="Orders API (Vulnerable Target)", version="1.4.2")

pool = ConnectionPool(max_size=int(os.getenv("DB_POOL_SIZE", "5")))
ORDERS_STORE: dict[str, dict[str, Any]] = {
    "ord-1001": {
        "order_id": "ord-1001",
        "item": "mech-keyboard",
        "quantity": 2,
        "unit_price_cents": 12900,
        "metadata": {"promo": {"discount_pct": 10}},
    },
    "ord-1002": {
        "order_id": "ord-1002",
        "item": "usb-c-hub",
        "quantity": 1,
        "unit_price_cents": 4900,
        "metadata": {},
    },
}

# Unbounded export cache (Bug 3: memory exhaustion)
EXPORT_CACHE: list[dict[str, Any]] = []
FAULT_STATE: dict[str, Any] = {
    "active_fault": None,
    "upstream_latency_ms": 0,
}


def log_event(level: str, event: str, **fields: Any) -> None:
    payload = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "service": "orders-api",
        "level": level,
        "event": event,
        **fields,
    }
    logger.info(json.dumps(payload))


class CheckoutRequest(BaseModel):
    item: str = Field(min_length=1, max_length=64)
    quantity: int = Field(ge=0, le=1000)
    unit_price_cents: int = Field(gt=0, le=1_000_000)
    promo_code: str | None = None


class ExportRequest(BaseModel):
    report_name: str = Field(min_length=1, max_length=64)
    row_count: int = Field(default=5000, ge=1, le=200_000)


class FaultInjectRequest(BaseModel):
    fault_type: str = Field(
        pattern="^(db_pool_exhaustion|api_regression_500|memory_exhaustion|upstream_uncertainty)$"
    )


@app.middleware("http")
async def metrics_and_logging_middleware(request: Request, call_next):
    trace_id = request.headers.get("x-trace-id", uuid.uuid4().hex[:16])
    start = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    except Exception as exc:
        ERROR_COUNT.labels(path=request.url.path, error_type=type(exc).__name__).inc()
        log_event(
            "ERROR",
            "unhandled_exception",
            trace_id=trace_id,
            method=request.method,
            path=request.url.path,
            error_type=type(exc).__name__,
            error_message=str(exc),
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "trace_id": trace_id},
        )
    finally:
        elapsed = time.perf_counter() - start
        REQUEST_COUNT.labels(
            method=request.method, path=request.url.path, status=str(status_code)
        ).inc()
        REQUEST_LATENCY.labels(path=request.url.path).observe(elapsed)
        ACTIVE_DB_CONNECTIONS.set(pool.active_count())
        CACHE_MEMORY_BYTES.set(sum(len(str(x)) for x in EXPORT_CACHE))


@app.get("/health")
def health() -> dict[str, Any]:
    active_conns = pool.active_count()
    cache_bytes = sum(len(str(x)) for x in EXPORT_CACHE)
    status = "healthy"
    if active_conns >= pool.max_size or cache_bytes > 5_000_000:
        status = "degraded"
    return {
        "status": status,
        "service": "orders-api",
        "version": "1.4.2",
        "db_pool_active": active_conns,
        "db_pool_max": pool.max_size,
        "export_cache_entries": len(EXPORT_CACHE),
        "export_cache_bytes": cache_bytes,
        "active_fault": FAULT_STATE["active_fault"],
    }


@app.get("/metrics")
def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/orders/checkout")
def checkout_order(req: CheckoutRequest) -> dict[str, Any]:
    """Create an order.

    DELIBERATE BUG 1 (db_pool_exhaustion):
    Acquires a DB connection but does NOT use try/finally to release it when
    quantity == 0 raises ValueError or when validation fails, leaking connections
    until the pool is exhausted.
    """
    try:
        conn = pool.acquire()
    except PoolExhaustedError as exc:
        ERROR_COUNT.labels(path="/orders/checkout", error_type="PoolExhaustedError").inc()
        log_event("ERROR", "db_pool_exhausted", detail=str(exc))
        raise HTTPException(status_code=503, detail="Database connection pool exhausted") from exc

    if req.quantity <= 0:
        # BUG: connection is leaked here because pool.release(conn) is not in finally!
        log_event("ERROR", "invalid_quantity_leak", conn_id=conn.conn_id, quantity=req.quantity)
        raise HTTPException(status_code=400, detail="Quantity must be greater than zero")

    order_id = new_order_id()
    conn.execute("INSERT INTO orders ...", (order_id, req.item, req.quantity))
    ORDERS_STORE[order_id] = {
        "order_id": order_id,
        "item": req.item,
        "quantity": req.quantity,
        "unit_price_cents": req.unit_price_cents,
        "metadata": {"promo": {"discount_pct": 10}} if req.promo_code else {},
    }
    pool.release(conn)
    return {"order_id": order_id, "status": "created"}


@app.get("/orders/{order_id}/summary")
def get_order_summary(order_id: str) -> dict[str, Any]:
    """Return order pricing summary.

    DELIBERATE BUG 2 (api_regression_500):
    Assumes order['metadata']['promo']['discount_pct'] always exists, causing
    KeyError HTTP 500 for orders without promo metadata.
    """
    order = ORDERS_STORE.get(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # BUG: KeyError when 'promo' is absent in order['metadata']
    discount_pct = order["metadata"]["promo"]["discount_pct"]
    gross = order["quantity"] * order["unit_price_cents"]
    net = int(gross * (100 - discount_pct) / 100)
    return {
        "order_id": order_id,
        "gross_cents": gross,
        "discount_pct": discount_pct,
        "net_cents": net,
    }


@app.post("/reports/export")
def export_report(req: ExportRequest) -> dict[str, Any]:
    """Generate and cache a report.

    DELIBERATE BUG 3 (memory_exhaustion):
    Appends large payloads to unbounded EXPORT_CACHE without max size or eviction.
    """
    payload = {
        "report_name": req.report_name,
        "created_at": time.time(),
        "rows": [{"idx": i, "blob": "x" * 128} for i in range(req.row_count)],
    }
    # BUG: unbounded growth
    EXPORT_CACHE.append(payload)
    total_bytes = sum(len(str(x)) for x in EXPORT_CACHE)
    CACHE_MEMORY_BYTES.set(total_bytes)
    if total_bytes > 5_000_000:
        log_event("WARN", "memory_pressure_high", cache_bytes=total_bytes, entries=len(EXPORT_CACHE))
    return {
        "report_name": req.report_name,
        "cached_entries": len(EXPORT_CACHE),
        "cache_bytes": total_bytes,
    }


@app.get("/shipping/quote")
def shipping_quote(zip_code: str = "94107") -> dict[str, Any]:
    """Fetch shipping quote from external carrier gateway.

    SCENARIO 4 (upstream_uncertainty):
    No local code bug; simulates opaque external upstream 504 timeout.
    """
    if FAULT_STATE["active_fault"] == "upstream_uncertainty":
        ERROR_COUNT.labels(path="/shipping/quote", error_type="UpstreamTimeout").inc()
        log_event(
            "ERROR",
            "upstream_gateway_timeout",
            upstream="carrier-gateway.internal",
            status=504,
            zip_code=zip_code,
        )
        raise HTTPException(status_code=504, detail="Upstream carrier gateway timed out")
    return {"zip_code": zip_code, "carrier": "fastship", "quote_cents": 799}


@app.post("/_fault/inject")
def inject_fault(req: FaultInjectRequest) -> dict[str, Any]:
    """Deterministic fault injection for demo and evaluation."""
    FAULT_STATE["active_fault"] = req.fault_type
    log_event("WARN", "fault_injected", fault_type=req.fault_type)
    if req.fault_type == "db_pool_exhaustion":
        # Exhaust pool by triggering the validation leak path
        for _ in range(pool.max_size):
            try:
                checkout_order(
                    CheckoutRequest(item="fault-probe", quantity=0, unit_price_cents=100)
                )
            except HTTPException:
                pass
    elif req.fault_type == "api_regression_500":
        # Trigger the KeyError path on ord-1002
        try:
            get_order_summary("ord-1002")
        except KeyError as exc:
            ERROR_COUNT.labels(path="/orders/ord-1002/summary", error_type="KeyError").inc()
            log_event("ERROR", "api_regression_triggered", order_id="ord-1002", error=str(exc))
    elif req.fault_type == "memory_exhaustion":
        for i in range(6):
            export_report(ExportRequest(report_name=f"leak-{i}", row_count=8000))
    return {"status": "injected", "fault_type": req.fault_type, "health": health()}


@app.post("/_fault/reset")
def reset_faults() -> dict[str, Any]:
    FAULT_STATE["active_fault"] = None
    pool.reset()
    EXPORT_CACHE.clear()
    ACTIVE_DB_CONNECTIONS.set(0)
    CACHE_MEMORY_BYTES.set(0)
    log_event("INFO", "faults_reset")
    return {"status": "reset", "health": health()}
