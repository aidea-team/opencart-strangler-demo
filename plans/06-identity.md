# Plan — Block 6: turn it on — double-write + the identity check

## Goal

The loop is now closed (Blocks 3-5): the monolith routes every stock touchpoint through the wrapper, the BC serves the contract, the double-write hits both stores. Turn the canary on and show the payoff: reads come from the BC, writes land in both databases, and a **light identity check on quantity** proves the two agree. Extend the dashboard with an identity panel — a per-SKU `quantity` comparison, green when in sync, red on drift — and use it to make the principle concrete: *a read canary is only legitimate once the double-write keeps both sides answering the same question with the same value.*

## Context

- Block 5 made the BC serve and the wrapper's BC writes succeed (`bc:ok`). Block 4's dashboard already shows the routing decisions and owns the percentage slider.
- The check is deliberately **light**: compare `oc_product.quantity` (monolith) with `warehouse.articles.quantity` (BC) per article. Not table/row counts — those lie across two different schemas. Not per-write identity checks — that is named as the heavier option and deliberately skipped (keeps the teaching focused).
- Divergence does not appear on its own once double-write works; it must be forced (a direct write to one DB that bypasses the wrapper). That is the demo: show the panel go red, then realign through the front door.

## Decisions (fixed, do not revisit)

- **No new container** — extend the existing `warehouse-dashboard`. It gains a read-only connection to `warehouse-db` (the BC's DB) alongside the monolith one it already has.
- **Identity = base `quantity` per article id**, joined `oc_product.product_id` = `warehouse.articles.id`. Response: `{total, in_sync, drifted: [{article_id, sku, monolith, bc}]}`. Variants are out of the light check (named, not built).
- **Per-line quantity, frozen at event time** — the value must reflect the moment the line was logged, not the live DB, otherwise every poll rewrites the historical lines to the current value and a decrement reads as "938 → 938". So the **wrapper** records the quantity into each log line as it happens: a **read** carries `qty` (the value it served, its side only); a **write** carries `monolith_qty` (read back after the legacy write) and `bc_qty` (from the BC response) — the post-write value on both sides. The wrapper grows a `monolithQuantity()` helper for the read-back. The dashboard just displays what each line carries and never recomputes it.
- **The dashboard columns**: a read shows its served quantity in the monolith-or-bc column it came from; a write shows both columns, green when they agree, red on drift. `GET /api/log` returns the raw frozen lines (no live enrichment).
- **The summary badge**: the live global glance (green "N/total in sync" / red "M drifted") from `GET /api/identity`, above the log — this one is *meant* to be current, since data-level identity is a now-property.

## Steps

1. **`docker-compose.yml`** — add `WAREHOUSE_DB_*` env and `depends_on: warehouse-db` to the `warehouse-dashboard` service.
2. **`system/library/warehouse.php`** — freeze the quantity into each log line: reads add `qty` (served value); `doubleWrite` captures `bc_qty` (from the BC response) and `monolith_qty` (a `monolithQuantity()` read-back after the legacy write).
3. **`dashboard/app.py`** — a warehouse-db connection helper; `GET /api/identity` (join both DBs on id, compare quantity) for the summary badge; `GET /api/log` returns the raw frozen lines (no recompute); the two quantity columns render `qty` (reads) / `monolith_qty`+`bc_qty` (writes), and the summary badge, polled.

## Verification

```bash
docker compose up -d --build warehouse-dashboard
curl -s http://localhost:8050/api/identity        # {"total":19,"in_sync":19,"drifted":[]} — aligned after migration

# per-line: browse a product, then each log line carries the item's quantity in both DBs
curl -s "http://localhost/index.php?route=product/product&product_id=42&language=en-gb" -o /dev/null
curl -s http://localhost:8050/api/log | python3 -c 'import sys,json;[print(l) for l in json.load(sys.stdin)["lines"][-1:]]'
#   → {... "article_id":42, "monolith_qty":990, "bc_qty":990}

# double-write keeps them in sync: a front-door write hits both DBs
curl -s -X PUT http://localhost:8000/articles/42/quantity -H 'Content-Type: application/json' -d '{"quantity":555}' >/dev/null
#   (in the lesson this is an admin edit; here a direct BC write stands in for the demo)

# deliberate divergence: write ONLY the BC's DB, bypassing the wrapper -> the panel goes red
docker compose exec -T warehouse-db mysql -uroot -pwarehouse warehouse -e "UPDATE articles SET quantity=1 WHERE id=42"
curl -s http://localhost:8050/api/identity        # drifted: [{"article_id":42,"sku":"PROD-42","monolith":...,"bc":1}]

# realign through the front door (a write that double-writes both)
curl -s -X PUT http://localhost:8000/articles/42/quantity -H 'Content-Type: application/json' -d '{"quantity":990}' >/dev/null
docker compose exec -T mysql mysql -uroot -popencart opencart -e "UPDATE oc_product SET quantity=990 WHERE product_id=42"
curl -s http://localhost:8050/api/identity        # back in sync
```
