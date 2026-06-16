"""Repository wiring for the HTTP layer.

A module-level holder set by the composition root (app/main.py) at startup when
the database env is present. Until it is wired, the routes report 501 — so the
test suite, which never sets it, stays DB-free.
"""
from typing import Optional

from fastapi import HTTPException

from ports.repository import ArticleRepository

_repository: Optional[ArticleRepository] = None


def set_article_repository(repository: ArticleRepository) -> None:
    global _repository
    _repository = repository


def get_article_repository() -> ArticleRepository:
    if _repository is None:
        raise HTTPException(
            status_code=501,
            detail="Warehouse BC has no persistence wired (WAREHOUSE_DB_* env missing).",
        )
    return _repository
