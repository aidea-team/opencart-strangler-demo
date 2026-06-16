# Plan — Block 5: the BC's application code (the contract goes live)

## Goal

Make the Warehouse BC actually serve. Wire a SQL adapter for the repository port onto the database the BC owns (Block 2), implement the read contract (`GET /articles/{id}` returns real data instead of 501), and implement the write endpoints the monolith's wrapper already calls (Block 3) so that every `"bc":"fail"` in the dashboard turns `"bc":"ok"`. After this block the canary is real: push the read percentage up and product pages are served by the BC instead of breaking.

## Context

- Block 2 gave the BC its own `warehouse` database, schema, and seeded data. Block 3 wired the monolith's `Warehouse` wrapper into every stock touchpoint; its BC calls 404/501 today because nothing implements them.
- The aggregate (Block 1) already owns the core stock methods: `adjust_stock` (absolute set, base), `decrement_stock(amount, variant_id=None)` (base-only when no variant), `restock(amount)` (base). It does **not** yet have variant-only operations.
- **Why per-counter, not the aggregate's "base+variant together":** the monolith decrements base and option-value stock as **independent** UPDATEs, and the wrapper wraps each separately (`decrement` on the base, `decrementVariant` on the option). So the BC must expose per-counter operations; routing a variant write through the aggregate's combined `decrement_stock(amount, variant_id)` would double-decrement the base. Block 5 therefore completes the aggregate with variant-only methods.

## Decisions (fixed, do not revisit)

- **SQL adapter** `bc-warehouse/adapters/sql.py`: `MySQLArticleRepository` on `warehouse-db` via `aiomysql`, `create_pool_with_retry` (MySQL is slow on first boot), `ensure_schema` (idempotent DDL, same shape as `db/schema.sql`). `find_by_id`/`find_by_sku` rebuild the aggregate with its variants; `save` upserts article + variants in one transaction; `list_all`; `delete`. No dual-write, no legacy mirror — keeping the monolith's DB in step is the PHP wrapper's job now, not the BC's.
- **Application wiring**: `app/dependencies.py` holds a settable repository (`set_article_repository`/`get_article_repository`, 501 until wired). `app/main.py` lifespan builds the pool + `MySQLArticleRepository` when `WAREHOUSE_DB_*` env is present (already on the service), else leaves it unset — so the test suite stays DB-free.
- **Use cases** `bc-warehouse/usecases/stock.py`: thin async functions `(repo, ...) -> Article` — `set_quantity`, `decrement`, `restock`, `set_variant_quantity`, `decrement_variant`, `restock_variant` — each loads the aggregate, calls the domain method, saves, returns it. Testable with an in-memory fake repo, DB-free.
- **Aggregate completion** `domain/article.py`: add variant-only methods `set_variant_quantity(variant_id, new_value)`, `decrement_variant(variant_id, amount)` (oversell guard, no-op when the variant is not `subtract`), `restock_variant(variant_id, amount)`. Base methods unchanged. Variant-only ops are deliberately event-less (the event model is article-level; out of scope here).
- **Endpoints** (the contract Block 3's wrapper targets), all returning the updated `ArticleResponse` (200), 404 on unknown id, 409 on oversell, 422 on a bad body:
  - `GET /articles/{id}` → 200 with the aggregate (was 501)
  - `PUT /articles/{id}/quantity {"quantity":N}` → `set_quantity`
  - `PUT /articles/{id}/variants/{vid}/quantity {"quantity":N}` → `set_variant_quantity`
  - `POST /articles/{id}/decrement {"amount":n}` → `decrement` (base)
  - `POST /articles/{id}/restock {"amount":n}` → `restock` (base)
  - `POST /articles/{id}/variants/{vid}/decrement {"amount":n}` → `decrement_variant`
  - `POST /articles/{id}/variants/{vid}/restock {"amount":n}` → `restock_variant`
- `aiomysql` added to `requirements.txt`.

## Steps

1. `domain/article.py` — add the three variant-only methods.
2. `adapters/__init__.py`, `adapters/sql.py` — the repository adapter.
3. `usecases/__init__.py`, `usecases/stock.py` — the six write use cases.
4. `app/dependencies.py` — settable repository provider (replaces the 501 stub in the router).
5. `app/routers/articles.py` — implement GET (200) + the six write endpoints + request bodies + error mapping; a `_to_response(article)` helper.
6. `app/main.py` — lifespan builds the pool + adapter from `WAREHOUSE_DB_*`, sets the repository, closes on shutdown.
7. `requirements.txt` — add `aiomysql`.
8. Tests — `tests/test_stock_usecases.py` (in-memory fake repo: set/decrement/restock for base and variant, oversell raises, unknown id raises), DB-free. Update `tests/test_api.py` (health still 200; routes now reachable / 404 without data).

## Verification

```bash
cd bc-warehouse && pytest && cd ..        # all green, DB-free
docker compose up -d --build bc-warehouse
docker compose exec -T bc-warehouse python -m migrations.migrate_from_monolith   # seed (idempotent)

curl -s http://localhost:8000/articles/42        # 200 — real data from the BC (was 501)
curl -s -X POST http://localhost:8000/articles/42/decrement -H 'Content-Type: application/json' -d '{"amount":1}'  # 200, quantity-1

# the canary is now real: reads from the BC succeed instead of breaking
curl -s -X PUT http://localhost:8050/api/pct -H 'Content-Type: application/json' -d '{"pct":100}'
curl -s -o /dev/null -w '%{http_code} %{size_download}\n' "http://localhost/index.php?route=product/product&product_id=42&language=en-gb"
#   → 200 + full product page (served by the BC); dashboard shows read served_by bc · ok

# a monolith write now double-writes successfully: admin edit product 42 quantity ->
#   dashboard shows {"op":"write","kind":"set",...,"bc":"ok"}
curl -s -X PUT http://localhost:8050/api/pct -H 'Content-Type: application/json' -d '{"pct":0}'   # reset
```
