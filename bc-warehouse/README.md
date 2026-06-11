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

## Test

```bash
cd bc-warehouse && pytest
```
