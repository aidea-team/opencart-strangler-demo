# Plan — Block 7: a minimal lifecycle back office for the BC fleet

## Goal

A modern BC is not just a contract and a database; it is also *operable*. Give the Warehouse BC (and any peer) a single shared back office: a small web console that shows each service's lifecycle at a glance, health status, version, deploy date, uptime, memory, request and error throughput, and the last stack traces. The standard is **one** console; every BC exposes its lifecycle the same way and shows up automatically. Add a second, mocked BC so the fleet view is real: two services side by side, one healthy, one degraded.

The teaching point is the split from Block 4's dashboard. The **dashboard** (`:8050`) answers *is the strangler behaving?* (routing %, served_by, stock identity, business telemetry). The **back office** (`:8060`) answers *is the service alive and healthy?* (lifecycle/operational telemetry). Different audience, different question, deliberately no business data.

## Context

- Blocks 1-6 leave a working BC: skeleton, own DB, the wrapper seam, the routing dashboard, the application code, the double-write and identity check. Nothing here changes that surface; the back office is additive and read-only against the services (not the databases).
- "Modern BC component" is the pitch: lifecycle observability is table stakes for running a fleet of contexts, and it should be a *standard*, not re-invented per service. The single console with a registry is that standard made concrete.
- The mock BC carries no logic; it implements only the lifecycle standard, so it stands in for "the next BC the platform team onboards".

## Decisions (fixed, do not revisit)

- **The standard is one endpoint: `GET /_introspect`**, identical shape across all BCs: `{service, version, status, deployed_at, uptime_seconds, requests_total, errors_total, ram_mb, recent_errors[]}`. Operational only, no stock/price/article data ever leaks in (a test enforces this).
- **Status is derived, not stored**: `ok` with no errors, `degraded` with a few, `down` once they pile up. A service the back office cannot reach at all is reported `down` by the back office itself, so one dead BC never blanks the console.
- **Two new containers, plus a tiny change to the BC**: `back-office` (FastAPI on `:8060`, the console) and `mock-bc` (the degraded peer `bc-pricing`, on `:8001`). The BC gains a request/error-counting middleware and the `/_introspect` route; the contract routes are untouched.
- **The registry is a plain list of URLs** (`BC_REGISTRY` env, comma-separated). The back office is generic: it reads the standard from each URL and renders whatever comes back. A new BC joins by being added to the registry and exposing the standard, no code change in the console.
- **The console is self-contained**: server-rendered HTML + a JSON poll endpoint (`GET /api/services`), inline-SVG sparklines, no external asset or chart CDN (works offline in class). Matches the dashboard's dark operator-console look.
- **Memory is real**: `ram_mb` reads the process RSS from `/proc/self/status` in the container. `deployed_at` comes from a `DEPLOYED_AT` env stamp (falls back to process start).

## Steps

1. **`bc-warehouse/app/introspection.py`** — the lifecycle module: an HTTP middleware counting requests/errors and capturing the last 5 stack traces, an RSS reader, and `snapshot(service, version)` building the standard payload.
2. **`bc-warehouse/app/main.py`** — wire the middleware and add `GET /_introspect`. Contract routes unchanged.
3. **`mock-bc/`** — a standalone FastAPI (`bc-pricing`) exposing the same `/_introspect`, deliberately `degraded`: a non-zero error count and a recent `KeyError` stack trace, numbers that drift a little each poll so the sparkline moves.
4. **`back-office/`** — `app/registry.py` (parse `BC_REGISTRY`, poll each `/_introspect`, report unreachable as `down`) and `app/main.py` (`GET /api/services` with a per-service requests history for the sparkline, and `GET /` the console: one card per BC with the health badge, metrics, sparkline, and expandable stack traces).
5. **`docker-compose.yml`** — add `mock-bc` (`8001:8000`) and `back-office` (`8060:8060`, `BC_REGISTRY=http://bc-warehouse:8000,http://mock-bc:8000`); stamp `DEPLOYED_AT` on `bc-warehouse`.
6. **Tests** — `bc-warehouse/tests/test_introspection.py` (standard shape, no business data, requests counted); `back-office/tests/` (registry parsing, dead-BC → down, console renders the fleet, history accumulates).

## Verification

```bash
docker compose up -d --build bc-warehouse mock-bc back-office

# the standard, on each BC
curl -s localhost:8000/_introspect    # bc-warehouse: status ok, real ram_mb, deployed_at stamp
curl -s localhost:8001/_introspect    # bc-pricing: status degraded, errors_total>0, a KeyError trace

# the fleet, on one console
curl -s localhost:8060/api/services   # both services; bc-warehouse ok, bc-pricing degraded; history grows per poll
open localhost:8060                    # two cards, health badges, sparklines, expandable stack traces

# a BC going dark does not blank the console (down is first-class)
docker compose stop mock-bc && curl -s localhost:8060/api/services   # bc-pricing -> status "down", bc-warehouse still rendered
docker compose start mock-bc

# tests
(cd bc-warehouse && python -m pytest -q)   # 46 passed
(cd back-office  && python -m pytest -q)    # 7 passed
```
