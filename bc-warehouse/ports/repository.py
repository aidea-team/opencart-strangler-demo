"""Ports of the Warehouse BC: what the domain requires of the outside world.

ArticleRepository persists and retrieves the Article aggregate. Only
aggregate-level operations are exposed; no per-entity or per-value-object
methods. The repository is responsible for loading the aggregate's contents
(variants, etc.) atomically and for persisting them in one transaction.

This is a contract (typing.Protocol), not an implementation. The SQL adapter
— including the dual-write decorator — lands in Lesson 6, Block 5.
"""
from typing import Protocol

from domain.article import Article


class ArticleNotFoundError(LookupError):
    """Raised by the find methods when no aggregate matches."""


class ArticleRepository(Protocol):
    async def save(self, article: Article) -> None:
        """Persist a new aggregate or update an existing one.

        Implementations must be idempotent for the same aggregate state.
        """
        ...

    async def find_by_id(self, article_id: int) -> Article:
        """Return the aggregate, or raise ArticleNotFoundError if absent."""
        ...

    async def find_by_sku(self, sku_code: str) -> Article:
        """Return the aggregate by its SKU code, or raise ArticleNotFoundError if absent."""
        ...

    async def list_all(self) -> list[Article]:
        """Return all aggregates. Use with care; intended for admin/back-office paths only."""
        ...

    async def delete(self, article_id: int) -> None:
        """Remove the aggregate and its contents."""
        ...
