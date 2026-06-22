"""The console renders the fleet and keeps a sparkline history per service."""
from fastapi.testclient import TestClient

from app import registry
from app.main import app

client = TestClient(app)

FAKE = [
    {"service": "bc-warehouse", "version": "0.2.0", "status": "ok",
     "requests_total": 100, "errors_total": 0, "ram_mb": 70.0, "recent_errors": []},
    {"service": "bc-pricing", "version": "1.4.1", "status": "degraded",
     "requests_total": 4200, "errors_total": 23, "ram_mb": 142.0,
     "recent_errors": [{"at": "2026-06-22T10:00:00", "path": "/prices/42", "type": "KeyError", "trace": "boom"}]},
]


def _patch_gather(monkeypatch, snapshots):
    async def fake_gather(urls, client=None):
        return [dict(s) for s in snapshots]

    monkeypatch.setattr(registry, "gather", fake_gather)


def test_services_endpoint_returns_the_fleet(monkeypatch):
    _patch_gather(monkeypatch, FAKE)
    body = client.get("/api/services").json()
    names = [s["service"] for s in body["services"]]
    assert names == ["bc-warehouse", "bc-pricing"]


def test_history_accumulates_for_the_sparkline(monkeypatch):
    _patch_gather(monkeypatch, FAKE)
    client.get("/api/services")
    body = client.get("/api/services").json()
    wh = next(s for s in body["services"] if s["service"] == "bc-warehouse")
    assert len(wh["history"]) >= 2  # one sample per poll


def test_index_is_self_contained_html():
    html = client.get("/").text
    assert "BC back office" in html
    assert "/api/services" in html  # the page polls itself, no external assets
