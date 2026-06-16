"""Article — the aggregate root for the Warehouse domain.

OpenCart mapping: `oc_product` (`product_id`, `master_id` for variants).
The stockable item, and the only entry point: all stock changes go through
it, so the invariants live in one place instead of being scattered across
raw UPDATEs.

What is deliberately NOT here:
  - `description`: owned by the Catalog BC (`oc_product_description`).
    Warehouse holds only a projection (id, sku, name).
  - pricing rules: owned by the Pricing BC. `price` is a snapshot.
  - the order itself: owned by Orders; it *triggers* StockDecremented,
    it does not own stock.

The four invariants this aggregate enforces (the monolith does not):
  1. Stock is tracked only when policy.subtract is true; decrement and
     restock are no-ops otherwise.
  2. On-hand quantity never goes negative: oversell raises.
  3. stock_status is DERIVED from quantity (computed property); the two
     cannot disagree.
  4. Base and variant stock change inside one aggregate boundary, in one
     method call.
"""
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field, PrivateAttr, model_validator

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


class Article(BaseModel):
    id: int  # oc_product.product_id
    sku: SKU
    name: str  # projection from Catalog: Warehouse displays it, never edits it
    price: Money  # snapshot; authoritative pricing is the Pricing BC
    quantity: Quantity
    policy: StockPolicy
    variants: list[VariantStock] = Field(default_factory=list)

    # Facts the aggregate has recorded since it was loaded. The use case (or
    # repository) drains these after saving.
    _pending_events: list[DomainEvent] = PrivateAttr(default_factory=list)

    @model_validator(mode="after")
    def _invariants(self) -> "Article":
        if self.id <= 0:
            raise ValueError("article: id must be a positive int (oc_product.product_id)")
        if not self.name.strip():
            raise ValueError("article: name is required")
        return self

    @property
    def stock_status(self) -> StockStatus:
        """Invariant 3: always derived from quantity, never stored or set."""
        return StockStatus.from_quantity(self.quantity.value)

    @classmethod
    def new(
        cls,
        id: int,
        sku: SKU,
        name: str,
        price: Money,
        quantity: int,
        policy: StockPolicy,
        variants: Optional[list[VariantStock]] = None,
    ) -> "Article":
        """Construct a fresh Article aggregate, enforcing invariants."""
        return cls(
            id=id,
            sku=sku,
            name=name,
            price=price,
            quantity=Quantity(value=quantity),
            policy=policy,
            variants=variants or [],
        )

    def decrement_stock(self, amount: int, variant_id: Optional[int] = None) -> None:
        """The checkout decrement, owned by the aggregate.

        In the monolith this is two unguarded raw UPDATEs (base product and
        variant) with no transaction-level guarantee they agree. Here it is
        one method enforcing all four invariants.
        """
        if not self.policy.subtract:
            return  # invariant 1: stock is not tracked, decrement is a no-op

        old_status = self.stock_status

        new_quantity = self.quantity.decrease(amount)  # invariant 2: oversell raises
        new_variant_quantity = None
        variant = self._variant(variant_id) if variant_id is not None else None
        if variant is not None and variant.subtract:
            new_variant_quantity = variant.quantity.decrease(amount)

        # Both decreases validated; apply together (invariant 4).
        self.quantity = new_quantity
        if variant is not None and new_variant_quantity is not None:
            variant.quantity = new_variant_quantity

        now = datetime.now(timezone.utc)
        self._record_event(
            StockDecremented(
                article_id=self.id,
                variant_id=variant_id,
                amount=amount,
                new_quantity=self.quantity.value,
                occurred_at=now,
            )
        )
        if self.quantity.value == 0:
            self._record_event(OutOfStockReached(article_id=self.id, occurred_at=now))
        self._record_status_change(old_status, now)

    def restock(self, amount: int) -> None:
        """Stock coming back: order cancelled/returned, goods received."""
        if not self.policy.subtract:
            return  # invariant 1
        old_status = self.stock_status
        self.quantity = self.quantity.increase(amount)
        now = datetime.now(timezone.utc)
        self._record_event(
            StockRestocked(
                article_id=self.id,
                amount=amount,
                new_quantity=self.quantity.value,
                occurred_at=now,
            )
        )
        self._record_status_change(old_status, now)

    def adjust_stock(self, new_value: int, reason: str) -> None:
        """An operator sets the count directly (admin edit, inventory count)."""
        old_status = self.stock_status
        delta = new_value - self.quantity.value
        if delta == 0:
            return  # no-op, no event
        self.quantity = Quantity(value=new_value)
        now = datetime.now(timezone.utc)
        self._record_event(
            StockAdjusted(
                article_id=self.id,
                delta=delta,
                new_quantity=self.quantity.value,
                reason=reason,
                occurred_at=now,
            )
        )
        if self.quantity.value == 0:
            self._record_event(OutOfStockReached(article_id=self.id, occurred_at=now))
        self._record_status_change(old_status, now)

    def set_variant_quantity(self, variant_id: int, new_value: int) -> None:
        """Set one variant's count directly (per-counter; the base is untouched).

        The monolith tracks option-value stock as its own row, and the wrapper
        wraps that row's write separately, so the BC operates on the single
        counter. Variant-only operations are deliberately event-less: the event
        model is article-level.
        """
        self._variant(variant_id).quantity = Quantity(value=new_value)

    def decrement_variant(self, variant_id: int, amount: int) -> None:
        """Decrement one variant only (oversell raises; no-op when not tracked)."""
        variant = self._variant(variant_id)
        if not variant.subtract:
            return
        variant.quantity = variant.quantity.decrease(amount)

    def restock_variant(self, variant_id: int, amount: int) -> None:
        """Restock one variant only."""
        variant = self._variant(variant_id)
        if not variant.subtract:
            return
        variant.quantity = variant.quantity.increase(amount)

    def pending_events(self) -> list[DomainEvent]:
        """The events recorded by this aggregate since load.

        Callers (use case, repository) drain this after persistence.
        """
        return list(self._pending_events)

    def clear_pending_events(self) -> None:
        """Remove all recorded events. Called after publication."""
        self._pending_events = []

    def _variant(self, variant_id: int) -> VariantStock:
        for variant in self.variants:
            if variant.id == variant_id:
                return variant
        raise ValueError(f"article: unknown variant {variant_id}")

    def _record_status_change(self, old_status: StockStatus, now: datetime) -> None:
        new_status = self.stock_status
        if new_status != old_status:
            self._record_event(
                StockStatusChanged(
                    article_id=self.id,
                    old_status=old_status.value,
                    new_status=new_status.value,
                    occurred_at=now,
                )
            )

    def _record_event(self, event: DomainEvent) -> None:
        self._pending_events.append(event)
