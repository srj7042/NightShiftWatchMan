"""Regression tests for deliberate bugs in orders-api."""

from fastapi.testclient import TestClient

from app.main import EXPORT_CACHE, app, pool, reset_faults


def setup_function() -> None:
    reset_faults()


def test_db_pool_exhaustion_regression() -> None:
    """Bug 1: invalid quantity must release DB connection."""
    client = TestClient(app)
    for _ in range(pool.max_size + 2):
        resp = client.post(
            "/orders/checkout",
            json={"item": "laptop-stand", "quantity": 0, "unit_price_cents": 3500},
        )
        assert resp.status_code == 400
    assert pool.active_count() == 0


def test_api_regression_500_regression() -> None:
    """Bug 2: orders without promo metadata must return 200 with 0% discount."""
    client = TestClient(app, raise_server_exceptions=False)
    resp = client.get("/orders/ord-1002/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert data["discount_pct"] == 0
    assert data["net_cents"] == 4900


def test_memory_exhaustion_regression() -> None:
    """Bug 3: export cache must not grow without bound."""
    client = TestClient(app)
    for i in range(10):
        resp = client.post("/reports/export", json={"report_name": f"r-{i}", "row_count": 5000})
        assert resp.status_code == 200
    assert len(EXPORT_CACHE) <= 3
