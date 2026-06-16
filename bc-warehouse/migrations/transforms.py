"""Pure row transforms: monolith rows -> the Warehouse BC's own schema.

No database driver, no domain model — just the pinned mapping rules, so the
migration's logic is unit-testable without a database (see plans/02-bc-database.md).
"""
import html


def _clamp_non_negative(value) -> int:
    """On-hand counts and minimums are never negative in the BC's schema."""
    return max(int(value), 0)


def article_row(product: dict) -> dict:
    """An `oc_product` (+ `oc_product_description`) row -> an `articles` row.

    Pinned rules:
      - sku = "PROD-{product_id}" (the legacy sku column is empty in practice)
      - price_cents = round(price * 100), currency = "USD" (demo store default)
      - name from language_id 1, HTML-unescaped, fallback "Product {id}"
      - negative quantity/minimum clamp to 0
    """
    product_id = product["product_id"]
    raw_name = product.get("name")
    name = html.unescape(raw_name) if raw_name else f"Product {product_id}"
    return {
        "id": product_id,
        "sku": f"PROD-{product_id}",
        "name": name,
        "price_cents": round(float(product["price"]) * 100),
        "currency": "USD",
        "quantity": _clamp_non_negative(product["quantity"]),
        "subtract": 1 if product["subtract"] else 0,
        "minimum": _clamp_non_negative(product["minimum"]),
    }


def variant_row(option_value: dict) -> dict:
    """An `oc_product_option_value` row -> a `variant_stocks` row."""
    return {
        "id": option_value["product_option_value_id"],
        "article_id": option_value["product_id"],
        "quantity": _clamp_non_negative(option_value["quantity"]),
        "subtract": 1 if option_value["subtract"] else 0,
    }
