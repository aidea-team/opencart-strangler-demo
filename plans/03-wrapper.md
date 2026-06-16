# Plan — Block 3: the seam — an in-code wrapper inside the monolith

## Goal

Introduce the integration seam **inside the monolith's own code**: a single `Warehouse` wrapper class that **every** warehouse touchpoint routes through. Reads are canary-routable (a percentage chooses monolith or BC); writes are double-written (monolith authoritative, BC best-effort). The wrapper owns the percentage, the logging, and the ACL translation. After this block the storefront still works unchanged at 0% (reads from the monolith), the wrapper logs every warehouse access, and an audit lists **zero** direct (un-wrapped) warehouse accesses left. The BC has no application code yet, so any routed read or attempted write to it fails and is logged as such — by design (Block 4 makes that failure visible, Block 5 makes it succeed).

## Context

- The monolith reaches warehouse data in **mixed-semantics** call sites: absolute **set** (admin add/edit product; the dormant storefront `editQuantity`/`editOptionQuantity`) and **delta** (checkout subtract on order confirm, restock on cancel). Reads consume base quantity via `getProduct` and variant quantity via `getOptionValue(s)`.
- The BC owns its own DB (Block 2) but has **no application code yet** (Block 5). Its read contract `GET /articles/{id}` returns 501; the write contract this block targets does not exist yet.
- Why in-code and not a proxy: strangling a monolith means editing the monolith. Wrapping only one site would reproduce the event-hook ACL's evasion. The wrapper goes into *every* touchpoint, and an audit proves the surface is fully covered.

## Decisions (fixed, do not revisit)

- **One class, `Opencart\System\Library\Warehouse`** in `system/library/warehouse.php`, registered once in `system/framework.php` (`$registry->set('warehouse', new \Opencart\System\Library\Warehouse($registry));`), reached in any model as `$this->warehouse`. It is the sole owner of the read switch, the canary percentage, the double-write, the logging, and the ACL translation. No routing logic lives anywhere else.
- **Read routing (canary, reads only)** — `routeProductStock(array $product): array` (and `routeVariantStock(int $product_id, int $povid, array $value): array`): draw against the percentage; if the BC wins, fetch `GET /articles/{id}` and overwrite **only** the `quantity` (base) / the variant quantity from the aggregate, leaving `name`/`price` untouched — the ACL translates only what Warehouse owns. **No fallback**: if the BC read fails, the failure surfaces (this is Block 4's deliberate white screen). One log line per call.
- **Write routing (double-write, ALWAYS both, percentage-independent)** — `setQuantity`, `setVariantQuantity`, `decrement`, `restock`, each taking the legacy operation as a **closure**. The legacy write runs first and is **authoritative (must succeed)**; the BC write is attempted **best-effort** and its outcome logged; a failed BC write **never rolls back** the monolith (no distributed transaction — this is the honest dual-write story). One log line with both outcomes.
- **BC write contract this block targets** (the BC implements it in Block 5; until then every call 404/501s and logs `"bc":"fail"`): `PUT /articles/{id}/quantity {"quantity":N}`, `PUT /articles/{id}/variants/{variant_id}/quantity {"quantity":N}`, `POST /articles/{id}/decrement {"amount":n}`, `POST /articles/{id}/restock {"amount":n}`.
- **The percentage lives in `oc_setting`**, code `warehouse`, key `warehouse_read_pct`, integer 0-100, default **0**. The wrapper reads it once per request (direct `SELECT`, cached on the instance), so it is changeable live via SQL/Adminer with no restart. Block 4 puts a GUI on this same setting.
- **Logging**: one JSON line per invocation appended to `DIR_LOGS . 'warehouse.log'` (= `system/storage/logs/warehouse.log`). Reads: `{"op":"read","article_id":N,"served_by":"monolith"|"bc","pct":P}`. Writes: `{"op":"write","kind":"set"|"decrement"|"restock","article_id":N,"monolith":"ok","bc":"ok"|"fail"}`. Block 4 tails this file.
- **BC base URL** from env `BC_URL` (default `http://bc-warehouse:8000`), added to the `opencart` service. HTTP via curl with tight timeouts (300ms connect / 800ms total) so a slow/missing BC never hangs a page.
- **Every warehouse touchpoint is wired** — the enumerated set below. The dormant storefront `editQuantity`/`editOptionQuantity` are wrapped too (completeness), even though nothing calls them today.

## Call sites to wire (the full surface)

**Reads** (route the quantity through the wrapper, leave everything else):

| File : method | Transformation |
|---|---|
| `catalog/model/catalog/product.php::getProduct` (l.67) | wrap the array the method returns: `return $this->warehouse->routeProductStock(<the product array>);` |
| `catalog/model/catalog/product.php::getOptionValue` (l.583), `getOptionValues` (l.605) | route the variant quantity through `routeVariantStock` |

**Writes — absolute set:**

| File : method | Transformation |
|---|---|
| `admin/model/catalog/product.php::editProduct` (l.242) | wrap the `oc_product` UPDATE: `$this->warehouse->setQuantity($product_id, (int)$data['quantity'], function() { <legacy query> });` |
| `admin/model/catalog/product.php::addProduct` (l.59) | after the insert, `setQuantity((int)$product_id, (int)$data['quantity'], ...)` |
| `catalog/model/catalog/product.php::editQuantity` (l.48), `editOptionQuantity` (l.514) | wrap (dormant — completeness) |

**Writes — delta:**

| File : method | Transformation |
|---|---|
| `catalog/model/checkout/order.php` subtract (base, master, option value) | `$this->warehouse->decrement($id, (int)$order_product['quantity'], function() { <legacy UPDATE quantity = quantity - n> });` |
| `catalog/model/checkout/order.php` restock on cancel (base, master, option value) | `$this->warehouse->restock($id, (int)$order_product['quantity'], function() { <legacy UPDATE quantity = quantity + n> });` |

## Steps

1. **`system/library/warehouse.php`** — the class: read+cache the percentage from `oc_setting`; curl helpers (`get`/`put`/`post`, tight timeouts); `routeProductStock`/`routeVariantStock` (canary read + ACL translate, no fallback); `setQuantity`/`setVariantQuantity`/`decrement`/`restock` (legacy closure first, BC best-effort, log both); `log()` writing JSON lines to `DIR_LOGS . 'warehouse.log'`.
2. **`system/framework.php`** — register `warehouse` in the registry (one line, after `db`).
3. **`tools/warehouse-setting.sql`** — idempotent seed of `warehouse_read_pct = 0` into `oc_setting`.
4. **Wire the read sites** — `catalog/model/catalog/product.php`.
5. **Wire the set sites** — `admin/model/catalog/product.php` + the dormant storefront methods.
6. **Wire the delta sites** — `catalog/model/checkout/order.php`.
7. **`docker-compose.yml`** — add `BC_URL=http://bc-warehouse:8000` env to the `opencart` service.
8. **`tools/warehouse-audit.sh`** — greps `quantity` writes/reads on `oc_product`/`oc_product_option_value` in `catalog`+`admin` NOT going through `$this->warehouse`; prints the remaining list. The strangler is done when it is empty.

## Verification

```bash
docker compose up -d --build
docker compose exec -T mysql mysql -uroot -popencart opencart < tools/warehouse-setting.sql   # seed knob (idempotent)

# pct 0 (default): storefront unchanged, every access logged as monolith
curl -s -o /dev/null -w '%{http_code}\n' "http://localhost/index.php?route=product/product&product_id=42"   # 200
docker compose exec opencart tail -n 5 system/storage/logs/warehouse.log
#   → {"op":"read","article_id":42,"served_by":"monolith","pct":0}

# a write (admin edit product 42 quantity in the admin UI): monolith ok, BC fails (no endpoint yet)
#   → {"op":"write","kind":"set","article_id":42,"monolith":"ok","bc":"fail"} ; oc_product updated

# canary to a BC with no implementation: reads error out (Block 4's deliberate failure)
docker compose exec -T mysql mysql -uroot -popencart opencart -e "UPDATE oc_setting SET value='100' WHERE \`key\`='warehouse_read_pct'"
#   product 42 page errors / white-screens (BC GET /articles/42 → 501, no fallback). Reset:
docker compose exec -T mysql mysql -uroot -popencart opencart -e "UPDATE oc_setting SET value='0' WHERE \`key\`='warehouse_read_pct'"

# the audit: zero un-wrapped warehouse accesses left
bash tools/warehouse-audit.sh    # → (empty)
```
