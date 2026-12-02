from datetime import date
from decimal import Decimal

import pytest

from myportfolio.demo.engine import demo_context, value_demo_portfolio
from myportfolio.demo.ledger import DemoLedger, build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot
from myportfolio.domain.income import dividend_summary
from myportfolio.services.dashboard import PortfolioContext
from myportfolio.services.position import HISTORY_DAYS, build_position_detail

D = Decimal
AS_OF = date(2026, 11, 27)


@pytest.fixture(scope="module")
def ledger() -> DemoLedger:
    return build_demo_ledger(load_snapshot())


@pytest.fixture(scope="module")
def ctx(ledger: DemoLedger) -> PortfolioContext:
    return demo_context(ledger)


class TestSpotPosition:
    def test_it_matches_the_engine_valuation(
        self, ledger: DemoLedger, ctx: PortfolioContext
    ) -> None:
        detail = build_position_detail(ctx, "usd", "AAPL")
        assert detail is not None
        engine = next(
            p
            for p in value_demo_portfolio(ledger).positions
            if p.account_id == "usd" and p.symbol == "AAPL"
        )
        assert detail.quantity == engine.quantity
        assert detail.value_pln == engine.value_pln
        assert detail.cost_pln == engine.cost_pln
        assert detail.avg_cost == engine.avg_cost_native
        assert (detail.name, detail.kind, detail.account_name) == (
            "Apple",
            "stock",
            "Konto USD",
        )

    def test_lots_add_up_to_the_position_and_split_exactly(self, ctx: PortfolioContext) -> None:
        detail = build_position_detail(ctx, "usd", "AAPL")
        assert detail is not None
        assert len(detail.lots) == 2  # the first lot was partly sold, the second is untouched
        assert sum((lot.quantity for lot in detail.lots), D(0)) == detail.quantity
        assert sum((lot.value_pln for lot in detail.lots), D(0)) == detail.value_pln
        assert sum((lot.cost_pln for lot in detail.lots), D(0)) == detail.cost_pln
        assert detail.unrealized_pl_pln == (
            detail.instrument_pl_pln + detail.fx_pl_pln - detail.fees_pln
        )
        assert [lot.opened for lot in detail.lots] == sorted(lot.opened for lot in detail.lots)
        assert all(lot.holding_days > 0 for lot in detail.lots)

    def test_trades_are_listed_in_order_with_the_sale(self, ctx: PortfolioContext) -> None:
        detail = build_position_detail(ctx, "usd", "AAPL")
        assert detail is not None
        assert [t.side for t in detail.trades] == ["buy", "buy", "sell"]
        assert [t.day for t in detail.trades] == sorted(t.day for t in detail.trades)
        assert all(t.commission > 0 for t in detail.trades)

    def test_the_sale_shows_up_as_a_profitable_realized_result(self, ctx: PortfolioContext) -> None:
        detail = build_position_detail(ctx, "usd", "AAPL")
        assert detail is not None
        assert detail.realized
        assert sum((r.total_pl_pln for r in detail.realized), D(0)) > 0
        for r in detail.realized:
            assert r.total_pl_pln == r.instrument_pl_pln + r.fx_pl_pln - r.fees_pln

    def test_a_loss_on_the_instrument_can_be_offset_by_the_currency(
        self, ctx: PortfolioContext
    ) -> None:
        detail = build_position_detail(ctx, "usd", "XOM")
        assert detail is not None
        part = detail.realized[0]
        assert part.instrument_pl_pln < 0
        assert part.fx_pl_pln > 0

    def test_dividends_match_the_income_summary(
        self, ledger: DemoLedger, ctx: PortfolioContext
    ) -> None:
        detail = build_position_detail(ctx, "usd", "KO")
        assert detail is not None
        expected = dividend_summary(ledger.entries, ctx.fx, AS_OF).by_symbol["KO"]
        assert len(detail.dividends) == 4
        assert sum((d.net_pln for d in detail.dividends), D(0)) == expected.net_pln
        assert sum((d.gross_pln for d in detail.dividends), D(0)) == expected.gross_pln
        assert all(d.withholding > 0 for d in detail.dividends)

    def test_the_price_history_ends_today_within_the_chart_window(
        self, ctx: PortfolioContext
    ) -> None:
        detail = build_position_detail(ctx, "usd", "AAPL")
        assert detail is not None
        days = [d for d, _ in detail.price_history]
        assert days[-1] == AS_OF
        assert detail.price_history[-1][1] == detail.price
        assert (AS_OF - days[0]).days <= HISTORY_DAYS
        assert days == sorted(days)
        assert len(days) > 10

    def test_london_prices_are_in_pounds(self, ledger: DemoLedger, ctx: PortfolioContext) -> None:
        detail = build_position_detail(ctx, "pln", "SHEL")
        assert detail is not None
        pence = ledger.snapshot.instrument("SHEL").close_on(AS_OF)
        assert detail.price == pence / 100
        assert detail.currency.value == "GBP"


class TestFuture:
    def test_a_future_shows_exposure_margin_and_its_unrealized_result(
        self, ledger: DemoLedger, ctx: PortfolioContext
    ) -> None:
        detail = build_position_detail(ctx, "futures", "FPKOZ26")
        assert detail is not None
        engine = next(f for f in value_demo_portfolio(ledger).futures if f.symbol == "FPKOZ26")
        assert detail.kind == "future"
        assert detail.quantity == D(engine.contracts)
        assert detail.value_pln == engine.unrealized_pl_pln
        assert detail.notional_pln == engine.notional_pln
        assert detail.margin_pln == engine.margin_pln
        assert detail.cost_pln == 0
        assert detail.return_pct is None
        assert len(detail.lots) == 1
        assert [t.side for t in detail.trades] == ["open"]
        assert detail.dividends == ()
        assert detail.realized == ()

    def test_a_spot_position_has_no_exposure_figures(self, ctx: PortfolioContext) -> None:
        detail = build_position_detail(ctx, "usd", "AAPL")
        assert detail is not None
        assert detail.notional_pln is None
        assert detail.margin_pln is None
        assert detail.return_pct is not None


class TestNothingToShow:
    def test_unknown_instrument_account_or_unheld_position(self, ctx: PortfolioContext) -> None:
        assert build_position_detail(ctx, "usd", "NOPE") is None
        assert build_position_detail(ctx, "nope", "AAPL") is None
        assert build_position_detail(ctx, "pln", "AAPL") is None  # never held in that account
        assert build_position_detail(ctx, "usd", "FPKOZ26") is None  # a future, not in this account
