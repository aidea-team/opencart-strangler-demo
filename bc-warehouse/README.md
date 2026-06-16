# Warehouse BC — skeleton

The Bounded Context being extracted from the OpenCart monolith (Lessons 5-6 of Track 2). Python + FastAPI, clean-architecture layout. This is the **skeleton stage**: the layers exist, the contract is visible, nothing is implemented yet.

The domain model is Lesson 5's tactical DDD output on the `oc_product` cluster.

## Layers

| Path | Layer | Contains | Filled in |
|---|---|---|---|
| `domain/` | Domain | `Article` aggregate root, `VariantStock` entity, `SKU`/`Quantity`/`Money`/`StockStatus`/`StockPolicy` value objects, stock events. No SQL, no HTTP. | Now (skeleton) |
| `ports/` | Ports | `ArticleRepository` protocol: what the BC requires of persistence. | Adapter lands in Block 5 |
| `app/routers/` | HTTP | `GET /articles/{id}` per the Lesson 5 API contract. Returns **501** until implemented. | Block 4 |
| `app/main.py` | Composition root | FastAPI app, wiring, `/health`. | Grows each block |
| `db/` + `migrations/` | Infrastructure | The BC's own schema and the one-shot seed from the monolith. No app dependency. | Now (Block 2) |

## The invariants the aggregate enforces (the monolith does not)

1. Stock tracked only when `policy.subtract`; decrement/restock no-op otherwise.
2. On-hand quantity never goes negative: oversell raises.
3. `stock_status` is derived from quantity (computed property); they cannot disagree.
4. Base and variant stock change inside one aggregate boundary, in one call.

What is deliberately absent: `description` (Catalog BC owns it; Warehouse keeps only the id+sku+name projection), pricing rules (`price` is a snapshot), the order itself (Orders BC triggers `StockDecremented`, it does not own stock).

## Run

From the repo root (starts the whole stack, BC included):

```bash
docker compose up -d
curl http://localhost:8000/health        # → {"status":"ok","service":"bc-warehouse","version":"0.1.0"}
curl http://localhost:8000/articles/42   # → 501: contract exists, implementation lands in Block 4
```

Standalone, without Docker:

```bash
cd bc-warehouse
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

## Database (Block 2)

The BC owns a **separate** MySQL server, `warehouse-db` (db `warehouse`), distinct from the monolith's `mysql`/`opencart`. Its schema is shaped after the aggregate, not after `oc_product` (`db/schema.sql`: `articles`, `variant_stocks`). The application does not read it yet — the SQL adapter is Block 5; this stage is just the data's home.

The one-shot, idempotent migration provisions the schema and seeds it from the monolith (reads `oc_product` only, never writes it):

```bash
docker compose up -d                                              # warehouse-db joins the stack
docker compose exec bc-warehouse python -m migrations.migrate_from_monolith
#   → {"log": "migration.done", "articles": 19, "variants": ..., "clamped": ...}
```

In Adminer (`http://localhost:8081`) the two servers sit side by side: `mysql` (monolith) and `warehouse-db` (BC). The mapping rules (`sku = PROD-{id}`, `price_cents`, name unescaping, negative clamp) are pinned in `migrations/transforms.py`.

## Test

```bash
cd bc-warehouse && pytest
```
