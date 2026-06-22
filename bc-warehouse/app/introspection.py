"""The lifecycle introspection standard, BC side.

Every BC in the fleet exposes the same `GET /_introspect` shape so a single
back office can render its lifecycle at a glance. This is *operational*
telemetry only: version, deploy date, uptime, health, throughput, memory,
recent errors. It never carries business data (stock, prices) - that is what
the contract routes and the routing dashboard are for. The split is the point:
the dashboard answers "is the strangler behaving?", the back office answers
"is the service alive and healthy?".
"""
import os
import time
import traceback
from collections import deque
from datetime import datetime, timezone

from starlette.requests import Request

# monotonic for uptime (immune to clock changes); wall clock only for timestamps.
_START = time.monotonic()
_DEPLOYED_AT = os.environ.get("DEPLOYED_AT") or datetime.now(timezone.utc).isoformat(timespec="seconds")

_requests_total = 0
_errors_total = 0
_recent_errors: "deque[dict]" = deque(maxlen=5)


def _ram_mb() -> float:
    """Resident memory of this process in MB. Reads /proc on Linux (the
    container), falls back to getrusage elsewhere, 0.0 if neither works."""
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)  # kB -> MB
    except OSError:
        pass
    try:
        import resource

        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except Exception:
        return 0.0


async def count_requests(request: Request, call_next):
    """HTTP middleware: count every request and capture the trace of any that
    blows up, so the back office can show errors over time and the last stack
    traces without the BC having to log them anywhere."""
    global _requests_total, _errors_total
    _requests_total += 1
    try:
        response = await call_next(request)
    except Exception as exc:  # an unhandled 500 the client would have seen
        _errors_total += 1
        _recent_errors.appendleft(
            {
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "path": request.url.path,
                "type": type(exc).__name__,
                "trace": traceback.format_exc().strip(),
            }
        )
        raise
    if response.status_code >= 500:
        _errors_total += 1
        _recent_errors.appendleft(
            {
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "path": request.url.path,
                "type": f"HTTP {response.status_code}",
                "trace": "",
            }
        )
    return response


def snapshot(service: str, version: str) -> dict:
    """The lifecycle standard payload. Status is derived from the error count:
    ok with none, degraded with a few, down once they pile up (a service that
    cannot be reached at all is reported 'down' by the back office, not here)."""
    status = "ok" if _errors_total == 0 else ("degraded" if _errors_total < 25 else "down")
    return {
        "service": service,
        "version": version,
        "status": status,
        "deployed_at": _DEPLOYED_AT,
        "uptime_seconds": int(time.monotonic() - _START),
        "requests_total": _requests_total,
        "errors_total": _errors_total,
        "ram_mb": _ram_mb(),
        "recent_errors": list(_recent_errors),
    }
