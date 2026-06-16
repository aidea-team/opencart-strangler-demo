# Plan — Block 4: the routing dashboard (logging + the deliberate failure)

## Goal

Give the wrapper's two invisible artifacts — the JSON log and the `oc_setting` percentage — a face. A small pre-built dashboard shows every routing decision in real time and exposes the canary percentage as a slider. With it, the class watches reads and writes flow through the seam, then drives the **deliberate failure**: push the read percentage up while the BC has no implementation, and watch the product pages break; bring it back to 0.

## Context

- Block 3 wired the `Warehouse` wrapper into every stock touchpoint. It logs one JSON line per invocation to `system/storage/logs/warehouse.log` and reads its routing percentage from `oc_setting.warehouse_read_pct` (default 0).
- The BC has no application code yet (Block 5), so any read routed to it, or any write attempted against it, **fails**. The dashboard makes that failure legible — and motivates Block 5. The same dashboard is reused in Block 6, where the failures turn green.
- OpenCart caches the product page, so a percentage change is not visible until the cache is cleared. The dashboard clears it on every change, so the slider "just works" in the demo.

## Decisions (fixed, do not revisit)

- **A separate small container, `warehouse-dashboard`** (Python + FastAPI, port **8050**), pitched as an operator's view of the migration. No business logic — it only renders the wrapper's own telemetry and owns the knob.
- It reads `warehouse.log` via a **read-only** mount of the opencart logs dir; it reads/writes the percentage directly in `oc_setting` (monolith MySQL); on every percentage change it **flushes the opencart cache** (a read-write mount of the cache dir) so the new routing is visible on the next page view.
- **The page**: a 0-100 slider bound to the percentage, and a live, color-coded, auto-refreshing view of the last ~100 log lines — reads (monolith vs bc) and writes (monolith/bc, ok/fail) distinguishable at a glance. Polling, no websockets (keep it trivial and robust for 30 machines).
- Read-only on business data: the dashboard never touches `oc_product` or the BC's tables, only the wrapper's log and the one setting.

## Steps

1. **`dashboard/app.py`** — FastAPI: `GET /` (the page, HTML+JS inline), `GET /api/log` (last N parsed JSON lines), `GET /api/pct` and `PUT /api/pct` (read/write `oc_setting.warehouse_read_pct`, then flush the opencart cache).
2. **`dashboard/requirements.txt`**, **`dashboard/Dockerfile`** (python:3.12-slim, uvicorn on 8050).
3. **`docker-compose.yml`** — add the `warehouse-dashboard` service: port `8050:8050`, `MONOLITH_DB_*` env, `WAREHOUSE_LOG=/logs/warehouse.log`, `OC_CACHE_DIR=/cache`, mounts `./upload/system/storage/logs:/logs:ro` and `./upload/system/storage/cache:/cache`, `depends_on: [mysql]`.

## Verification

```bash
docker compose up -d --build warehouse-dashboard
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8050/            # 200 — the page
curl -s http://localhost:8050/api/pct                                       # {"pct":0}

# browse a product page, then watch the log view fill with monolith reads
curl -s "http://localhost/index.php?route=product/product&product_id=42&language=en-gb" -o /dev/null
curl -s http://localhost:8050/api/log | head -c 400                         # recent read lines

# the slider drives the deliberate failure (BC unimplemented): push to 100, the cache is flushed
curl -s -X PUT http://localhost:8050/api/pct -H 'Content-Type: application/json' -d '{"pct":100}'   # {"pct":100}
curl -s -o /dev/null -w '%{http_code} %{size_download}\n' "http://localhost/index.php?route=product/product&product_id=42&language=en-gb"
#   → small body: OpenCart error page (read routed to a BC that 501s, no fallback)
curl -s -X PUT http://localhost:8050/api/pct -H 'Content-Type: application/json' -d '{"pct":0}'      # back to 0, recovers
```
