"""SKU — a value object representing a Stock Keeping Unit code.

OpenCart mapping: `model` / `sku` / `upc` on `oc_product`.
No identity; equality by value; validated on construction.
"""
import re

from pydantic import BaseModel, ConfigDict, field_validator

_SKU_PATTERN = re.compile(r"^[A-Z0-9-]{3,32}$")


class SKU(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str

    @field_validator("code")
    @classmethod
    def _valid_code(cls, value: str) -> str:
        if not _SKU_PATTERN.match(value):
            raise ValueError("sku: must match ^[A-Z0-9-]{3,32}$")
        return value

    def __str__(self) -> str:
        return self.code
