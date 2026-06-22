"""The registry is generic: parse URLs, read the standard, survive a dead BC."""
import asyncio

from app import registry


def test_registry_parses_and_trims(monkeypatch):
    monkeypatch.setenv("BC_REGISTRY", "http://a:8000 , http://b:8000/ ,")
    assert registry.registry() == ["http://a:8000", "http://b:8000"]


def test_registry_default(monkeypatch):
    monkeypatch.delenv("BC_REGISTRY", raising=False)
    assert registry.registry() == ["http://bc-warehouse:8000", "http://mock-bc:8000"]


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class _OkClient:
    async def get(self, url, timeout=None):
        return _Resp({"service": "bc-x", "version": "9", "status": "ok"})


class _DeadClient:
    async def get(self, url, timeout=None):
        raise ConnectionError("refused")


def test_fetch_one_tags_url_and_defaults():
    svc = asyncio.run(registry.fetch_one(_OkClient(), "http://bc-x:8000"))
    assert svc["url"] == "http://bc-x:8000"
    assert svc["service"] == "bc-x"
    assert svc["recent_errors"] == []


def test_unreachable_bc_is_reported_down_not_raised():
    svc = asyncio.run(registry.fetch_one(_DeadClient(), "http://bc-warehouse:8000"))
    assert svc["status"] == "down"
    assert svc["service"] == "bc-warehouse"  # name salvaged from the URL
    assert svc["error"] == "ConnectionError"
