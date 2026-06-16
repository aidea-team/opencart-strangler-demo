"""Application use cases: the stock operations the monolith's wrapper drives.

Each one loads the aggregate, calls a domain method (so the invariants apply),
saves, and returns the updated aggregate. They take the repository as an
argument, so they are testable with an in-memory fake — no database.

Per-counter by design: base operations touch the base quantity, variant
operations touch a single variant, matching the monolith's independent row
writes (see plans/05-bc-app.md).
"""
from domain.article import Article
from ports.repository import ArticleRepository


async def set_quantity(repo: ArticleRepository, article_id: int, quantity: int) -> Article:
    article = await repo.find_by_id(article_id)
    article.adjust_stock(quantity, reason="set via wrapper")
    await repo.save(article)
    return article


async def decrement(repo: ArticleRepository, article_id: int, amount: int) -> Article:
    article = await repo.find_by_id(article_id)
    article.decrement_stock(amount)
    await repo.save(article)
    return article


async def restock(repo: ArticleRepository, article_id: int, amount: int) -> Article:
    article = await repo.find_by_id(article_id)
    article.restock(amount)
    await repo.save(article)
    return article


async def set_variant_quantity(repo: ArticleRepository, article_id: int, variant_id: int, quantity: int) -> Article:
    article = await repo.find_by_id(article_id)
    article.set_variant_quantity(variant_id, quantity)
    await repo.save(article)
    return article


async def decrement_variant(repo: ArticleRepository, article_id: int, variant_id: int, amount: int) -> Article:
    article = await repo.find_by_id(article_id)
    article.decrement_variant(variant_id, amount)
    await repo.save(article)
    return article


async def restock_variant(repo: ArticleRepository, article_id: int, variant_id: int, amount: int) -> Article:
    article = await repo.find_by_id(article_id)
    article.restock_variant(variant_id, amount)
    await repo.save(article)
    return article
