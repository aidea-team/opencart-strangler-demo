"""Quantity — a value object for an on-hand stock count.

OpenCart mapping: the bare `quantity int` column on `oc_product`.
The column allows anything; this VO is where "stock never goes negative"
becomes a rule instead of a hope (in the monolith,
`quantity = quantity - X` runs unguarded and oversell is silently possible).
"""
from pydantic import BaseModel, ConfigDict, field_validator


class Quantity(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: int

    @field_validator("value")
    @classmethod
    def _non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("quantity: must be >= 0")
        return value

    def decrease(self, amount: int) -> "Quantity":
        """A new Quantity reduced by amount. Raises on oversell."""
        if amount <= 0:
            raise ValueError("quantity: decrease amount must be > 0")
        if amount > self.value:
            raise ValueError("quantity: stock cannot go below zero (oversell)")
        return Quantity(value=self.value - amount)

    def increase(self, amount: int) -> "Quantity":
        """A new Quantity raised by amount."""
        if amount <= 0:
            raise ValueError("quantity: increase amount must be > 0")
        return Quantity(value=self.value + amount)
