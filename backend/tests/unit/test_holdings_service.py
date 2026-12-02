from decimal import Decimal

import pytest

from myportfolio.demo.engine import demo_context, value_demo_portfolio
from myportfolio.demo.ledger import DemoLedger, build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot
from myportfolio.domain.portfolio import Sleeve
from myportfolio.services.dashboard import PortfolioContext
from myportfolio.services.holdings import build_sleeve_page

D = Decimal


@pytest.fixture(scope="module")
def ledger() -> DemoLedger:
    return build_demo_ledger(load_snapshot())


@pytest.fixture(scope="module")
def ctx(ledger: DemoLedger) -> PortfolioContext:
    return demo_context(ledger)


class TestCore:
    def test_lists_the_etf_positions_largest_first(self, ctx: PortfolioContext) -> None:
        page = build_sleeve_page(ctx, Sleeve.CORE)
        assert (page.name, page.caption) == ("Core", "ETF")
        assert len(page.holdings) == 8  # each ETF sits in one account
        assert {h.kind for h in page.holdings} == {"etf"}
        values = [h.value_pln for h in page.holdings]
        assert values == sorted(values, reverse=True)
        assert page.futures == ()

    def test_totals_match_the_engine_valuation(
        self, ledger: DemoLedger, ctx: PortfolioContext
    ) -> None:
        engine = value_demo_portfolio(ledger).by_sleeve[Sleeve.CORE]
        page = build_sleeve_page(ctx, Sleeve.CORE)
        assert page.value_pln == engine.value_pln
        assert page.cost_pln == engine.cost_pln
        assert page.weight == engine.weight
        assert sum((h.value_pln for h in page.holdings), D(0)) == page.value_pln

    def test_weights_inside_the_sleeve_add_up_to_one(self, ctx: PortfolioContext) -> None:
        page = build_sleeve_page(ctx, Sleeve.CORE)
        assert abs(sum((h.weight_in_sleeve for h in page.holdings), D(0)) - 1) < D("1e-20")

    def test_the_result_splits_exactly_into_instrument_fx_and_fees(
        self, ctx: PortfolioContext
    ) -> None:
        page = build_sleeve_page(ctx, Sleeve.CORE)
        for h in page.holdings:
            assert h.unrealized_pl_pln == h.instrument_pl_pln + h.fx_pl_pln - h.fees_pln
        assert page.unrealized_pl_pln == page.instrument_pl_pln + page.fx_pl_pln - page.fees_pln

    def test_return_on_cost_and_account_names(self, ctx: PortfolioContext) -> None:
        page = build_sleeve_page(ctx, Sleeve.CORE)
        assert page.return_pct is not None
        assert page.return_pct == page.unrealized_pl_pln / page.cost_pln * 100
        assert {h.account_name for h in page.holdings} <= {"IKE", "Konto USD"}
        top = page.holdings[0]
        assert top.return_pct == top.unrealized_pl_pln / top.cost_pln * 100


class TestSatellite:
    def test_lists_single_stocks_across_accounts(self, ctx: PortfolioContext) -> None:
        page = build_sleeve_page(ctx, Sleeve.SATELLITE)
        assert {h.kind for h in page.holdings} == {"stock"}
        assert len({h.account_id for h in page.holdings}) >= 4
        assert page.weight > 0

    def test_foreign_positions_carry_a_currency_effect(self, ctx: PortfolioContext) -> None:
        page = build_sleeve_page(ctx, Sleeve.SATELLITE)
        usd = [h for h in page.holdings if h.currency.value == "USD"]
        pln = [h for h in page.holdings if h.currency.value == "PLN"]
        assert usd
        assert pln
        assert all(h.fx_pl_pln != 0 for h in usd)
        assert all(h.fx_pl_pln == 0 for h in pln)  # a PLN instrument has no FX effect


class TestContracts:
    def test_futures_are_listed_with_exposure_and_margin(self, ctx: PortfolioContext) -> None:
        page = build_sleeve_page(ctx, Sleeve.CONTRACTS)
        assert page.holdings == ()
        assert len(page.futures) == 8
        assert page.exposure_pln > 0
        assert page.margin_pln == page.exposure_pln * D("0.10")
        assert all(f.account_name == "Konto kontraktów" for f in page.futures)
        assert page.unrealized_pl_pln == sum((f.unrealized_pl_pln for f in page.futures), D(0))
        assert page.return_pct is None  # no cost basis

    def test_the_sleeve_value_is_the_sum_of_the_unrealized_results(
        self, ledger: DemoLedger, ctx: PortfolioContext
    ) -> None:
        page = build_sleeve_page(ctx, Sleeve.CONTRACTS)
        assert page.value_pln == value_demo_portfolio(ledger).futures_pl_pln
