"""The lifecycle introspection standard: the BC exposes the fleet-wide shape."""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

LIFECYCLE_KEYS = {
    "service",
    "version",
    "status",
    "deployed_at",
    "uptime_seconds",
    "requests_total",
    "errors_total",
    "ram_mb",
    "recent_errors",
}


def test_introspect_returns_the_lifecycle_standard():
    body = client.get("/_introspect").json()
    assert set(body) == LIFECYCLE_KEYS
    assert body["service"] == "bc-warehouse"
    assert body["status"] in {"ok", "degraded", "down"}
    assert isinstance(body["uptime_seconds"], int)
    assert isinstance(body["recent_errors"], list)


def test_introspect_carries_no_business_data():
    # The standard is operational only: no stock, prices, or article shapes leak
    # in here. That separation is what lets one generic console render every BC.
    body = client.get("/_introspect").json()
    assert "quantity" not in body
    assert "price" not in body
    assert "articles" not in body


def test_requests_are_counted():
    before = client.get("/_introspect").json()["requests_total"]
    client.get("/health")
    after = client.get("/_introspect").json()["requests_total"]
    assert after > before
