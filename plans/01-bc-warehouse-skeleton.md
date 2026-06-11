# Plan — Block 1: Warehouse BC skeleton

## Goal

Stand up the skeleton of the **Warehouse Bounded Context** being extracted from this OpenCart monolith, as a container. At the end of this plan the BC exists, answers `/health`, and declares the API contract it will serve — with no implementation behind it. The layers are the deliverable; the emptiness is intentional.

## Context

- The monolith is the OpenCart 4.1.0.3 codebase in this repo (`upload/`), running via `docker compose up` (storefront on `:80`).
- Lesson 5 produced the analysis. The domain model below comes from its **tactical DDD output** (the Article aggregate on OpenCart's `oc_product` cluster); the first contract route is `GET /articles/{article_id}`, the extracted equivalent of `index.php?route=product/product&product_id=N`.

## Decisions (fixed, do not revisit)

- **Python + FastAPI**, served by Uvicorn, `python:3.12-slim` image, port **8000**.
- **Pydantic v2 for domain types**: validation + JSON serialization aligned with FastAPI response models. Value objects are frozen models (equality by value); `typing.Protocol` for ports, methods async, ready for the SQL adapter.
- **The domain model is Lesson 5's aggregate — do not invent your own:**
  - Aggregate root **`Article`** — identity = OpenCart `product_id` (**int**). The only entry point: all stock changes go through it.
  - Entity **`VariantStock`** — per-variant stock (`oc_product_option_value`): own identity (int), lives only inside an Article.
  - Value objects: **`SKU`** (code, `^[A-Z0-9-]{3,32}$`), **`Quantity`** (on-hand count, never negative), **`Money`** (`amount_cents` + ISO 4217 currency; a *snapshot* — authoritative pricing is the Pricing BC), **`StockStatus`** (`in_stock`/`out_of_stock`, ALWAYS derived from quantity, never stored), **`StockPolicy`** (`subtract` flag + `minimum` threshold).
  - Domain events (past-tense, frozen): **`StockDecremented`**, **`StockRestocked`**, **`StockAdjusted`**, **`StockStatusChanged`**, **`OutOfStockReached`**.
  - **`name` is a projection** owned by Catalog (Warehouse displays it, never edits it). **There is no `description` field**: it belongs to the Catalog BC, deliberately out of this aggregate.
- **The four invariants the aggregate enforces** (the monolith does not — they are the point of the extraction):
  1. Stock is tracked only when `policy.subtract` is true; decrement/restock are no-ops otherwise.
  2. On-hand quantity never goes negative: an oversell raises, it does not silently write.
  3. `stock_status` is derived from quantity (a computed property), so the two can never disagree.
  4. Base and variant stock change inside one aggregate boundary (one method call), never via two independent writes.
- **The contract response is pinned.** `GET /articles/{article_id}` declares exactly this shape:

  ```json
  {
    "id": 42,
    "sku": "PROD-42",
    "name": "Apple Cinema 30\"",
    "price": { "amount_cents": 11000, "currency": "USD" },
    "quantity": 7,
    "stock_status": "in_stock",
    "variants": [ { "id": 226, "quantity": 3, "subtract": true } ]
  }
  ```

- The contract route exists and returns **501** with a message saying when the implementation lands (Block 4 application code, Block 5 persistence). A skeleton that 404s looks broken; one that 501s with an explanation teaches.
- Layer layout: `domain/` and `ports/` import no FastAPI, no SQL, nothing from `app/`. Dependencies point inward only.

## Steps

1. **Value objects** — `bc-warehouse/domain/sku.py`, `domain/money.py`, `domain/quantity.py` (with `decrease(amount)`/`increase(amount)` returning new values, `decrease` raising on oversell), `domain/stock_policy.py`, `domain/stock_status.py` (`from_quantity()` factory).
2. **Entity + events** — `domain/variant_stock.py` (`VariantStock`: id, quantity, subtract); `domain/events.py` (`DomainEvent` protocol with `name`/`occurred_at`, plus the five events above as frozen models).
3. **Aggregate root** — `domain/article.py`: `Article` with the fields from the pinned contract, `stock_status` as a derived property, and two worked methods enforcing the four invariants: `decrement_stock(amount, variant_id=None)` (no-op when not tracked; oversell raises; decrements base+variant together; records `StockDecremented`, `OutOfStockReached` at zero, `StockStatusChanged` on flips) and `restock(amount)` (symmetric). Pending events recorded on the aggregate, drained via `pending_events()` / `clear_pending_events()`.
4. **Ports** — `ports/repository.py`: `ArticleRepository` Protocol (`save`, `find_by_id(int)`, `find_by_sku(str)`, `list_all`, `delete`) + `ArticleNotFoundError` raised by the find methods. Contract only, no implementation.
5. **HTTP surface** — `app/routers/articles.py`: `GET /articles/{article_id}` with response models matching the pinned JSON exactly; the repository dependency provider raises 501. `app/main.py`: composition root, wires the router, adds `/health` returning `{"status": "ok", "service": "bc-warehouse", "version": "0.1.0"}`.
6. **Tests** — `tests/test_domain.py`: at minimum one test per invariant, plus value-object validation and event recording; `tests/test_api.py`: health 200, contract route 501, unknown route 404.
7. **Packaging** — `Dockerfile` (install requirements, run uvicorn on 8000), `requirements.txt` (fastapi, pydantic, uvicorn, httpx, pytest — test deps included so the suite runs anywhere), `pyproject.toml` (pytest `pythonpath = ["."]`), `.gitignore`, `README.md` with the layer map. Add the `bc-warehouse` service to the root `docker-compose.yml`, host port `8000:8000`.

## Verification

```bash
cd bc-warehouse && pytest                  # all green
docker compose up -d --build
curl http://localhost:8000/health          # 200 {"status":"ok","service":"bc-warehouse",...}
curl http://localhost:8000/articles/42     # 501, detail explains Block 4/5
curl -s -o /dev/null -w '%{http_code}' http://localhost/   # 200 — storefront untouched
```
