"""Domain tests: value objects and, above all, the four aggregate invariants."""
import pytest

from domain.article import Article
from domain.money import Money
from domain.quantity import Quantity
from domain.sku import SKU
from domain.stock_policy import StockPolicy
from domain.variant_stock import VariantStock


def make_article(quantity=7, subtract=True, variants=None) -> Article:
    return Article.new(
        id=42,
        sku=SKU(code="CANON-EOS-5D"),
        name="Canon EOS 5D",
        price=Money(amount_cents=11000, currency="USD"),
        quantity=quantity,
        policy=StockPolicy(subtract=subtract),
        variants=variants,
    )


def make_variant(id=226, quantity=3, subtract=True) -> VariantStock:
    return VariantStock(id=id, quantity=Quantity(value=quantity), subtract=subtract)


class TestValueObjects:
    def test_sku_valid(self):
        assert str(SKU(code="ABC-123")) == "ABC-123"

    @pytest.mark.parametrize("code", ["ab", "lowercase", "WITH SPACE", ""])
    def test_sku_invalid_rejected(self, code):
        with pytest.raises(ValueError):
            SKU(code=code)

    def test_money_guards(self):
        assert Money(amount_cents=1999, currency="EUR").as_decimal() == 19.99
        with pytest.raises(ValueError):
            Money(amount_cents=-1, currency="EUR")
        with pytest.raises(ValueError):
            Money(amount_cents=100, currency="euro")

    def test_quantity_never_negative(self):
        with pytest.raises(ValueError):
            Quantity(value=-1)

    def test_quantity_decrease_oversell_raises(self):
        with pytest.raises(ValueError, match="oversell"):
            Quantity(value=2).decrease(3)

    def test_quantity_operations_return_new_values(self):
        q = Quantity(value=5)
        assert q.decrease(2).value == 3
        assert q.increase(2).value == 7
        assert q.value == 5  # immutable

    def test_stock_policy_minimum_guard(self):
        with pytest.raises(ValueError):
            StockPolicy(subtract=True, minimum=-1)


class TestInvariant1_StockTrackedOnlyWhenSubtract:
    def test_decrement_is_noop_when_not_tracked(self):
        article = make_article(quantity=5, subtract=False)
        article.decrement_stock(3)
        assert article.quantity.value == 5
        assert article.pending_events() == []

    def test_restock_is_noop_when_not_tracked(self):
        article = make_article(quantity=5, subtract=False)
        article.restock(3)
        assert article.quantity.value == 5
        assert article.pending_events() == []


class TestInvariant2_NeverBelowZero:
    def test_oversell_raises_and_leaves_state_unchanged(self):
        article = make_article(quantity=2)
        with pytest.raises(ValueError, match="oversell"):
            article.decrement_stock(3)
        assert article.quantity.value == 2
        assert article.pending_events() == []


class TestInvariant3_StatusDerivedFromQuantity:
    def test_status_is_derived(self):
        assert make_article(quantity=1).stock_status.value == "in_stock"
        assert make_article(quantity=0).stock_status.value == "out_of_stock"

    def test_reaching_zero_flips_status_and_records_events(self):
        article = make_article(quantity=1)
        article.decrement_stock(1)
        names = [e.name for e in article.pending_events()]
        assert names == ["StockDecremented", "OutOfStockReached", "StockStatusChanged"]

    def test_restock_flips_status_back(self):
        article = make_article(quantity=0)
        article.restock(4)
        names = [e.name for e in article.pending_events()]
        assert names == ["StockRestocked", "StockStatusChanged"]
        assert article.stock_status.value == "in_stock"

    def test_no_status_event_when_status_does_not_flip(self):
        article = make_article(quantity=5)
        article.decrement_stock(1)
        names = [e.name for e in article.pending_events()]
        assert names == ["StockDecremented"]


class TestInvariant4_BaseAndVariantTogether:
    def test_variant_decrement_updates_both(self):
        variant = make_variant(quantity=3)
        article = make_article(quantity=7, variants=[variant])
        article.decrement_stock(2, variant_id=226)
        assert article.quantity.value == 5
        assert variant.quantity.value == 1

    def test_variant_with_subtract_off_only_updates_base(self):
        variant = make_variant(quantity=3, subtract=False)
        article = make_article(quantity=7, variants=[variant])
        article.decrement_stock(2, variant_id=226)
        assert article.quantity.value == 5
        assert variant.quantity.value == 3

    def test_variant_oversell_leaves_base_unchanged(self):
        variant = make_variant(quantity=1)
        article = make_article(quantity=7, variants=[variant])
        with pytest.raises(ValueError, match="oversell"):
            article.decrement_stock(2, variant_id=226)
        assert article.quantity.value == 7
        assert variant.quantity.value == 1

    def test_unknown_variant_raises(self):
        article = make_article(quantity=7, variants=[make_variant(id=226)])
        with pytest.raises(ValueError, match="unknown variant"):
            article.decrement_stock(1, variant_id=999)


class TestAggregateBasics:
    def test_new_article_invariants(self):
        with pytest.raises(ValueError):
            Article.new(
                id=0,
                sku=SKU(code="ABC-123"),
                name="x",
                price=Money(amount_cents=1, currency="EUR"),
                quantity=1,
                policy=StockPolicy(subtract=True),
            )
        with pytest.raises(ValueError):
            Article.new(
                id=1,
                sku=SKU(code="ABC-123"),
                name="  ",
                price=Money(amount_cents=1, currency="EUR"),
                quantity=1,
                policy=StockPolicy(subtract=True),
            )

    def test_adjust_stock_records_delta_and_reason(self):
        article = make_article(quantity=5)
        article.adjust_stock(8, reason="inventory count")
        events = article.pending_events()
        assert events[0].name == "StockAdjusted"
        assert events[0].delta == 3
        assert events[0].reason == "inventory count"

    def test_adjust_stock_same_value_is_noop(self):
        article = make_article(quantity=5)
        article.adjust_stock(5, reason="inventory count")
        assert article.pending_events() == []

    def test_clear_pending_events(self):
        article = make_article(quantity=5)
        article.decrement_stock(1)
        article.clear_pending_events()
        assert article.pending_events() == []
