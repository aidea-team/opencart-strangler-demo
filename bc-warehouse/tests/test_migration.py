"""DB-free unit tests for the migration's pinned mapping rules."""
from migrations.transforms import article_row, variant_row

BASE_PRODUCT = {
    "product_id": 42,
    "name": "Apple Cinema 30&quot;",
    "price": "110.0000",
    "quantity": 7,
    "subtract": 1,
    "minimum": 0,
}


def _product(**overrides):
    return {**BASE_PRODUCT, **overrides}


def test_sku_is_derived_from_product_id():
    assert article_row(_product())["sku"] == "PROD-42"


def test_price_is_rounded_to_cents_in_usd():
    row = article_row(_product(price="109.9900"))
    assert row["price_cents"] == 10999
    assert row["currency"] == "USD"


def test_name_is_html_unescaped():
    assert article_row(_product())["name"] == 'Apple Cinema 30"'


def test_name_falls_back_when_missing():
    assert article_row(_product(product_id=5, name=None))["name"] == "Product 5"


def test_negative_quantity_and_minimum_clamp_to_zero():
    row = article_row(_product(quantity=-3, minimum=-2))
    assert row["quantity"] == 0
    assert row["minimum"] == 0


def test_subtract_coerced_to_flag():
    assert article_row(_product(subtract=1))["subtract"] == 1
    assert article_row(_product(subtract=0))["subtract"] == 0


def test_variant_row_maps_and_clamps():
    row = variant_row(
        {"product_option_value_id": 226, "product_id": 42, "quantity": -1, "subtract": 1}
    )
    assert row == {"id": 226, "article_id": 42, "quantity": 0, "subtract": 1}
