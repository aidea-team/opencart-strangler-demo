"""StockPolicy — a value object for how stock is managed.

OpenCart mapping: `subtract tinyint` (is stock tracked at all) and
`minimum` (low-stock threshold) on `oc_product`. In the monolith the
`subtract` rule is scattered across each raw UPDATE's
`WHERE subtract = '1'` clause; here it lives in one place.
"""
from pydantic import BaseModel, ConfigDict, field_validator


class StockPolicy(BaseModel):
    model_config = ConfigDict(frozen=True)

    subtract: bool
    minimum: int = 1

    @field_validator("minimum")
    @classmethod
    def _non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("stock policy: minimum must be >= 0")
        return value
