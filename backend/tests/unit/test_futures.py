from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from myportfolio.domain.futures import (
    FutureBook,
    replay_futures,
    unrealized_future,
)
from myportfolio.domain.fx import StaticFx
from myportfolio.domain.ledger import Deposit, FutureTrade
from myportfolio.domain.money import Currency, Money

D = Decimal
PLN = Currency.PLN
D1, D2, D3 = date(2026, 9, 21), date(2026, 10, 5), date(2026, 11, 2)


def book() -> FutureBook:
    return FutureBook("f", "FXZ26", PLN, D(10))


class TestUnrealized:
    """Open 3 contracts @ 100 (multiplier 10), commission 12; price now 104.

    unrealized = (104 - 100) * 3 * 10 = 120      notional = 104 * 3 * 10 = 3120
    margin at 10% = 312                           fees = 12
    """

    def make(self):  # type: ignore[no-untyped-def]
        b = book()
        b.open(D1, 3, D(100), D(12), D(1))
        return unrealized_future(b.open_lots, D(104), D(1), D("0.10"))

    def test_values(self) -> None:
        u = self.make()
        assert u.contracts == 3
        assert u.unrealized_pl_pln == D(120)
        assert u.notional_pln == D(3120)
        assert u.margin_pln == D(312)
        assert u.fees_pln == D(12)
        assert u.avg_entry_price == D(100)

    def test_no_price_move_means_no_result(self) -> None:
        b = book()
        b.open(D1, 2, D(100), D(0), D(1))
        assert unrealized_future(b.open_lots, D(100), D(1), D("0.1")).unrealized_pl_pln == 0

    def test_a_falling_price_is_a_loss_and_the_average_entry_is_by_contracts(self) -> None:
        b = book()
        b.open(D1, 1, D(100), D(0), D(1))
        b.open(D2, 3, D(120), D(0), D(1))
        u = unrealized_future(b.open_lots, D(110), D(1), D("0.1"))
        assert u.avg_entry_price == D(115)  # (1*100 + 3*120) / 4
        assert u.unrealized_pl_pln == D(-200)  # (110-100)*1*10 + (110-120)*3*10

    def test_valuing_nothing_is_an_error(self) -> None:
        with pytest.raises(ValueError, match="no open lots"):
            unrealized_future((), D(1), D(1), D("0.1"))

    def test_a_foreign_currency_contract_is_converted_at_the_valuation_rate(self) -> None:
        b = FutureBook("f", "EUR1", Currency.EUR, D(5))
        b.open(D1, 2, D(100), D(0), D("4.0"))
        u = unrealized_future(b.open_lots, D(103), D("4.5"), D("0.1"))
        assert u.unrealized_pl_pln == (D(103) - D(100)) * 2 * 5 * D("4.5")


class TestClose:
    def test_hand_computed_partial_close(self) -> None:
        # open 3 @ 100 (commission 12), close 1 @ 110 (commission 4), multiplier 10
        b = book()
        b.open(D1, 3, D(100), D(12), D(1))
        (part,) = b.close(D2, 1, D(110), D(4), D(1))
        assert part.gross_pl_pln == D(100)  # (110 - 100) * 1 * 10
        assert part.fees_pln == D(8)  # 12 * 1/3 + 4
        assert part.total_pl_pln == D(92)
        assert part.contracts == 1
        assert part.holding_days == (D2 - D1).days
        assert b.contracts == 2
        assert b.open_lots[0].commission == D(8)

    def test_oldest_lot_is_closed_first(self) -> None:
        b = book()
        b.open(D1, 2, D(100), D(0), D(1))
        b.open(D2, 2, D(110), D(0), D(1))
        parts = b.close(D3, 3, D(120), D(0), D(1))
        assert [(p.contracts, p.entry_price, p.gross_pl_pln) for p in parts] == [
            (2, D(100), D(400)),
            (1, D(110), D(100)),
        ]
        assert [lot.contracts for lot in b.open_lots] == [1]

    def test_closing_more_than_open_is_an_error(self) -> None:
        b = book()
        b.open(D1, 1, D(100), D(0), D(1))
        with pytest.raises(ValueError, match="more than"):
            b.close(D2, 2, D(100), D(0), D(1))

    def test_closing_everything_empties_the_book(self) -> None:
        b = book()
        b.open(D1, 2, D(100), D(2), D(1))
        b.close(D2, 2, D(101), D(2), D(1))
        assert b.open_lots == ()
        assert b.contracts == 0

    @given(
        st.lists(st.integers(1, 20), min_size=1, max_size=5),
        st.data(),
    )
    def test_closed_contracts_and_commissions_are_conserved(
        self, sizes: list[int], data: st.DataObject
    ) -> None:
        b = book()
        for index, size in enumerate(sizes):
            b.open(date(2026, 1, 1 + index), size, D(100 + index), D("3.00"), D(1))
        quantity = data.draw(st.integers(1, sum(sizes)))
        parts = b.close(date(2026, 6, 1), quantity, D(130), D("2.00"), D(1))
        assert sum(p.contracts for p in parts) == quantity
        assert b.contracts == sum(sizes) - quantity
        opened_fees = D("3.00") * len(sizes)
        left = sum((lot.commission for lot in b.open_lots), D(0))
        taken = sum((p.open_commission for p in parts), D(0))
        assert taken + left == opened_fees
        assert sum(p.close_commission for p in parts) == D("2.00")


class TestReplay:
    def trade(
        self, side: str, day: date, contracts: int, price: str, account: str = "f"
    ) -> FutureTrade:
        return FutureTrade(
            account, day, "k", "FXZ26", side, contracts, D(price), D(10), PLN, Money.of("4", PLN)
        )

    def test_books_per_account_and_symbol_and_realized_parts(self) -> None:
        entries = [
            Deposit("f", D1, "d", Money.of("1000", PLN)),  # ignored
            self.trade("open", D1, 3, "100"),
            self.trade("open", D1, 2, "100", account="g"),
            self.trade("close", D2, 1, "110"),
        ]
        result = replay_futures(entries, StaticFx({}))
        assert result.books[("f", "FXZ26")].contracts == 2
        assert result.books[("g", "FXZ26")].contracts == 2
        assert [p.gross_pl_pln for p in result.realized] == [D(100)]

    def test_a_foreign_contract_uses_the_rate_before_the_trade_day(self) -> None:
        fx = StaticFx({Currency.EUR: {date(2026, 9, 18): D("4.0"), date(2026, 10, 1): D("4.4")}})
        eur_open = FutureTrade(
            "f", D1, "k1", "E", "open", 1, D(100), D(5), Currency.EUR, Money.of("0", Currency.EUR)
        )
        eur_close = FutureTrade(
            "f", D2, "k2", "E", "close", 1, D(110), D(5), Currency.EUR, Money.of("0", Currency.EUR)
        )
        result = replay_futures([eur_open, eur_close], fx)
        assert result.realized[0].gross_pl_pln == D(50) * D("4.4")  # close on 5.10: rate of 1.10
