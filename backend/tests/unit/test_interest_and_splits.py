from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from myportfolio.db.codec import from_row, to_row
from myportfolio.domain.fx import StaticFx
from myportfolio.domain.ledger import (
    Buy,
    Deposit,
    Interest,
    Sell,
    StockSplit,
    cash_balances,
    positions,
)
from myportfolio.domain.lots import FifoBook, replay_lots
from myportfolio.domain.money import Currency, Money

D = Decimal
USD = Currency.USD
DAY = date(2026, 1, 5)


def buy(quantity: int, price: str, on: date = DAY) -> Buy:
    return Buy("a", on, f"k{on}{quantity}", "AAA", D(quantity), D(price), USD, Money.of("0", USD))


class TestInterest:
    def test_it_credits_cash(self) -> None:
        entries = [
            Deposit("a", DAY, "d", Money.of("100", USD)),
            Interest("a", DAY, "i", Money.of("0.5", USD)),
        ]
        assert cash_balances(entries) == {("a", USD): D("100.5")}

    def test_it_must_be_positive(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            Interest("a", DAY, "i", Money.of("0", USD))


class TestSplit:
    def test_a_factor_of_one_or_less_than_zero_is_refused(self) -> None:
        for factor in (D(1), D(0), D(-2)):
            with pytest.raises(ValueError, match="split factor"):
                StockSplit("a", DAY, "s", "AAA", factor)

    def test_holdings_are_multiplied_and_cash_is_untouched(self) -> None:
        entries = [buy(10, "100"), StockSplit("a", date(2026, 2, 1), "s", "AAA", D(2))]
        assert positions(entries) == {("a", "AAA"): D(20)}
        assert cash_balances(entries) == {("a", USD): D(-1000)}

    def test_a_split_before_any_purchase_changes_nothing(self) -> None:
        assert positions([StockSplit("a", DAY, "s", "AAA", D(2))]) == {}

    def test_a_reverse_split_divides(self) -> None:
        entries = [buy(10, "100"), StockSplit("a", date(2026, 2, 1), "s", "AAA", D("0.1"))]
        assert positions(entries) == {("a", "AAA"): D(1)}

    def test_open_lots_keep_their_cost_and_sales_use_the_new_price(self) -> None:
        fx = StaticFx({USD: {date(2025, 1, 1): D(4)}})
        entries = [
            buy(10, "100"),
            StockSplit("a", date(2026, 2, 1), "s", "AAA", D(2)),
            Sell("a", date(2026, 3, 1), "x", "AAA", D(5), D(60), USD, Money.of("0", USD)),
        ]
        replay = replay_lots(entries, fx)
        (lot,) = replay.books[("a", "AAA")].open_lots
        assert (lot.quantity, lot.price, lot.cost_native) == (D(15), D(50), D(750))
        (part,) = replay.realized
        assert (part.quantity, part.buy_price, part.sell_price) == (D(5), D(50), D(60))

    def test_a_split_for_an_unknown_book_is_ignored(self) -> None:
        fx = StaticFx({USD: {date(2025, 1, 1): D(4)}})
        replay = replay_lots([StockSplit("a", DAY, "s", "AAA", D(2))], fx)
        assert replay.books == {}

    @given(quantity=st.integers(1, 1000), factor=st.sampled_from([2, 4, 5, 10]))
    def test_the_cost_of_a_lot_never_changes(self, quantity: int, factor: int) -> None:
        book = FifoBook("a", "AAA", USD)
        book.buy(DAY, D(quantity), D("123.45"), D(0), D(1))
        before = book.open_lots[0].cost_native
        book.split(D(factor))
        assert book.open_lots[0].cost_native == before
        assert book.quantity == quantity * factor


class TestStorage:
    @pytest.mark.parametrize(
        "entry",
        [
            Interest("a", DAY, "i", Money.of("0.5", USD)),
            StockSplit("a", DAY, "s", "AAA", D(2)),
        ],
    )
    def test_the_new_entries_round_trip_through_the_database_codec(
        self, entry: Interest | StockSplit
    ) -> None:
        assert from_row(to_row(entry)) == entry
