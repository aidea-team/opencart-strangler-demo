"""Ports layer: contracts the domain requires of its adapters."""
from .repository import ArticleNotFoundError, ArticleRepository

__all__ = ["ArticleNotFoundError", "ArticleRepository"]
