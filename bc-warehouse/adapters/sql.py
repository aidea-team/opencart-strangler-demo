"""MySQLArticleRepository — the SQL adapter of the repository port.

Runs on the database the BC owns (`warehouse-db`, schema below). The schema
mirrors the aggregate, not the legacy tables: this is the BC's model of the
world, oc_product stays the monolith's business.

DDL is idempotent and applied at startup (ensure_schema); the data is the
migration's job (Block 2). Keeping the monolith's DB in step is the PHP
wrapper's job (Block 3), not this adapter's — no dual-write lives here.
"""
import asyncio

import aiomysql

from domain.article import Article
from domain.money import Money
from domain.quantity import Quantity
from domain.sku import SKU
from domain.stock_policy import StockPolicy
from domain.variant_stock import VariantStock
from ports.repository import ArticleNotFoundError

SCHEMA_DDL = [
    """
    CREATE TABLE IF NOT EXISTS articles (
        id INT PRIMARY KEY,
        sku VARCHAR(32) NOT NULL,
        name VARCHAR(255) NOT NULL,
        price_cents BIGINT NOT NULL,
        currency CHAR(3) NOT NULL,
        quantity INT NOT NULL,
        subtract TINYINT(1) NOT NULL,
        minimum INT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS variant_stocks (
        id INT PRIMARY KEY,
        article_id INT NOT NULL,
        quantity INT NOT NULL,
        subtract TINYINT(1) NOT NULL,
        INDEX idx_variant_article (article_id)
    )
    """,
]


async def create_pool_with_retry(
    host: str,
    user: str,
    password: str,
    db: str,
    attempts: int = 30,
    delay_seconds: float = 2.0,
) -> aiomysql.Pool:
    """MySQL containers take a while on first boot; retry instead of crashing."""
    last_error: Exception = RuntimeError("unreachable")
    for _ in range(attempts):
        try:
            return await aiomysql.create_pool(
                host=host, user=user, password=password, db=db, autocommit=True
            )
        except Exception as exc:  # noqa: BLE001 - any connection error means "not up yet"
            last_error = exc
            await asyncio.sleep(delay_seconds)
    raise RuntimeError(f"database {host}/{db} unreachable: {last_error}")


async def ensure_schema(pool: aiomysql.Pool) -> None:
    async with pool.acquire() as conn:
        async with conn.cursor() as cur:
            for ddl in SCHEMA_DDL:
                await cur.execute(ddl)


def _to_aggregate(row: dict, variant_rows: list[dict]) -> Article:
    return Article(
        id=row["id"],
        sku=SKU(code=row["sku"]),
        name=row["name"],
        price=Money(amount_cents=row["price_cents"], currency=row["currency"]),
        quantity=Quantity(value=row["quantity"]),
        policy=StockPolicy(subtract=bool(row["subtract"]), minimum=row["minimum"]),
        variants=[
            VariantStock(
                id=v["id"],
                quantity=Quantity(value=v["quantity"]),
                subtract=bool(v["subtract"]),
            )
            for v in variant_rows
        ],
    )


class MySQLArticleRepository:
    def __init__(self, pool: aiomysql.Pool):
        self._pool = pool

    async def find_by_id(self, article_id: int) -> Article:
        async with self._pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                await cur.execute("SELECT * FROM articles WHERE id = %s", (article_id,))
                row = await cur.fetchone()
                if row is None:
                    raise ArticleNotFoundError(f"article {article_id}")
                variants = await self._variants_of(cur, article_id)
        return _to_aggregate(row, variants)

    async def find_by_sku(self, sku_code: str) -> Article:
        async with self._pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                await cur.execute("SELECT * FROM articles WHERE sku = %s", (sku_code,))
                row = await cur.fetchone()
                if row is None:
                    raise ArticleNotFoundError(f"sku {sku_code}")
                variants = await self._variants_of(cur, row["id"])
        return _to_aggregate(row, variants)

    async def list_all(self) -> list[Article]:
        async with self._pool.acquire() as conn:
            async with conn.cursor(aiomysql.DictCursor) as cur:
                await cur.execute("SELECT * FROM articles ORDER BY id")
                rows = await cur.fetchall()
                articles = []
                for row in rows:
                    variants = await self._variants_of(cur, row["id"])
                    articles.append(_to_aggregate(row, variants))
        return articles

    async def save(self, article: Article) -> None:
        """Upsert the aggregate — article and variants — in one transaction."""
        async with self._pool.acquire() as conn:
            await conn.begin()
            try:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        INSERT INTO articles
                            (id, sku, name, price_cents, currency, quantity, subtract, minimum)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                            sku = VALUES(sku), name = VALUES(name),
                            price_cents = VALUES(price_cents), currency = VALUES(currency),
                            quantity = VALUES(quantity), subtract = VALUES(subtract),
                            minimum = VALUES(minimum)
                        """,
                        (
                            article.id,
                            str(article.sku),
                            article.name,
                            article.price.amount_cents,
                            article.price.currency,
                            article.quantity.value,
                            int(article.policy.subtract),
                            article.policy.minimum,
                        ),
                    )
                    for variant in article.variants:
                        await cur.execute(
                            """
                            INSERT INTO variant_stocks (id, article_id, quantity, subtract)
                            VALUES (%s, %s, %s, %s)
                            ON DUPLICATE KEY UPDATE
                                article_id = VALUES(article_id),
                                quantity = VALUES(quantity), subtract = VALUES(subtract)
                            """,
                            (
                                variant.id,
                                article.id,
                                variant.quantity.value,
                                int(variant.subtract),
                            ),
                        )
                await conn.commit()
            except Exception:
                await conn.rollback()
                raise

    async def delete(self, article_id: int) -> None:
        async with self._pool.acquire() as conn:
            await conn.begin()
            try:
                async with conn.cursor() as cur:
                    await cur.execute(
                        "DELETE FROM variant_stocks WHERE article_id = %s", (article_id,)
                    )
                    await cur.execute("DELETE FROM articles WHERE id = %s", (article_id,))
                await conn.commit()
            except Exception:
                await conn.rollback()
                raise

    async def _variants_of(self, cur, article_id: int) -> list[dict]:
        await cur.execute(
            "SELECT id, quantity, subtract FROM variant_stocks WHERE article_id = %s ORDER BY id",
            (article_id,),
        )
        return await cur.fetchall()
