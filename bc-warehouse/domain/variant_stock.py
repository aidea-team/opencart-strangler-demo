"""VariantStock — an entity within the Article aggregate.

OpenCart mapping: `oc_product_option_value` (`product_option_value_id`,
`quantity`, `subtract`) — per-variant stock (size/colour), the second place
the monolith decrements at checkout (catalog/controller/checkout, the
variant UPDATE next to the base-product one).

Has its own identity and lifecycle, but only exists inside an Article:
it is loaded and saved via the root, and its stock changes only through
the root's methods.
"""
from pydantic import BaseModel, field_validator

from .quantity import Quantity


class VariantStock(BaseModel):
    id: int  # oc_product_option_value.product_option_value_id
    quantity: Quantity
    subtract: bool

    @field_validator("id")
    @classmethod
    def _positive_id(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("variant stock: id must be a positive int")
        return value
