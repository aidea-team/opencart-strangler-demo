"""StockStatus — a value object for the displayed availability label.

OpenCart mapping: `stock_status_id` on `oc_product`. In the monolith,
`quantity` and `stock_status_id` are two columns set by different code
paths and can disagree. Here the status is ALWAYS derived from quantity
(see Article.stock_status, a computed property) — the two cannot diverge
by construction.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict


class StockStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: Literal["in_stock", "out_of_stock"]

    @classmethod
    def from_quantity(cls, quantity: int) -> "StockStatus":
        return cls(value="in_stock" if quantity > 0 else "out_of_stock")

    def __str__(self) -> str:
        return self.value
