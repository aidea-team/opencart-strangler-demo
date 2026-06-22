"""A mock peer BC for the back office demo.

This is not a real service: it implements only the lifecycle introspection
standard (GET /_introspect) the same way bc-warehouse does, so the back office
renders *two* services on one console and the "single standard, many BCs" point
lands. It deliberately plays the degraded card - a non-zero error count and a
recent stack trace - to contrast with the healthy Warehouse next to it.
"""
import time
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI

SERVICE = "bc-pricing"
VERSION = "1.4.1"
DEPLOYED_AT = (datetime.now(timezone.utc) - timedelta(days=12, hours=3)).isoformat(timespec="seconds")
_START = time.monotonic()
_polls = 0

SAMPLE_TRACE = (
    "Traceback (most recent call last):\n"
    '  File "/app/app/routers/prices.py", line 54, in get_price\n'
    "    rule = self._rules[currency]\n"
    "           ~~~~~~~~~~~~^^^^^^^^^^\n"
    "KeyError: 'GBP'"
)

app = FastAPI(title="Mock Pricing BC", version=VERSION)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": SERVICE, "version": VERSION}


@app.get("/_introspect")
def introspect() -> dict:
    global _polls
    _polls += 1
    now = datetime.now(timezone.utc)
    return {
        "service": SERVICE,
        "version": VERSION,
        "status": "degraded",
        "deployed_at": DEPLOYED_AT,
        # ~12 days, plus this process's own uptime so it ticks during the demo.
        "uptime_seconds": int(time.monotonic() - _START) + 1_036_800,
        # A little life in the numbers so the back office sparkline moves.
        "requests_total": 4200 + _polls * 7,
        "errors_total": 23,
        "ram_mb": 142.0 + (_polls % 5) * 3.5,
        "recent_errors": [
            {
                "at": (now - timedelta(minutes=2)).isoformat(timespec="seconds"),
                "path": "/prices/42?currency=GBP",
                "type": "KeyError",
                "trace": SAMPLE_TRACE,
            },
            {
                "at": (now - timedelta(minutes=9)).isoformat(timespec="seconds"),
                "path": "/prices/17?currency=GBP",
                "type": "KeyError",
                "trace": SAMPLE_TRACE,
            },
        ],
    }
