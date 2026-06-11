"""Domain events of the Warehouse BC.

Past-tense facts raised by the aggregate methods that today are inline SQL
in the monolith. Immutable; other BCs (Orders, notifications) react to them.
"""
from datetime import datetime
from typing import Optional, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict


@runtime_checkable
class DomainEvent(Protocol):
    """The contract every event in the Warehouse BC implements."""

    @property
    def name(self) -> str: ...

    @property
    def occurred_at(self) -> datetime: ...


class StockDecremented(BaseModel):
    """Stock went down (checkout, order confirm)."""

    model_config = ConfigDict(frozen=True)

    article_id: int
    variant_id: Optional[int] = None
    amount: int
    new_quantity: int
    occurred_at: datetime

    @property
    def name(self) -> str:
        return "StockDecremented"


class StockRestocked(BaseModel):
    """Stock came back (order cancelled/returned, goods received)."""

    model_config = ConfigDict(frozen=True)

    article_id: int
    amount: int
    new_quantity: int
    occurred_at: datetime

    @property
    def name(self) -> str:
        return "StockRestocked"


class StockAdjusted(BaseModel):
    """Stock set by an operator (admin edit, inventory count)."""

    model_config = ConfigDict(frozen=True)

    article_id: int
    delta: int
    new_quantity: int
    reason: str
    occurred_at: datetime

    @property
    def name(self) -> str:
        return "StockAdjusted"


class StockStatusChanged(BaseModel):
    """The derived availability label flipped."""

    model_config = ConfigDict(frozen=True)

    article_id: int
    old_status: str
    new_status: str
    occurred_at: datetime

    @property
    def name(self) -> str:
        return "StockStatusChanged"


class OutOfStockReached(BaseModel):
    """On-hand quantity hit zero."""

    model_config = ConfigDict(frozen=True)

    article_id: int
    occurred_at: datetime

    @property
    def name(self) -> str:
        return "OutOfStockReached"
