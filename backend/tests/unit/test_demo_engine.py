"""The engine run on the demo ledger, cross-checked against an independent computation."""

import itertools
from collections import defaultdict
from datetime import date
from decimal import Decimal

import pytest

from myportfolio.demo.engine import (
    DemoFx,
    LedgerAnchoredPrices,
    SnapshotPrices,
    instruments_from_snapshot,
    value_demo_portfolio,
)
from myportfolio.demo.ledger import DemoLedger, build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot
from myportfolio.domain.ledger import cash_balances, positions
from myportfolio.domain.money import Currency
from myportfolio.domain.portfolio import PortfolioValuation, Sleeve

D = Decimal
CENT = D("0.01")


@pytest.fixture(scope="module")
def ledger() -> DemoLedger:
    return build_demo_ledger(load_snapshot())


@pytest.fixture(scope="module")
def valuation(ledger: DemoLedger) -> PortfolioValuation:
    return value_demo_portfolio(ledger)


def test_adapters_map_the_snapshot(ledger: DemoLedger) -> None:
    snapshot = ledger.snapshot
    instruments = instruments_from_snapshot(snapshot)
    assert len(instruments) == 45
    assert instruments["MSTR"].sleeve is Sleeve.CRYPTO
    assert instruments["IBIT"].sleeve is Sleeve.CRYPTO
    assert instruments["SPY"].sleeve is Sleeve.CORE
    assert instruments["AAPL"].sleeve is Sleeve.SATELLITE
    assert instruments["FPKOZ26"].sleeve is Sleeve.CONTRACTS
    assert instruments["FPKOZ26"].multiplier == D(10)

    prices = SnapshotPrices(snapshot)
    assert prices.price("AAPL", snapshot.as_of) == snapshot.instrument("AAPL").close_on(
        snapshot.as_of
    )
    assert (
        prices.price("SHEL", snapshot.as_of)
        == snapshot.instrument("SHEL").close_on(snapshot.as_of) / 100
    )  # pence become pounds
    assert prices.price("AAPL", date(2026, 11, 28)) == prices.price("AAPL", snapshot.as_of)
    with pytest.raises(KeyError, match="no close"):
        prices.price("AAPL", date(2020, 1, 1))

    fx = DemoFx(snapshot)
    assert fx.rate_on_or_before(Currency.PLN, snapshot.as_of) == 1
    assert fx.rate_on_or_before(Currency.USD, snapshot.as_of) == snapshot.fx_rate(
        "USD", snapshot.as_of
    )


def test_every_non_future_position_is_valued(valuation: PortfolioValuation) -> None:
    symbols = {p.symbol for p in valuation.positions}
    assert len(symbols) == 37  # 8 ETFs + 8 US + 8 PL + 5 EU + 8 crypto; futures are valued apart


def test_cross_check_against_an_independent_computation(
    ledger: DemoLedger, valuation: PortfolioValuation
) -> None:
    """Quantity x price x rate, computed here without lots, must equal the engine's value."""
    snap = ledger.snapshot
    prices = SnapshotPrices(snap)
    expected: dict[tuple[str, str], Decimal] = {}
    for (account_id, symbol), quantity in positions(ledger.entries).items():
        instrument = snap.instrument(symbol)
        if instrument.kind == "future":
            continue
        rate = snap.fx_rate(instrument.currency, snap.as_of)
        expected[(account_id, symbol)] = quantity * prices.price(symbol, snap.as_of) * rate
    engine = {(p.account_id, p.symbol): p.value_pln for p in valuation.positions}
    assert engine.keys() == expected.keys()
    for key, value in expected.items():
        assert abs(engine[key] - value) < D("1e-9"), key


def test_cash_matches_the_ledger_replay(ledger: DemoLedger, valuation: PortfolioValuation) -> None:
    balances = {k: v for k, v in cash_balances(ledger.entries).items() if v != 0}
    engine = {(c.account_id, c.currency): c.amount for c in valuation.cash}
    assert engine == balances


def test_consolidated_equals_the_sum_of_the_accounts(valuation: PortfolioValuation) -> None:
    total = sum((a.total_value_pln for a in valuation.by_account.values()), D(0))
    assert total == valuation.total_value_pln
    assert set(valuation.by_account) == {"ike", "pln", "eur", "usd", "futures"}


def test_sleeves_partition_the_positions(valuation: PortfolioValuation) -> None:
    sleeves = sum((s.value_pln for s in valuation.by_sleeve.values()), D(0))
    assert sleeves == valuation.positions_value_pln + valuation.futures_pl_pln
    assert (
        valuation.by_sleeve[Sleeve.CORE].value_pln > valuation.by_sleeve[Sleeve.SATELLITE].value_pln
    )
    assert valuation.by_sleeve[Sleeve.CONTRACTS].value_pln == valuation.futures_pl_pln


def test_every_position_split_satisfies_the_identity(valuation: PortfolioValuation) -> None:
    for p in valuation.positions:
        split = p.instrument_pl_pln + p.fx_pl_pln - p.fees_pln
        assert p.unrealized_pl_pln == split, p.symbol


def test_realized_results_come_from_the_two_sales(valuation: PortfolioValuation) -> None:
    realized = valuation.realized
    assert realized.count >= 2
    parts = {p.symbol: p for p in valuation.realized_parts}
    assert parts["AAPL"].total_pl_pln > 0  # sold at a profit
    # XOM was sold below its purchase price, yet the dollar rose in between: a loss on the
    # instrument, a gain on the exchange rate. The split is exactly what shows this.
    assert parts["XOM"].instrument_pl_pln < 0
    assert parts["XOM"].fx_pl_pln > 0
    split = realized.instrument_pl_pln + realized.fx_pl_pln - realized.fees_pln
    assert abs(realized.total_pl_pln - split) == 0


def test_futures_results_match_an_independent_computation(
    ledger: DemoLedger, valuation: PortfolioValuation
) -> None:
    from myportfolio.domain.ledger import FutureTrade

    snap = ledger.snapshot
    expected = D(0)
    notional = D(0)
    for entry in ledger.entries:
        if isinstance(entry, FutureTrade):
            now = snap.instrument(entry.symbol).close_on(snap.as_of)
            expected += (now - entry.price) * entry.contracts * entry.multiplier
            notional += now * entry.contracts * entry.multiplier
    assert len(valuation.futures) == 8
    assert abs(valuation.futures_pl_pln - expected) < D("1e-9")  # contracts are in PLN
    assert abs(valuation.futures_notional_pln - notional) < D("1e-9")
    assert valuation.margin_pln == valuation.futures_notional_pln * D("0.10")
    assert {f.sleeve for f in valuation.futures} == {Sleeve.CONTRACTS}


def test_the_portfolio_is_realistically_sized_and_weighted(valuation: PortfolioValuation) -> None:
    assert D(200_000) < valuation.total_value_pln < D(400_000)
    weights = sum((p.weight for p in valuation.positions), D(0)) + sum(
        (f.weight for f in valuation.futures), D(0)
    )
    cash_share = valuation.cash_value_pln / valuation.total_value_pln
    assert abs(weights + cash_share - 1) < D("1e-20")
    by_account: dict[str, Decimal] = defaultdict(Decimal)
    for p in valuation.positions:
        by_account[p.account_id] += p.value_pln
    assert by_account["ike"] > D(25_000)
    assert valuation.cost_pln > 0
    assert valuation.unrealized_pl_pln > 0  # prices rose from the (lower) historical buy prices


def test_valuing_earlier_ignores_later_trades(ledger: DemoLedger) -> None:
    early = value_demo_portfolio(ledger, date(2025, 6, 30))
    late = value_demo_portfolio(ledger)
    assert 0 < len(early.positions) < len(late.positions)
    assert early.realized.count == 0
    assert 0 < early.total_value_pln < late.total_value_pln


class TestLedgerAnchoredPrices:
    def prices(self, ledger: DemoLedger) -> LedgerAnchoredPrices:
        return LedgerAnchoredPrices(ledger.snapshot, ledger.entries)

    def test_inside_the_snapshot_window_the_real_closes_are_used(self, ledger: DemoLedger) -> None:
        snap = ledger.snapshot
        assert self.prices(ledger).price("AAPL", snap.as_of) == SnapshotPrices(snap).price(
            "AAPL", snap.as_of
        )

    def test_the_path_passes_exactly_through_every_trade_price(self, ledger: DemoLedger) -> None:
        from myportfolio.domain.ledger import Buy

        prices = self.prices(ledger)
        buys = [e for e in ledger.entries if isinstance(e, Buy)]
        for buy in buys:
            assert prices.price(buy.symbol, buy.on) == buy.price

    def test_between_two_trades_the_price_stays_near_the_straight_line(
        self, ledger: DemoLedger
    ) -> None:
        from myportfolio.domain.ledger import Buy

        prices = self.prices(ledger)
        aapl = sorted(
            (e for e in ledger.entries if isinstance(e, Buy) and e.symbol == "AAPL"),
            key=lambda e: e.on,
        )
        first, second = aapl[0], aapl[1]
        middle = first.on + (second.on - first.on) / 2
        expected = (first.price + second.price) / 2
        assert abs(prices.price("AAPL", middle) - expected) < expected * D("0.04")

    def test_before_the_first_trade_the_first_price_is_held(self, ledger: DemoLedger) -> None:
        from myportfolio.domain.ledger import Buy

        prices = self.prices(ledger)
        first = min(
            (e for e in ledger.entries if isinstance(e, Buy) and e.symbol == "AAPL"),
            key=lambda e: e.on,
        )
        assert prices.price("AAPL", date(2020, 1, 1)) == first.price


class TestReturnsAndIncomeOnTheDemoLedger:
    def test_portfolio_and_account_returns_are_plausible(
        self, ledger: DemoLedger, valuation: PortfolioValuation
    ) -> None:
        from myportfolio.domain.returns import compute_returns

        snap = ledger.snapshot
        total = compute_returns(ledger.entries, DemoFx(snap), snap.as_of, valuation.total_value_pln)
        assert total.deposits_pln > 0
        assert (
            total.gain_pln == valuation.total_value_pln + total.withdrawals_pln - total.deposits_pln
        )
        assert total.gain_pln > 0  # prices rose after the (lower) historical buys
        assert total.xirr is not None
        assert D("0.02") < total.xirr < D("1.0")

        for account in ledger.accounts:
            value = valuation.by_account[account.id].total_value_pln
            part = compute_returns(
                ledger.entries, DemoFx(snap), snap.as_of, value, account_id=account.id
            )
            assert part.deposits_pln > 0, account.id
            assert part.xirr is None or D("-0.5") < part.xirr < D("2.0"), account.id

    def test_the_accounts_deposits_add_up_to_the_portfolio_deposits(
        self, ledger: DemoLedger, valuation: PortfolioValuation
    ) -> None:
        from myportfolio.domain.returns import compute_returns

        snap = ledger.snapshot
        fx = DemoFx(snap)
        total = compute_returns(ledger.entries, fx, snap.as_of, valuation.total_value_pln)
        parts = [
            compute_returns(ledger.entries, fx, snap.as_of, D(0), account_id=a.id)
            for a in ledger.accounts
        ]
        assert sum((p.deposits_pln for p in parts), D(0)) == total.deposits_pln

    def test_dividends_carry_withholding_tax_and_a_trailing_yield(
        self, ledger: DemoLedger, valuation: PortfolioValuation
    ) -> None:
        from myportfolio.domain.income import dividend_summary

        snap = ledger.snapshot
        summary = dividend_summary(
            ledger.entries, DemoFx(snap), snap.as_of, cost_basis_pln=valuation.cost_pln
        )
        assert summary.count == 31
        assert 0 < summary.withholding_pln < summary.gross_pln
        assert summary.net_pln == summary.gross_pln - summary.withholding_pln
        assert summary.yield_on_cost is not None
        assert D("0.001") < summary.yield_on_cost < D("0.05")
        assert {"KO", "PKO", "SHEL", "ASML"} <= set(summary.by_symbol)
        assert sum(summary.by_month.values(), D(0)) == summary.net_pln

    def test_the_fee_report_covers_every_category(
        self, ledger: DemoLedger, valuation: PortfolioValuation
    ) -> None:
        from myportfolio.domain.income import fee_summary
        from myportfolio.domain.returns import compute_returns

        snap = ledger.snapshot
        fx = DemoFx(snap)
        deposits = compute_returns(ledger.entries, fx, snap.as_of, D(0)).deposits_pln
        fees = fee_summary(ledger.entries, fx, snap.as_of, invested_pln=deposits)
        assert fees.commissions_pln > 0
        assert fees.fx_conversion_pln > 0
        assert fees.other_pln == 0  # the demo has no custody fees
        assert fees.by_account is not None
        assert set(fees.by_account) == {"ike", "pln", "eur", "usd", "futures"}
        assert fees.percent_of_invested is not None
        assert D("0.01") < fees.percent_of_invested < D("2")

    def test_ike_contributions_stay_within_the_configured_limits(self, ledger: DemoLedger) -> None:
        from myportfolio.demo.ledger import IKE_YEARLY_LIMIT_PLN
        from myportfolio.domain.income import ike_contributions

        years = ike_contributions(
            ledger.entries, "ike", IKE_YEARLY_LIMIT_PLN, ledger.snapshot.as_of
        )
        assert set(years) == {2025, 2026}
        assert not any(y.exceeded for y in years.values())
        assert all(y.remaining is not None and y.remaining > 0 for y in years.values())


def test_the_wobble_makes_the_path_irregular_but_deterministic(ledger: DemoLedger) -> None:
    from datetime import timedelta

    prices = LedgerAnchoredPrices(ledger.snapshot, ledger.entries)
    days = [date(2026, 6, 20) + timedelta(days=3 * i) for i in range(30)]
    series = [prices.price("AAPL", d) for d in days]
    assert series == [prices.price("AAPL", d) for d in days]  # deterministic
    steps = [b - a for a, b in itertools.pairwise(series)]
    assert any(s > 0 for s in steps)
    assert any(s < 0 for s in steps)  # not a straight line: it changes direction


def test_the_wobble_never_exceeds_three_percent_of_the_straight_line() -> None:
    from myportfolio.demo.engine import _wiggle

    values = [abs(_wiggle(sym, f / 100)) for sym in ("AAPL", "KO", "PKO") for f in range(101)]
    assert max(values) <= D("0.03")
    assert _wiggle("AAPL", 0.0) == 0
    assert _wiggle("AAPL", 1.0) < D("1e-7")
