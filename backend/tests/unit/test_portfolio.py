from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from myportfolio.domain.fx import StaticFx
from myportfolio.domain.ledger import (
    Account,
    AccountKind,
    Buy,
    Deposit,
    Dividend,
    FutureTrade,
    Sell,
    Withdrawal,
)
from myportfolio.domain.money import Currency, Money
from myportfolio.domain.portfolio import (
    InstrumentInfo,
    PositionValuation,
    Sleeve,
    default_sleeve,
    value_portfolio,
)

D = Decimal
USD, PLN = Currency.USD, Currency.PLN
JAN, FEB, MAR = date(2026, 1, 5), date(2026, 2, 5), date(2026, 3, 5)


def m(amount: str, currency: Currency) -> Money:
    return Money.of(amount, currency)


ACCOUNTS = (
    Account("usd", "Konto USD", "xtb", AccountKind.TAXABLE, USD),
    Account("pln", "Konto PLN", "xtb", AccountKind.TAXABLE, PLN),
)
INSTRUMENTS = {
    "AAA": InstrumentInfo("AAA", "Alpha Inc", "stock", USD, Sleeve.SATELLITE),
    "ETF": InstrumentInfo("ETF", "World ETF", "etf", PLN, Sleeve.CORE),
    "FUT": InstrumentInfo("FUT", "Index future", "future", PLN, Sleeve.CONTRACTS, D(10)),
}
FX = StaticFx(
    {USD: {date(2026, 1, 2): D("4.0"), date(2026, 2, 2): D("4.2"), date(2026, 3, 2): D("4.5")}}
)


class Prices:
    def __init__(self, table: dict[str, str]) -> None:
        self.table = table

    def price(self, symbol: str, day: date) -> Decimal:
        return D(self.table[symbol])


def entries() -> list[Deposit | Buy | Sell | Dividend]:
    return [
        Deposit("usd", JAN, "k1", m("2000", USD)),
        Deposit("pln", JAN, "k2", m("5000", PLN)),
        Buy("usd", JAN, "k3", "AAA", D(10), D(100), USD, m("1", USD)),
        Buy("pln", FEB, "k4", "ETF", D(20), D(50), PLN, m("2", PLN)),
        Sell("usd", MAR, "k5", "AAA", D(4), D(120), USD, m("2", USD)),
    ]


def value(as_of: date = date(2026, 3, 10), prices: dict[str, str] | None = None):  # type: ignore[no-untyped-def]
    return value_portfolio(
        entries(), ACCOUNTS, INSTRUMENTS, Prices(prices or {"AAA": "110", "ETF": "55"}), FX, as_of
    )


class TestHandComputedPortfolio:
    """as of 10.3.2026 (USD rate on or before: 4.5), AAA at 110 USD, ETF at 55 PLN.

    AAA: bought 10 @ 100 (+1 commission) with fx 4.0, sold 4 @ 120 (+2) with fx 4.5 -> 6 left.
      remaining cost = (6*100 + 0.6) * 4.0 = 2402.4 PLN;  value = 6 * 110 * 4.5 = 2970 PLN
      unrealized = 567.6 = instrument 6*10*4 = 240 + fx 110*6*0.5 = 330 - fees 0.6*4 = 2.4
    ETF: 20 @ 50 (+2) = 1002 PLN cost; value 20 * 55 = 1100 PLN; unrealized = 98
    Cash USD account: 2000 - 1001 + (480 - 2) = 1477 USD -> 6646.5 PLN
    Cash PLN account: 5000 - 1002 = 3998 PLN
    """

    def test_position_values_and_pl(self) -> None:
        positions = {p.symbol: p for p in value().positions}
        aaa, etf = positions["AAA"], positions["ETF"]
        assert (aaa.quantity, aaa.value_pln, aaa.cost_pln) == (D(6), D(2970), D("2402.4"))
        assert aaa.unrealized_pl_pln == D("567.6")
        assert (aaa.instrument_pl_pln, aaa.fx_pl_pln, aaa.fees_pln) == (D(240), D(330), D("2.4"))
        assert (etf.value_pln, etf.cost_pln, etf.unrealized_pl_pln) == (D(1100), D(1002), D(98))
        assert aaa.price == D(110)
        assert aaa.avg_cost_native == D("100.1")  # (6*100 + 0.6) / 6

    def test_cash_is_valued_at_the_valuation_day_rate(self) -> None:
        cash = {(c.account_id, c.currency): c for c in value().cash}
        assert cash[("usd", USD)].amount == D(1477)
        assert cash[("usd", USD)].value_pln == D("6646.5")
        assert cash[("pln", PLN)].value_pln == D(3998)

    def test_totals(self) -> None:
        v = value()
        assert v.positions_value_pln == D(4070)
        assert v.cash_value_pln == D("10644.5")
        assert v.total_value_pln == D("14714.5")
        assert v.unrealized_pl_pln == D("665.6")

    def test_realized_result_of_the_sale(self) -> None:
        # sold 4: cost (400 + 0.4)*4.0 = 1601.6; proceeds (480 - 2)*4.5 = 2151; total 549.4
        realized = value().realized
        assert realized.total_pl_pln == D("549.4")
        assert (realized.instrument_pl_pln, realized.fx_pl_pln) == (D(320), D(240))
        assert realized.fees_pln == D("10.6")  # 0.4*4.0 + 2*4.5
        assert realized.count == 1

    def test_sleeves_and_accounts_add_up_to_the_total(self) -> None:
        v = value()
        assert v.by_sleeve[Sleeve.SATELLITE].value_pln == D(2970)
        assert v.by_sleeve[Sleeve.CORE].value_pln == D(1100)
        assert sum((s.value_pln for s in v.by_sleeve.values()), D(0)) == v.positions_value_pln
        assert sum((a.total_value_pln for a in v.by_account.values()), D(0)) == v.total_value_pln
        assert v.by_account["usd"].positions_value_pln == D(2970)

    def test_weights_are_shares_of_the_total_value(self) -> None:
        v = value()
        tolerance = D("1e-20")  # weights are quotients, rounded at 28 digits
        assert abs(v.by_sleeve[Sleeve.CORE].weight - D("1100") / D("14714.5")) < tolerance
        weights = sum((p.weight for p in v.positions), D(0))
        assert abs(weights - v.positions_value_pln / v.total_value_pln) < tolerance


class TestSelection:
    def test_entries_after_the_valuation_day_are_ignored(self) -> None:
        v = value(as_of=date(2026, 2, 10))  # before the sale and after the ETF purchase
        positions = {p.symbol: p for p in v.positions}
        assert positions["AAA"].quantity == D(10)
        assert v.realized.count == 0

    def test_a_fully_sold_position_disappears(self) -> None:
        extra = [*entries(), Sell("usd", MAR, "k9", "AAA", D(6), D(130), USD, m("0", USD))]
        v = value_portfolio(
            extra, ACCOUNTS, INSTRUMENTS, Prices({"ETF": "55"}), FX, date(2026, 3, 10)
        )
        assert [p.symbol for p in v.positions] == ["ETF"]

    def test_an_unknown_instrument_is_a_clear_error(self) -> None:
        with pytest.raises(KeyError, match="NOPE"):
            value_portfolio(
                [
                    Deposit("pln", JAN, "k", m("10", PLN)),
                    Buy("pln", JAN, "k2", "NOPE", D(1), D(1), PLN, m("0", PLN)),
                ],
                ACCOUNTS,
                INSTRUMENTS,
                Prices({}),
                FX,
                MAR,
            )

    def test_an_empty_portfolio_has_zero_totals_and_no_division(self) -> None:
        v = value_portfolio([], ACCOUNTS, INSTRUMENTS, Prices({}), FX, MAR)
        assert v.total_value_pln == 0
        assert v.positions == ()
        assert all(a.total_value_pln == 0 for a in v.by_account.values())


class TestSleeves:
    def test_default_sleeve_follows_the_instrument_kind(self) -> None:
        assert default_sleeve("etf") is Sleeve.CORE
        assert default_sleeve("stock") is Sleeve.SATELLITE
        assert default_sleeve("future") is Sleeve.CONTRACTS
        with pytest.raises(ValueError, match="unknown"):
            default_sleeve("crypto")


class TestProperties:
    @given(
        st.integers(1, 100),
        st.decimals(D("1"), D("300"), places=2),
        st.decimals(D("1"), D("300"), places=2),
        st.decimals(D("3"), D("6"), places=4),
    )
    def test_consolidated_value_equals_the_sum_of_the_accounts(
        self, qty: int, buy_price: Decimal, now: Decimal, rate: Decimal
    ) -> None:
        fx = StaticFx({USD: {date(2026, 1, 1): rate}})
        ledger = [
            Deposit("usd", JAN, "k", m("1000000", USD)),
            Buy("usd", JAN, "k2", "AAA", D(qty), buy_price, USD, m("1", USD)),
            Deposit("pln", JAN, "k3", m("1000", PLN)),
            Buy("pln", JAN, "k4", "ETF", D(3), D(10), PLN, m("1", PLN)),
        ]
        v = value_portfolio(
            ledger, ACCOUNTS, INSTRUMENTS, Prices({"AAA": str(now), "ETF": "11"}), fx, MAR
        )
        assert sum((a.total_value_pln for a in v.by_account.values()), D(0)) == v.total_value_pln
        assert v.total_value_pln == v.positions_value_pln + v.cash_value_pln
        position_pl = sum((p.unrealized_pl_pln for p in v.positions), D(0))
        assert position_pl == v.unrealized_pl_pln
        for p in v.positions:
            assert p.unrealized_pl_pln == p.instrument_pl_pln + p.fx_pl_pln - p.fees_pln


class TestDerivedFigures:
    def test_return_is_the_unrealized_result_as_a_percentage_of_cost(self) -> None:
        aaa = next(p for p in value().positions if p.symbol == "AAA")
        assert abs(aaa.return_pct - D("567.6") / D("2402.4") * 100) < D("1e-20")  # type: ignore[operator]

    def test_return_is_undefined_without_cost(self) -> None:
        free = PositionValuation(
            "a",
            "X",
            "X",
            "stock",
            Sleeve.SATELLITE,
            PLN,
            D(1),
            D(0),
            D(10),
            D(10),
            D(10),
            D(0),
            D(10),
            D(0),
            D(0),
            D("0.1"),
        )
        assert free.return_pct is None

    def test_sleeve_unrealized_result_is_value_minus_cost(self) -> None:
        assert value().by_sleeve[Sleeve.CORE].unrealized_pl_pln == D(98)

    def test_zero_cash_balances_are_not_listed(self) -> None:
        settled = [
            Deposit("pln", JAN, "k1", m("100", PLN)),
            Withdrawal("pln", FEB, "k2", m("100", PLN)),
        ]
        v = value_portfolio(settled, ACCOUNTS, INSTRUMENTS, Prices({}), FX, MAR)
        assert v.cash == ()


class TestFuturesInThePortfolio:
    """The hand-computed portfolio plus a future (multiplier 10): open 3 @ 100 on 5.2 with
    commission 12, close 1 @ 110 on 5.3 with commission 4, price now 104.

    open contracts: 2 -> unrealized (104 - 100) * 2 * 10 = 80, notional 104 * 2 * 10 = 2080,
    margin at 10% = 208. Realized: (110 - 100) * 1 * 10 = 100 gross, fees 12/3 + 4 = 8 -> 92.
    Cash of the PLN account: 3998 - 12 - 4 = 3982 (margin is not deducted: it is only an estimate).
    """

    def valuation(self):  # type: ignore[no-untyped-def]
        extra = [
            FutureTrade("pln", FEB, "kf1", "FUT", "open", 3, D(100), D(10), PLN, m("12", PLN)),
            FutureTrade("pln", MAR, "kf2", "FUT", "close", 1, D(110), D(10), PLN, m("4", PLN)),
        ]
        prices = Prices({"AAA": "110", "ETF": "55", "FUT": "104"})
        return value_portfolio(
            [*entries(), *extra], ACCOUNTS, INSTRUMENTS, prices, FX, date(2026, 3, 10)
        )

    def test_the_position_is_marked_to_market(self) -> None:
        (future,) = self.valuation().futures
        assert future.contracts == 2
        assert future.unrealized_pl_pln == D(80)
        assert future.notional_pln == D(2080)
        assert future.margin_pln == D(208)
        assert future.avg_entry_price == D(100)

    def test_only_the_unrealized_result_counts_towards_equity(self) -> None:
        v = self.valuation()
        assert v.positions_value_pln == D(4070)  # spot positions are untouched
        assert v.futures_pl_pln == D(80)
        assert v.cash_value_pln == D("10628.5")  # 6646.5 + 3982
        assert v.total_value_pln == D("14778.5")
        assert v.margin_pln == D(208)
        assert v.futures_notional_pln == D(2080)

    def test_the_contracts_sleeve_and_the_account_carry_the_result(self) -> None:
        v = self.valuation()
        assert v.by_sleeve[Sleeve.CONTRACTS].value_pln == D(80)
        assert v.by_sleeve[Sleeve.CONTRACTS].cost_pln == 0
        assert v.by_account["pln"].futures_pl_pln == D(80)
        assert v.by_account["pln"].total_value_pln == D(1100 + 80 + 3982)
        assert sum((a.total_value_pln for a in v.by_account.values()), D(0)) == v.total_value_pln
        total_sleeves = sum((s.value_pln for s in v.by_sleeve.values()), D(0))
        assert total_sleeves == v.positions_value_pln + v.futures_pl_pln

    def test_the_closed_contract_is_realized_separately_from_equity_sales(self) -> None:
        realized = self.valuation().realized
        assert realized.futures_count == 1
        assert realized.futures_pl_pln == D(92)
        assert realized.count == 1  # the equity sale is not mixed in
        assert realized.total_pl_pln == D("549.4")

    def test_a_fully_closed_future_disappears(self) -> None:
        extra = [
            FutureTrade("pln", FEB, "kf1", "FUT", "open", 1, D(100), D(10), PLN, m("1", PLN)),
            FutureTrade("pln", MAR, "kf2", "FUT", "close", 1, D(101), D(10), PLN, m("1", PLN)),
        ]
        prices = Prices({"AAA": "110", "ETF": "55", "FUT": "104"})
        v = value_portfolio(
            [*entries(), *extra], ACCOUNTS, INSTRUMENTS, prices, FX, date(2026, 3, 10)
        )
        assert v.futures == ()
