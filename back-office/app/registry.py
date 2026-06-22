"""Service registry and lifecycle polling for the back office.

The registry is a plain list of BC base URLs (BC_REGISTRY env, comma-separated).
The back office is generic: it knows nothing about any BC's business, it only
reads the lifecycle standard (GET /_introspect) from each URL and renders what
comes back. A new BC joins the console by being added to the registry and
exposing the standard - no code change here. An unreachable BC is reported
'down' rather than crashing the page, which is the whole point of a fleet view.
"""
import os

import httpx

DEFAULT_REGISTRY = "http://bc-warehouse:8000,http://mock-bc:8000"


def registry() -> list[str]:
    raw = os.environ.get("BC_REGISTRY", DEFAULT_REGISTRY)
    return [u.strip().rstrip("/") for u in raw.split(",") if u.strip()]


def _name_from_url(url: str) -> str:
    # Fallback label for a BC that never answered (so it has no `service` field):
    # the last URL segment, minus any :port. Real services name themselves.
    last = url.rstrip("/").split("/")[-1] or url
    return last.split(":")[0] or last


async def fetch_one(client: httpx.AsyncClient, url: str) -> dict:
    try:
        resp = await client.get(f"{url}/_introspect", timeout=2.0)
        resp.raise_for_status()
        data = resp.json()
        data["url"] = url
        data.setdefault("status", "ok")
        data.setdefault("recent_errors", [])
        return data
    except Exception as exc:
        # Down is a first-class state: the console must still render the others.
        return {
            "url": url,
            "service": _name_from_url(url),
            "status": "down",
            "error": type(exc).__name__,
            "recent_errors": [],
        }


async def gather(urls: list[str], client: "httpx.AsyncClient | None" = None) -> list[dict]:
    owns = client is None
    client = client or httpx.AsyncClient()
    try:
        return [await fetch_one(client, url) for url in urls]
    finally:
        if owns:
            await client.aclose()
