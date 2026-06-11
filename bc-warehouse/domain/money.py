"""Money — a value object representing an amount in a given currency.

OpenCart mapping: `price decimal(15,4)` on `oc_product`.
Inside the Warehouse BC this is a SNAPSHOT: authoritative pricing belongs
to the Pricing BC. No identity; equality by value; immutable.

Invariants:
  - amount_cents must be >= 0
  - currency must match ISO 4217 short form (three uppercase letters)
"""
import re

from pydantic import BaseModel, ConfigDict, field_validator

_ISO_4217_PATTERN = re.compile(r"^[A-Z]{3}$")


class Money(BaseModel):
    model_config = ConfigDict(frozen=True)

    amount_cents: int
    currency: str

    @field_validator("amount_cents")
    @classmethod
    def _non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("money: amount cents must be >= 0")
        return value

    @field_validator("currency")
    @classmethod
    def _iso_4217(cls, value: str) -> str:
        if not _ISO_4217_PATTERN.match(value):
            raise ValueError("money: currency must be ISO 4217 (three uppercase letters)")
        return value

    def as_decimal(self) -> float:
        """Amount in major units (e.g. EUR), for display; do not use for arithmetic."""
        return self.amount_cents / 100.0
