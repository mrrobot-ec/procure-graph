"""Money arithmetic: exact, currency-safe, property-tested (design/07 §5)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from procuregraph.domain.shared.errors import CurrencyMismatchError, InvalidCurrencyError
from procuregraph.domain.shared.money import USD, Money

amounts = st.integers(min_value=-(10**12), max_value=10**12)


def usd(amount: int) -> Money:
    return Money(amount, USD)


class TestConstruction:
    def test_holds_amount_and_currency(self) -> None:
        money = Money(1250, "USD")
        assert money.amount_minor == 1250
        assert money.currency == "USD"

    def test_zero_factory(self) -> None:
        assert Money.zero("USD") == Money(0, "USD")

    @pytest.mark.parametrize("currency", ["", "US", "USDX", "usd", "U$D", "12A"])
    def test_rejects_malformed_currency(self, currency: str) -> None:
        with pytest.raises(InvalidCurrencyError) as exc:
            Money(100, currency)
        assert exc.value.currency == currency

    def test_negative_amounts_are_representable(self) -> None:
        assert usd(-500).is_negative

    def test_sign_properties(self) -> None:
        assert usd(1).is_positive
        assert not usd(0).is_positive
        assert not usd(-1).is_positive
        assert not usd(0).is_negative


class TestArithmetic:
    def test_addition(self) -> None:
        assert usd(300) + usd(45) == usd(345)

    def test_subtraction(self) -> None:
        assert usd(300) - usd(45) == usd(255)

    def test_comparisons(self) -> None:
        assert usd(1) < usd(2)
        assert usd(2) <= usd(2)
        assert usd(3) > usd(2)
        assert usd(3) >= usd(3)
        assert not usd(2) < usd(1)
        assert not usd(3) <= usd(2)
        assert not usd(2) > usd(3)
        assert not usd(2) >= usd(3)

    def test_equality_across_currencies_is_false_not_an_error(self) -> None:
        assert Money(5, "USD") != Money(5, "EUR")


class TestCrossCurrencyRefusal:
    @pytest.mark.parametrize(
        "operation",
        [
            lambda a, b: a + b,
            lambda a, b: a - b,
            lambda a, b: a < b,
            lambda a, b: a <= b,
            lambda a, b: a > b,
            lambda a, b: a >= b,
        ],
        ids=["add", "sub", "lt", "le", "gt", "ge"],
    )
    def test_every_operation_refuses_mixed_currencies(self, operation) -> None:
        with pytest.raises(CurrencyMismatchError) as exc:
            operation(Money(1, "USD"), Money(1, "EUR"))
        assert exc.value.left == "USD"
        assert exc.value.right == "EUR"


class TestProperties:
    @given(a=amounts, b=amounts)
    def test_addition_is_commutative(self, a: int, b: int) -> None:
        assert usd(a) + usd(b) == usd(b) + usd(a)

    @given(a=amounts, b=amounts, c=amounts)
    def test_addition_is_associative(self, a: int, b: int, c: int) -> None:
        assert (usd(a) + usd(b)) + usd(c) == usd(a) + (usd(b) + usd(c))

    @given(a=amounts, b=amounts)
    def test_add_then_subtract_round_trips(self, a: int, b: int) -> None:
        assert usd(a) + usd(b) - usd(b) == usd(a)

    @given(a=amounts)
    def test_zero_is_the_additive_identity(self, a: int) -> None:
        assert usd(a) + Money.zero(USD) == usd(a)

    @given(a=amounts, b=amounts)
    def test_comparisons_agree_with_integer_comparisons(self, a: int, b: int) -> None:
        assert (usd(a) < usd(b)) == (a < b)
        assert (usd(a) <= usd(b)) == (a <= b)
        assert (usd(a) > usd(b)) == (a > b)
        assert (usd(a) >= usd(b)) == (a >= b)
        assert (usd(a) == usd(b)) == (a == b)

    @given(a=amounts, b=amounts)
    def test_arithmetic_matches_integer_arithmetic(self, a: int, b: int) -> None:
        assert (usd(a) + usd(b)).amount_minor == a + b
        assert (usd(a) - usd(b)).amount_minor == a - b
