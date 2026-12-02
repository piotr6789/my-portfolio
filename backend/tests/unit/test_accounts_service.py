from datetime import date
from decimal import Decimal

import pytest

from myportfolio.demo.engine import demo_context, value_demo_portfolio
from myportfolio.demo.ledger import IKE_YEARLY_LIMIT_PLN, DemoLedger, build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot
from myportfolio.domain.ledger import AccountKind
from myportfolio.services.accounts import build_accounts, build_dividends, build_fees
from myportfolio.services.dashboard import PortfolioContext

D = Decimal


@pytest.fixture(scope="module")
def ledger() -> DemoLedger:
    return build_demo_ledger(load_snapshot())


@pytest.fixture(scope="module")
def ctx(ledger: DemoLedger) -> PortfolioContext:
    return demo_context(ledger)


class TestAccounts:
    def test_five_accounts_with_their_kinds(self, ctx: PortfolioContext) -> None:
        data = build_accounts(ctx, IKE_YEARLY_LIMIT_PLN)
        assert [a.account_id for a in data.accounts] == ["ike", "pln", "eur", "usd", "futures"]
        assert [a.kind for a in data.accounts] == [
            AccountKind.IKE,
            AccountKind.TAXABLE,
            AccountKind.TAXABLE,
            AccountKind.TAXABLE,
            AccountKind.FUTURES,
        ]
        assert data.as_of == date(2026, 11, 27)

    def test_values_add_up_to_the_engine_total(
        self, ledger: DemoLedger, ctx: PortfolioContext
    ) -> None:
        data = build_accounts(ctx, IKE_YEARLY_LIMIT_PLN)
        assert data.total_value_pln == value_demo_portfolio(ledger).total_value_pln
        assert sum((a.total_value_pln for a in data.accounts), D(0)) == data.total_value_pln
        for a in data.accounts:
            assert a.total_value_pln == a.positions_value_pln + a.futures_pl_pln + sum(
                (c.value_pln for c in a.cash), D(0)
            )

    def test_deposits_gain_and_fees_add_up_across_accounts(self, ctx: PortfolioContext) -> None:
        data = build_accounts(ctx, IKE_YEARLY_LIMIT_PLN)
        assert sum((a.deposits_pln for a in data.accounts), D(0)) == data.deposits_pln
        assert sum((a.fees_pln for a in data.accounts), D(0)) == data.fees_pln
        for a in data.accounts:
            assert a.gain_pln == a.total_value_pln + a.withdrawals_pln - a.deposits_pln
        assert data.gain_pln > 0
        assert data.xirr is not None
        assert D("0.02") < data.xirr < D("1")

    def test_position_counts_cover_all_instruments_and_cash_is_listed(
        self, ctx: PortfolioContext
    ) -> None:
        data = build_accounts(ctx, IKE_YEARLY_LIMIT_PLN)
        assert sum(a.positions_count for a in data.accounts) == 37
        pln_account = next(a for a in data.accounts if a.account_id == "pln")
        assert {c.currency.value for c in pln_account.cash} == {"PLN", "GBP"}

    def test_only_the_ike_shows_contributions_against_the_limits(
        self, ctx: PortfolioContext
    ) -> None:
        data = build_accounts(ctx, IKE_YEARLY_LIMIT_PLN)
        ike = next(a for a in data.accounts if a.kind is AccountKind.IKE)
        assert [y.year for y in ike.ike] == [2025, 2026]
        assert all(y.limit is not None and not y.exceeded for y in ike.ike)
        assert all(a.ike == () for a in data.accounts if a.kind is not AccountKind.IKE)

    def test_without_limits_the_contributions_are_still_listed(self, ctx: PortfolioContext) -> None:
        data = build_accounts(ctx, {})
        ike = next(a for a in data.accounts if a.kind is AccountKind.IKE)
        assert all(y.limit is None and y.remaining is None for y in ike.ike)


class TestDividends:
    def test_rows_are_sorted_by_net_income_and_consistent(self, ctx: PortfolioContext) -> None:
        data = build_dividends(ctx)
        assert data.count == 31
        nets = [r.net_pln for r in data.rows]
        assert nets == sorted(nets, reverse=True)
        for r in data.rows:
            assert r.net_pln == r.gross_pln - r.withholding_pln
        assert sum((r.gross_pln for r in data.rows), D(0)) == data.gross_pln
        assert data.net_pln == data.gross_pln - data.withholding_pln

    def test_effective_withholding_follows_the_issuer_country(self, ctx: PortfolioContext) -> None:
        rows = {r.symbol: r for r in build_dividends(ctx).rows}
        assert rows["SHEL"].withholding_rate_pct == 0  # no UK withholding in the demo
        assert abs(rows["KO"].withholding_rate_pct - 15) < D("0.1")
        assert abs(rows["SAP"].withholding_rate_pct - D("26.375")) < D("0.1")
        assert rows["PKO"].withholding_rate_pct == 0  # Polish dividend inside the IKE
        assert rows["KO"].name == "Coca-Cola"

    def test_monthly_series_and_yield(self, ctx: PortfolioContext) -> None:
        data = build_dividends(ctx)
        assert len(data.by_month) == 12
        assert data.by_month[-1][0] == date(2026, 11, 1)
        assert data.yield_on_cost is not None
        assert D("0.001") < data.yield_on_cost < D("0.05")
        assert data.trailing_gross_pln <= data.gross_pln


class TestFees:
    def test_categories_accounts_and_totals(self, ctx: PortfolioContext) -> None:
        data = build_fees(ctx)
        assert data.commissions_pln > 0
        assert data.fx_conversion_pln > 0
        assert data.other_pln == 0
        assert data.total_pln == data.commissions_pln + data.fx_conversion_pln + data.other_pln
        assert [r.account_id for r in data.rows] == ["ike", "pln", "eur", "usd", "futures"]
        assert sum((r.total_pln for r in data.rows), D(0)) == data.total_pln

    def test_fee_share_of_invested_capital(self, ctx: PortfolioContext) -> None:
        data = build_fees(ctx)
        assert data.deposits_pln > 0
        assert data.percent_of_invested == data.total_pln / data.deposits_pln * 100
        assert D("0.01") < data.percent_of_invested < D("2")

    def test_fx_conversion_fees_only_where_conversions_happen(self, ctx: PortfolioContext) -> None:
        rows = {r.account_id: r for r in build_fees(ctx).rows}
        assert rows["ike"].fx_conversion_pln > 0
        assert rows["eur"].fx_conversion_pln == 0
        assert rows["usd"].fx_conversion_pln == 0
