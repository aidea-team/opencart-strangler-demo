"""DB-free tests for the stock use cases, against an in-memory fake repository."""
import asyncio

import pytest

from domain.article import Article
from domain.money import Money
from domain.sku import SKU
from domain.stock_policy import StockPolicy
from domain.quantity import Quantity
from domain.variant_stock import VariantStock
from ports.repository import ArticleNotFoundError
from usecases import stock


class InMemoryRepo:
    def __init__(self, *articles: Article):
        self._by_id = {a.id: a for a in articles}

    async def find_by_id(self, article_id: int) -> Article:
        if article_id not in self._by_id:
            raise ArticleNotFoundError(f"article {article_id}")
        return self._by_id[article_id]

    async def find_by_sku(self, sku_code: str) -> Article:
        for article in self._by_id.values():
            if str(article.sku) == sku_code:
                return article
        raise ArticleNotFoundError(sku_code)

    async def list_all(self) -> list[Article]:
        return list(self._by_id.values())

    async def save(self, article: Article) -> None:
        self._by_id[article.id] = article

    async def delete(self, article_id: int) -> None:
        self._by_id.pop(article_id, None)


def _article(quantity: int = 10, variants=None) -> Article:
    return Article.new(
        id=42,
        sku=SKU(code="PROD-42"),
        name="Apple Cinema 30",
        price=Money(amount_cents=11000, currency="USD"),
        quantity=quantity,
        policy=StockPolicy(subtract=True, minimum=0),
        variants=variants or [],
    )


def _variant(quantity: int = 3) -> VariantStock:
    return VariantStock(id=226, quantity=Quantity(value=quantity), subtract=True)


def run(coro):
    return asyncio.run(coro)


def test_set_quantity_sets_the_base():
    repo = InMemoryRepo(_article(quantity=10))
    result = run(stock.set_quantity(repo, 42, 5))
    assert result.quantity.value == 5


def test_decrement_reduces_the_base():
    repo = InMemoryRepo(_article(quantity=10))
    result = run(stock.decrement(repo, 42, 3))
    assert result.quantity.value == 7


def test_restock_increases_the_base():
    repo = InMemoryRepo(_article(quantity=10))
    result = run(stock.restock(repo, 42, 4))
    assert result.quantity.value == 14


def test_decrement_oversell_raises():
    repo = InMemoryRepo(_article(quantity=1))
    with pytest.raises(ValueError):
        run(stock.decrement(repo, 42, 5))


def test_unknown_article_raises():
    repo = InMemoryRepo()
    with pytest.raises(ArticleNotFoundError):
        run(stock.decrement(repo, 999, 1))


def test_variant_ops_touch_only_the_variant():
    repo = InMemoryRepo(_article(quantity=10, variants=[_variant(quantity=3)]))

    result = run(stock.decrement_variant(repo, 42, 226, 1))
    assert result.quantity.value == 10  # base untouched
    assert result.variants[0].quantity.value == 2

    result = run(stock.restock_variant(repo, 42, 226, 5))
    assert result.variants[0].quantity.value == 7

    result = run(stock.set_variant_quantity(repo, 42, 226, 0))
    assert result.variants[0].quantity.value == 0
    assert result.quantity.value == 10  # base still untouched
