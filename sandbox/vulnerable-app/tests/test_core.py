"""Core unit and integration tests for orders-api (must always pass)."""

from fastapi.testclient import TestClient

from app.main import app, reset_faults, pool


def setup_function() -> None:
    reset_faults()


def test_health_ok() -> None:
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"


def test_metrics_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert "orders_api_requests_total" in resp.text


def test_checkout_valid_order() -> None:
    client = TestClient(app)
    resp = client.post(
        "/orders/checkout",
        json={"item": "laptop-stand", "quantity": 2, "unit_price_cents": 3500},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "created"
    assert pool.active_count() == 0


def test_order_summary_with_promo() -> None:
    client = TestClient(app)
    resp = client.get("/orders/ord-1001/summary")
    assert resp.status_code == 200
    assert resp.json()["discount_pct"] == 10


def test_shipping_quote_nominal() -> None:
    client = TestClient(app)
    resp = client.get("/shipping/quote?zip_code=94107")
    assert resp.status_code == 200
    assert resp.json()["quote_cents"] == 799
