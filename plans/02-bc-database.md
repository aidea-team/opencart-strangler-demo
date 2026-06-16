# Plan — Block 2: the Warehouse BC's own database

## Goal

Give the Warehouse BC a database it **owns**, separate from the monolith's, with its own schema (shaped after the aggregate, not after `oc_product`) and a one-shot migration that copies the Warehouse-owned data out of the monolith. At the end of this block the BC's database exists, is reachable in Adminer as its own server, and holds the ~19 articles seeded from the monolith. No application code reads it yet: the SQL adapter and the handlers are Block 5. This block is pure infrastructure — a home for the data, and the data in it.

## Context

- Block 1 left the BC as a skeleton: `domain/` + `ports/` + a `GET /articles/{id}` that returns **501**. The `ports/ArticleRepository` protocol has no adapter yet.
- The monolith's MySQL (`mysql`, db `opencart`, prefix `oc_`) keeps serving OpenCart unchanged. We **read** `oc_product` once to seed; we never write to it. The two databases are deliberately independent from here on.
- Why now, before the application code: the data needs a home of its own before the BC's code can serve from it. Provisioning the store and populating it is a visible, self-contained step the class verifies in Adminer.

## Decisions (fixed, do not revisit)

- **The BC owns a separate database server**: a second MySQL container `warehouse-db` (db `warehouse`, root/`warehouse`). Not a second schema on the monolith's server — a separate server makes "the BC owns its data" physical, and in Adminer the two servers sit side by side (`mysql` vs `warehouse-db`) for every later verification.
- **BC schema (pinned)** — two tables shaped after the aggregate, in `bc-warehouse/db/schema.sql`, idempotent (`CREATE TABLE IF NOT EXISTS`):
  - `articles(id INT PK, sku VARCHAR(32) NOT NULL, name VARCHAR(255) NOT NULL, price_cents BIGINT NOT NULL, currency CHAR(3) NOT NULL, quantity INT NOT NULL, subtract TINYINT(1) NOT NULL, minimum INT NOT NULL)`
  - `variant_stocks(id INT PK, article_id INT NOT NULL, quantity INT NOT NULL, subtract TINYINT(1) NOT NULL, INDEX idx_variant_article (article_id))`
  - This is the BC's **own** schema: no `oc_` prefix, no `description` (Catalog's), `name` kept only as the projection the aggregate carries, `price_cents`+`currency` a snapshot (Pricing is authoritative).
- **The migration is self-contained** (`bc-warehouse/migrations/migrate_from_monolith.py`, run as `python -m migrations.migrate_from_monolith`): it talks raw SQL to both databases, with **no dependency on the domain model or the (not-yet-built) SQL adapter**. The aggregate's domain-language persistence is Block 5; here we only move rows into the schema. The pure row-transform helpers live in `migrations/transforms.py` so the suite stays DB-free (and driver-free).
- **Migration rules (pinned)**: articles from `oc_product` joined with `oc_product_description` (language_id 1, fallback name `Product {id}`); variants from `oc_product_option_value`. `sku = "PROD-{product_id}"` (OpenCart's sku column is empty in practice). `price_cents = round(price * 100)`, `currency = "USD"` (demo store default). `oc_product_description` stores HTML-encoded names (`30&quot;`); the BC stores plain text, so names are unescaped. Negative quantities clamp to 0 and are counted. Idempotent: `INSERT ... ON DUPLICATE KEY UPDATE`, re-running converges to the same state.
- **Schema applied by the migration**, not at container init: one explicit `schema + seed` step the class runs and watches, rather than hidden first-boot magic that silently skips on a re-`up`. Connecting to a slow-booting MySQL is retried.
- **DB driver: PyMySQL** (sync, no app dependency). The async driver the application will use arrives with the adapter in Block 5.
- **No application wiring in this block**: `app/` is untouched, `GET /articles/{id}` still 501. The `bc-warehouse` service gains `WAREHOUSE_DB_*`/`MONOLITH_DB_*` env and `depends_on` the two DBs only so the migration command has its connection settings; the app ignores them until Block 5.

## Steps

1. **Compose** — add `warehouse-db` (mysql:5.7, db `warehouse`, root pw `warehouse`) to `docker-compose.yml`; give `bc-warehouse` the `WAREHOUSE_DB_*` and `MONOLITH_DB_*` env and `depends_on: [warehouse-db, mysql]`.
2. **Schema** — `bc-warehouse/db/schema.sql` with the two pinned `CREATE TABLE IF NOT EXISTS` statements.
3. **Transforms** — `bc-warehouse/migrations/transforms.py`: pure `article_row(product)` and `variant_row(option_value)` per the pinned rules.
4. **Migration** — `bc-warehouse/migrations/__init__.py` and `migrate_from_monolith.py`: `connect_with_retry`, `apply_schema` (reads `db/schema.sql`), `migrate()` that reads the monolith and upserts into `warehouse`, printing a JSON summary `{"log": "migration.done", "articles": N, "variants": M, "clamped": K}`.
5. **Packaging** — add `PyMySQL` to `requirements.txt`; update `README.md` with a "Database" section (the two servers, the schema, how to run the migration).
6. **Tests** — `tests/test_migration.py`: the transform helpers (sku format, price_cents rounding, name unescaping + fallback, negative clamp, subtract coercion). DB-free.

## Verification

```bash
cd bc-warehouse && pytest        # all green, DB-free
cd ..
docker compose up -d --build     # warehouse-db joins the stack
docker compose exec bc-warehouse python -m migrations.migrate_from_monolith
#   → {"log": "migration.done", "articles": 19, "variants": ..., "clamped": ...}

# The BC's own database, its own schema, seeded (Adminer: server `warehouse-db`, db `warehouse`):
docker compose exec warehouse-db mysql -uroot -pwarehouse warehouse \
  -e 'SELECT id, sku, name, quantity FROM articles WHERE id=42'
#   → 42 | PROD-42 | Apple Cinema 30" | <qty>

# Idempotent: a second run converges, no duplicates.
docker compose exec bc-warehouse python -m migrations.migrate_from_monolith

# The monolith is untouched and the BC still serves nothing yet:
curl -s -o /dev/null -w '%{http_code}' http://localhost/                    # 200 — storefront unchanged
curl -s -o /dev/null -w '%{http_code}' http://localhost:8000/articles/42    # 501 — adapter is Block 5
```
