"""One-shot, idempotent migration: oc_product -> the Warehouse BC's database.

Run inside the container:

    docker compose exec bc-warehouse python -m migrations.migrate_from_monolith

Reads the Warehouse-owned data from the monolith's MySQL (articles from
oc_product + oc_product_description, variants from oc_product_option_value) and
upserts it into the BC's own `warehouse` database. This block is infrastructure
only: it talks raw SQL, with no dependency on the domain model or the SQL adapter
(that lands in Block 5). The pinned mapping rules live in `transforms.py`.

Idempotent: upserts converge, re-running never duplicates.
"""
import json
import os
import time
from pathlib import Path

import pymysql
from pymysql.cursors import DictCursor

from migrations.transforms import article_row, variant_row

TABLE_PREFIX = "oc_"
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "db" / "schema.sql"


def connect_with_retry(host, user, password, db, attempts=30, delay=2):
    """MySQL is slow on first boot; retry the connect rather than crash."""
    last_error = None
    for _ in range(attempts):
        try:
            return pymysql.connect(
                host=host, user=user, password=password, database=db,
                cursorclass=DictCursor, autocommit=False,
            )
        except pymysql.err.OperationalError as exc:
            last_error = exc
            time.sleep(delay)
    raise last_error


def apply_schema(conn) -> None:
    statements = [s.strip() for s in SCHEMA_PATH.read_text().split(";") if s.strip()]
    with conn.cursor() as cur:
        for statement in statements:
            cur.execute(statement)
    conn.commit()


_ARTICLE_UPSERT = """
    INSERT INTO articles (id, sku, name, price_cents, currency, quantity, subtract, minimum)
    VALUES (%(id)s, %(sku)s, %(name)s, %(price_cents)s, %(currency)s, %(quantity)s, %(subtract)s, %(minimum)s)
    ON DUPLICATE KEY UPDATE
        sku=VALUES(sku), name=VALUES(name), price_cents=VALUES(price_cents),
        currency=VALUES(currency), quantity=VALUES(quantity),
        subtract=VALUES(subtract), minimum=VALUES(minimum)
"""

_VARIANT_UPSERT = """
    INSERT INTO variant_stocks (id, article_id, quantity, subtract)
    VALUES (%(id)s, %(article_id)s, %(quantity)s, %(subtract)s)
    ON DUPLICATE KEY UPDATE
        article_id=VALUES(article_id), quantity=VALUES(quantity), subtract=VALUES(subtract)
"""


def migrate() -> dict:
    monolith = connect_with_retry(
        os.environ["MONOLITH_DB_HOST"], os.environ["MONOLITH_DB_USER"],
        os.environ["MONOLITH_DB_PASSWORD"], os.environ["MONOLITH_DB_NAME"],
    )
    warehouse = connect_with_retry(
        os.environ["WAREHOUSE_DB_HOST"], os.environ["WAREHOUSE_DB_USER"],
        os.environ["WAREHOUSE_DB_PASSWORD"], os.environ["WAREHOUSE_DB_NAME"],
    )
    summary = {"log": "migration.done", "articles": 0, "variants": 0, "clamped": 0}
    try:
        apply_schema(warehouse)

        with monolith.cursor() as cur:
            cur.execute(
                f"""
                SELECT p.product_id, p.quantity, p.subtract, p.minimum, p.price, pd.name
                FROM {TABLE_PREFIX}product p
                LEFT JOIN {TABLE_PREFIX}product_description pd
                       ON pd.product_id = p.product_id AND pd.language_id = 1
                ORDER BY p.product_id
                """
            )
            products = cur.fetchall()
            cur.execute(
                f"""
                SELECT product_option_value_id, product_id, quantity, subtract
                FROM {TABLE_PREFIX}product_option_value
                ORDER BY product_option_value_id
                """
            )
            option_values = cur.fetchall()

        with warehouse.cursor() as cur:
            for product in products:
                summary["clamped"] += int(product["quantity"]) < 0
                summary["clamped"] += int(product["minimum"]) < 0
                cur.execute(_ARTICLE_UPSERT, article_row(product))
                summary["articles"] += 1
            for option_value in option_values:
                summary["clamped"] += int(option_value["quantity"]) < 0
                cur.execute(_VARIANT_UPSERT, variant_row(option_value))
                summary["variants"] += 1
        warehouse.commit()
    finally:
        monolith.close()
        warehouse.close()
    return summary


if __name__ == "__main__":
    print(json.dumps(migrate()), flush=True)
