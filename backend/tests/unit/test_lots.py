from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from myportfolio.domain.fx import StaticFx
from myportfolio.domain.ledger import Buy, Deposit, Sell
from myportfolio.domain.lots import FifoBook, Unrealized, replay_lots, unrealized
from myportfolio.domain.money import Currency, Money

D = Decimal
USD, PLN = Currency.USD, Currency.PLN
D1, D2, D3 = date(2026, 1, 5), date(2026, 2, 5), date(2026, 3, 5)


def book() -> FifoBook:
    return FifoBook("a", "AAA", USD)


class TestUnrealizedSplit:
    """Hand-computed: buy 10 @ 100 USD, commission 1 USD, fx 4.0. Now price 110, fx 4.2.

    cost_pln = (10*100 + 1) * 4.0 = 4004      value_pln = 10*110 * 4.2 = 4620
    instrument = (110-100)*10*4.0 = 400        fx = 110*10*(4.2-4.0) = 220      fees = 1*4.0 = 4
    total = 4620 - 4004 = 616 = 400 + 220 - 4
    """

    def make(self) -> Unrealized:
        b = book()
        b.buy(D1, D(10), D(100), D(1), D(4))
        return unrealized(b.open_lots[0], D(110), D("4.2"))

    def test_values(self) -> None:
        u = self.make()
        assert u.cost_pln == D(4004)
        assert u.value_pln == D(4620)
        assert u.value_native == D(1100)

    def test_split(self) -> None:
        u = self.make()
        assert (u.instrument_pl_pln, u.fx_pl_pln, u.fees_pln) == (D(400), D(220), D(4))
        assert u.total_pl_pln == D(616)

    def test_identity_total_equals_instrument_plus_fx_minus_fees(self) -> None:
        u = self.make()
        assert (
            u.total_pl_pln
            == u.instrument_pl_pln + u.fx_pl_pln - u.fees_pln
            == u.value_pln - u.cost_pln
        )

    def test_a_pln_instrument_has_no_fx_effect(self) -> None:
        b = FifoBook("a", "PLN1", PLN)
        b.buy(D1, D(5), D(20), D(2), D(1))
        u = unrealized(b.open_lots[0], D(25), D(1))
        assert u.fx_pl_pln == 0
        assert u.total_pl_pln == D(5 * 25 - (5 * 20 + 2))


class TestFifoSale:
    """Continuing the example: sell 4 @ 120 USD, commission 2, fx 4.5.

    buy commission share = 1 * 4/10 = 0.4;  cost_pln = (4*100 + 0.4) * 4 = 1601.6
    proceeds_pln = (4*120 - 2) * 4.5 = 2151
    instrument = (120-100)*4*4 = 320   fx = 120*4*(4.5-4) = 240   fees = 0.4*4 + 2*4.5 = 10.6
    total = 2151 - 1601.6 = 549.4 = 320 + 240 - 10.6
    """

    def test_split_of_a_partial_sale(self) -> None:
        b = book()
        b.buy(D1, D(10), D(100), D(1), D(4))
        (part,) = b.sell(D2, D(4), D(120), D(2), D("4.5"))
        assert part.cost_pln == D("1601.6")
        assert part.proceeds_pln == D(2151)
        assert (part.instrument_pl_pln, part.fx_pl_pln, part.fees_pln) == (
            D(320),
            D(240),
            D("10.6"),
        )
        assert part.total_pl_pln == D("549.4")
        assert part.holding_days == (D2 - D1).days

    def test_the_remaining_lot_keeps_its_share_of_the_commission(self) -> None:
        b = book()
        b.buy(D1, D(10), D(100), D(1), D(4))
        b.sell(D2, D(4), D(120), D(2), D("4.5"))
        (lot,) = b.open_lots
        assert lot.quantity == D(6)
        assert lot.commission == D("0.6")
        assert lot.acquired == D1

    def test_oldest_lots_are_consumed_first(self) -> None:
        b = book()
        b.buy(D1, D(10), D(100), D(0), D(4))
        b.buy(D2, D(10), D(120), D(0), D(4))
        parts = b.sell(D3, D(15), D(130), D(0), D(4))
        assert [(p.quantity, p.buy_price) for p in parts] == [(D(10), D(100)), (D(5), D(120))]
        assert [(lot.quantity, lot.price) for lot in b.open_lots] == [(D(5), D(120))]

    def test_selling_more_than_held_is_an_error(self) -> None:
        b = book()
        b.buy(D1, D(5), D(100), D(0), D(4))
        with pytest.raises(ValueError, match="more than"):
            b.sell(D2, D(6), D(100), D(0), D(4))

    def test_selling_everything_empties_the_book(self) -> None:
        b = book()
        b.buy(D1, D(5), D(100), D(1), D(4))
        b.sell(D2, D(5), D(100), D(1), D(4))
        assert b.open_lots == ()
        assert b.quantity == 0


class TestProperties:
    @given(
        st.lists(
            st.tuples(
                st.integers(1, 50),
                st.decimals(D("1"), D("500"), places=2),
                st.decimals(D("0"), D("5"), places=2),
                st.decimals(D("2"), D("6"), places=4),
            ),
            min_size=1,
            max_size=6,
        ),
        st.data(),
    )
    def test_realized_split_identity_and_conservation(
        self, buys: list[tuple[int, Decimal, Decimal, Decimal]], data: st.DataObject
    ) -> None:
        b = book()
        for index, (qty, price, commission, rate) in enumerate(buys):
            b.buy(date(2026, 1, 1 + index), D(qty), price, commission, rate)
        total = sum(D(qty) for qty, *_ in buys)
        sell_qty = D(data.draw(st.integers(1, int(total))))
        sell_price = data.draw(st.decimals(D("1"), D("500"), places=2))
        sell_commission = data.draw(st.decimals(D("0"), D("5"), places=2))
        sell_rate = data.draw(st.decimals(D("2"), D("6"), places=4))

        parts = b.sell(date(2026, 6, 1), sell_qty, sell_price, sell_commission, sell_rate)

        assert sum(p.quantity for p in parts) == sell_qty
        assert b.quantity == total - sell_qty
        assert sum(p.sell_commission for p in parts) == sell_commission  # allocated exactly
        assert sum(p.buy_commission for p in parts) + sum(
            lot.commission for lot in b.open_lots
        ) == sum(c for _, _, c, _ in buys)  # nothing created or lost
        for p in parts:
            assert p.total_pl_pln == p.proceeds_pln - p.cost_pln
            assert p.total_pl_pln == p.instrument_pl_pln + p.fx_pl_pln - p.fees_pln

    @given(
        st.integers(2, 100),
        st.decimals(D("1"), D("500"), places=2),
        st.decimals(D("1"), D("500"), places=2),
        st.decimals(D("2"), D("6"), places=4),
    )
    def test_splitting_a_sale_in_two_does_not_change_the_total_realized_pl(
        self, quantity: int, buy_price: Decimal, sell_price: Decimal, rate: Decimal
    ) -> None:
        def total(split: int | None) -> Decimal:
            b = book()
            b.buy(D1, D(quantity), buy_price, D(0), D("4.0"))
            sizes = [quantity] if split is None else [split, quantity - split]
            return sum(
                (p.total_pl_pln for s in sizes for p in b.sell(D2, D(s), sell_price, D(0), rate)),
                D(0),
            )

        assert total(None) == total(quantity // 2)

    @given(
        st.integers(1, 100),
        st.decimals(D("1"), D("500"), places=2),
        st.decimals(D("0"), D("5"), places=2),
        st.decimals(D("2"), D("6"), places=4),
        st.decimals(D("1"), D("500"), places=2),
        st.decimals(D("2"), D("6"), places=4),
    )
    def test_unrealized_identity(
        self,
        qty: int,
        price: Decimal,
        commission: Decimal,
        rate: Decimal,
        now: Decimal,
        now_fx: Decimal,
    ) -> None:
        b = book()
        b.buy(D1, D(qty), price, commission, rate)
        u = unrealized(b.open_lots[0], now, now_fx)
        assert u.total_pl_pln == u.instrument_pl_pln + u.fx_pl_pln - u.fees_pln


class TestReplay:
    def fx(self) -> StaticFx:
        return StaticFx({USD: {date(2025, 12, 1): D("4.0"), date(2026, 3, 1): D("4.5")}})

    def entries(self) -> list[Buy | Sell | Deposit]:
        return [
            Deposit("a", D1, "k0", Money.of("5000", USD)),
            Buy("a", D2, "k1", "AAA", D(10), D(100), USD, Money.of("1", USD)),
            Buy("b", D2, "k2", "AAA", D(3), D(90), USD, Money.of("0", USD)),
            Sell("a", D3, "k3", "AAA", D(4), D(120), USD, Money.of("2", USD)),
        ]

    def test_books_are_kept_per_account_and_symbol(self) -> None:
        result = replay_lots(self.entries(), self.fx())
        assert result.books[("a", "AAA")].quantity == D(6)
        assert result.books[("b", "AAA")].quantity == D(3)

    def test_the_rate_before_the_trade_day_is_applied(self) -> None:
        result = replay_lots(self.entries(), self.fx())
        lot = result.books[("a", "AAA")].open_lots[0]
        assert lot.fx_rate == D("4.0")  # buy on 5.2.2026: the last rate before is 1.12.2025
        (part,) = result.realized
        assert part.sell_fx == D("4.5")  # sale on 5.3.2026: the last rate before it is 1.3.2026

    def test_non_trade_entries_are_ignored(self) -> None:
        assert len(replay_lots(self.entries(), self.fx()).realized) == 1

    def test_oversold_ledgers_are_rejected(self) -> None:
        bad = [Sell("a", D1, "k", "AAA", D(1), D(1), USD, Money.of("0", USD))]
        with pytest.raises(ValueError, match="more than"):
            replay_lots(bad, self.fx())
