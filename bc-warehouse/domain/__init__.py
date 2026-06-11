"""Domain layer of the Warehouse BC: the Article aggregate and its building blocks.

The model comes from Lesson 5's tactical DDD pass on OpenCart's oc_product
cluster. No SQL, no HTTP, no FastAPI imports here. Just business types.
"""
from .article import Article
from .events import (
    DomainEvent,
    OutOfStockReached,
    StockAdjusted,
    StockDecremented,
    StockRestocked,
    StockStatusChanged,
)
from .money import Money
from .quantity import Quantity
from .sku import SKU
from .stock_policy import StockPolicy
from .stock_status import StockStatus
from .variant_stock import VariantStock

__all__ = [
    "Article",
    "DomainEvent",
    "Money",
    "OutOfStockReached",
    "Quantity",
    "SKU",
    "StockAdjusted",
    "StockDecremented",
    "StockPolicy",
    "StockRestocked",
    "StockStatus",
    "StockStatusChanged",
    "VariantStock",
]
