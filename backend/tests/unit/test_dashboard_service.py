from datetime import date, timedelta
from decimal import Decimal

import pytest

from myportfolio.demo.engine import demo_context, value_demo_portfolio
from myportfolio.demo.ledger import DemoLedger, build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot
from myportfolio.domain.fx import rate_before
from myportfolio.domain.income import dividend_summary
from myportfolio.domain.ledger import (
    Account,
    AccountKind,
    AnyEntry,
    Buy,
    Deposit,
    Sell,
    Withdrawal,
)
from myportfolio.domain.money import Currency, Money
from myportfolio.domain.portfolio import InstrumentInfo, Sleeve
from myportfolio.services.dashboard import (
    PERIOD_DAYS,
    PERIOD_KEYS,
    PortfolioContext,
    _month_starts,
    _sample_dates,
    build_dashboard_data,
    period_start,
)

D = Decimal
AS_OF = date(2026, 11, 27)


@pytest.fixture(scope="module")
def ledger() -> DemoLedger:
    return build_demo_ledger(load_snapshot())


@pytest.fixture(scope="module")
def ctx(ledger: DemoLedger) -> PortfolioContext:
    return demo_context(ledger)


class TestSampling:
    def test_one_day_and_one_week_show_a_daily_week(self) -> None:
        for period in ("1D", "1W"):
            days = _sample_dates(period, AS_OF)
            assert days[0] == AS_OF - timedelta(days=7)
            assert days[-1] == AS_OF
            assert len(days) == 8

    def test_longer_periods_are_thinned_but_always_end_today(self) -> None:
        month = _sample_dates("1M", AS_OF)
        quarter = _sample_dates("3M", AS_OF)
        year = _sample_dates("1Y", AS_OF)
        assert (month[0], len(month)) == (AS_OF - timedelta(days=30), 31)
        assert (quarter[1] - quarter[0]).days == 2
        assert (year[1] - year[0]).days == 7
        assert month[-1] == quarter[-1] == year[-1] == AS_OF

    def test_twelve_month_labels_end_with_the_current_month(self) -> None:
        months = _month_starts(AS_OF)
        assert len(months) == 12
        assert months[-1] == date(2026, 11, 1)
        assert months[0] == date(2025, 12, 1)
        assert months == sorted(months)
        assert _month_starts(date(2026, 2, 10), 3) == [
            date(2025, 12, 1),
            date(2026, 1, 1),
            date(2026, 2, 1),
        ]


class TestOpenEndedPeriods:
    def test_fixed_periods_count_back_from_today(self, ledger: DemoLedger) -> None:
        for period, days in PERIOD_DAYS.items():
            assert period_start(period, AS_OF, ledger.entries) == AS_OF - timedelta(days=days)

    def test_year_to_date_starts_at_the_close_of_last_year(self, ledger: DemoLedger) -> None:
        assert period_start("YTD", AS_OF, ledger.entries) == date(2025, 12, 31)

    def test_the_whole_period_starts_just_before_the_first_purchase(
        self, ledger: DemoLedger
    ) -> None:
        first = min(e.on for e in ledger.entries if isinstance(e, Buy))
        assert period_start("ALL", AS_OF, ledger.entries) == first - timedelta(days=1)

    @pytest.mark.parametrize("period", ["YTD", "ALL"])
    def test_the_chart_covers_the_period_without_too_many_points(
        self, ctx: PortfolioContext, period: str
    ) -> None:
        data = build_dashboard_data(ctx, period)
        days = [day for day, _ in data.series]
        assert days[0] == data.start
        assert days[-1] == AS_OF
        assert len(days) <= 62

    def test_early_january_still_draws_a_week(self) -> None:
        days = _sample_dates("YTD", date(2026, 1, 2), date(2025, 12, 31))
        assert (days[0], len(days)) == (date(2025, 12, 26), 8)


class TestHeadline:
    def test_unknown_period_is_rejected(self, ctx: PortfolioContext) -> None:
        with pytest.raises(ValueError, match="unknown period"):
            build_dashboard_data(ctx, "5Y")

    @pytest.mark.parametrize("period", PERIOD_KEYS)
    def test_total_is_the_engine_valuation(
        self, ledger: DemoLedger, ctx: PortfolioContext, period: str
    ) -> None:
        data = build_dashboard_data(ctx, period)
        assert data.total_pln == value_demo_portfolio(ledger).total_value_pln
        assert data.as_of == AS_OF
        assert data.start == period_start(period, AS_OF, ledger.entries)

    @pytest.mark.parametrize("period", PERIOD_KEYS)
    def test_change_excludes_deposits_and_withdrawals(
        self, ledger: DemoLedger, ctx: PortfolioContext, period: str
    ) -> None:
        data = build_dashboard_data(ctx, period)
        value_before = value_demo_portfolio(ledger, data.start).total_value_pln
        flows = D(0)
        for entry in ledger.entries:
            if isinstance(entry, Deposit | Withdrawal) and data.start < entry.on <= AS_OF:
                amount = entry.amount.amount * rate_before(ctx.fx, entry.amount.currency, entry.on)
                flows += amount if isinstance(entry, Deposit) else -amount
        assert data.change_pln == data.total_pln - value_before - flows

    def test_a_deposit_in_the_period_is_not_counted_as_a_gain(self, ctx: PortfolioContext) -> None:
        # 3M and 1Y windows contain deposits; their change must differ from the raw value change
        data = build_dashboard_data(ctx, "1Y")
        start_value = value_demo_portfolio(
            build_demo_ledger(load_snapshot()), data.start
        ).total_value_pln
        assert data.total_pln - start_value > data.change_pln  # money added is taken out
        assert data.portfolio_return is not None
        assert data.investor_return is not None

    def test_the_series_covers_the_window_and_ends_at_the_total(
        self, ledger: DemoLedger, ctx: PortfolioContext
    ) -> None:
        data = build_dashboard_data(ctx, "1M")
        days = [day for day, _ in data.series]
        assert days[0] == AS_OF - timedelta(days=30)
        assert days[-1] == AS_OF
        assert data.series[-1][1] == data.total_pln
        middle_day, middle_value = data.series[15]
        assert middle_value == value_demo_portfolio(ledger, middle_day).total_value_pln

    def test_the_result_is_deterministic(self, ctx: PortfolioContext) -> None:
        assert build_dashboard_data(ctx, "3M") == build_dashboard_data(ctx, "3M")


class TestBreakdowns:
    def test_all_positions_are_listed_largest_first_with_futures(
        self, ctx: PortfolioContext
    ) -> None:
        data = build_dashboard_data(ctx, "1M")
        assert len(data.positions) == 45
        values = [p.value_pln for p in data.positions]
        assert values == sorted(values, reverse=True)
        assert {p.kind for p in data.positions} == {"stock", "etf", "future"}
        assert sum(p.kind == "future" for p in data.positions) == 8

    def test_weights_with_the_cash_share_add_up_to_one(self, ctx: PortfolioContext) -> None:
        data = build_dashboard_data(ctx, "1M")
        weights = sum((p.weight for p in data.positions), D(0))
        assert abs(weights + data.cash_pln / data.total_pln - 1) < D("1e-20")

    def test_sleeves_partition_the_non_cash_value(self, ctx: PortfolioContext) -> None:
        data = build_dashboard_data(ctx, "1M")
        assert [s.sleeve for s in data.sleeves] == [
            Sleeve.CORE,
            Sleeve.SATELLITE,
            Sleeve.CRYPTO,
            Sleeve.CONTRACTS,
        ]
        assert sum((s.value_pln for s in data.sleeves), D(0)) == data.total_pln - data.cash_pln
        core, satellite, crypto, contracts = data.sleeves
        assert core.value_pln > satellite.value_pln
        assert 0 < crypto.value_pln < satellite.value_pln
        assert core.return_on_cost_pct is not None
        assert contracts.return_on_cost_pct is None  # futures have no cost basis
        assert contracts.exposure_pln is not None
        assert contracts.exposure_pln > 0
        assert core.exposure_pln is None

    def test_accounts_add_up_to_the_total(self, ctx: PortfolioContext) -> None:
        data = build_dashboard_data(ctx, "1M")
        assert [a.account_id for a in data.accounts] == ["ike", "pln", "eur", "usd", "futures"]
        assert sum((a.value_pln for a in data.accounts), D(0)) == data.total_pln
        assert abs(sum((a.weight for a in data.accounts), D(0)) - 1) < D("1e-20")

    def test_a_position_bought_during_the_period_is_measured_from_its_purchase(
        self, ledger: DemoLedger
    ) -> None:
        later = demo_context(ledger, as_of=date(2026, 11, 2))  # the day the last future was opened
        data = build_dashboard_data(later, "1D")
        newest = next(p for p in data.positions if p.symbol == "FALEZ26")
        assert newest.period_return_pct is None  # bought today: nothing to measure yet
        older = next(p for p in data.positions if p.symbol == "FPKOZ26")
        assert older.period_return_pct is not None

    def test_dividends_cover_twelve_months_with_zeros_included(
        self, ledger: DemoLedger, ctx: PortfolioContext
    ) -> None:
        data = build_dashboard_data(ctx, "1M")
        assert len(data.dividends_by_month) == 12
        assert data.dividends_by_month[-1][0] == date(2026, 11, 1)
        assert any(value == 0 for _, value in data.dividends_by_month)
        summary = dividend_summary(ledger.entries, ctx.fx, AS_OF)
        expected = sum(
            (v for (y, m), v in summary.by_month.items() if date(y, m, 1) >= date(2025, 12, 1)),
            D(0),
        )
        assert data.dividends_net_12m_pln == expected
        assert data.margin_pln > 0


class TestSleeveResultForThePeriod:
    def test_the_whole_period_is_the_lifetime_result(self, ctx: PortfolioContext) -> None:
        for row in build_dashboard_data(ctx, "ALL").sleeves:
            assert row.period_pl_pln == row.lifetime_pl_pln
            assert row.period_return_pct == row.lifetime_return_pct

    @pytest.mark.parametrize("period", ["1W", "1M", "1Y"])
    def test_a_period_counts_value_moves_trades_and_dividends(self, period: str) -> None:
        start = AS_OF - timedelta(days=PERIOD_DAYS[period])
        entries: list[AnyEntry] = [
            _trade(Buy, "HELD", date(2024, 1, 2), 10, 100),
            _trade(Buy, "GONE", date(2024, 1, 2), 1, 50),
            _trade(Sell, "GONE", AS_OF, 1, 80),  # sold inside every period: +30 still counts
        ]
        prices = _StepPrices(start, before={"HELD": D(100), "GONE": D(50)}, after=D(120))
        ctx = PortfolioContext(
            entries,
            (Account("a", "A", "xtb", AccountKind.TAXABLE, Currency.PLN),),
            {
                s: InstrumentInfo(s, s, "stock", currency=Currency.PLN, sleeve=Sleeve.SATELLITE)
                for s in ("HELD", "GONE")
            },
            prices,
            _OneFx(),
            AS_OF,
        )
        satellite = build_dashboard_data(ctx, period).sleeves[1]
        assert satellite.period_pl_pln == D(230)  # 10 x 20 held, 30 on the sale
        # 1050 at the start less the 80 taken out by the sale
        assert satellite.period_return_pct == D(230) / D(970) * 100


def _trade(
    kind: type[Buy] | type[Sell], symbol: str, on: date, quantity: int, price: int
) -> AnyEntry:
    return kind(
        "a",
        on,
        f"{kind.__name__}:{symbol}",
        symbol,
        D(quantity),
        D(price),
        Currency.PLN,
        Money(D(0), Currency.PLN),
    )


class _StepPrices:
    def __init__(self, start: date, before: dict[str, Decimal], after: Decimal) -> None:
        self.start, self.before, self.after = start, before, after

    def price(self, symbol: str, day: date) -> Decimal:
        return self.before[symbol] if day <= self.start else self.after


class _OneFx:
    def rate_on_or_before(self, currency: Currency, day: date) -> Decimal:
        return D(1)
