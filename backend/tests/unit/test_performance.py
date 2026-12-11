"""Portfolio result over time next to market indices."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from myportfolio.domain.money import Currency
from myportfolio.domain.performance import Benchmark, benchmark_returns, performance_series

D = Decimal
DAYS = [date(2026, 1, 1) + timedelta(days=i) for i in range(4)]


def values(*amounts: int) -> list[tuple[date, Decimal]]:
    return [(day, D(a)) for day, a in zip(DAYS, amounts, strict=False)]


class Fx:
    def __init__(self, rates: dict[date, str] | None = None) -> None:
        self.rates = rates

    def rate_on_or_before(self, currency: Currency, day: date) -> Decimal:
        if currency is Currency.PLN:
            return D(1)
        if self.rates is None:
            raise KeyError(currency)
        return D(self.rates[day])


class TestPortfolioLine:
    def test_returns_of_consecutive_stretches_are_chained(self) -> None:
        points = performance_series(values(100, 110, 99), [])
        assert [p.return_pct for p in points] == [D(0), D(10), D("-1.0")]
        assert [p.gain for p in points] == [D(0), D(10), D(-1)]

    def test_a_deposit_is_not_a_gain(self) -> None:
        # +10%, then 1000 paid in on the last day of a flat stretch
        points = performance_series(values(100, 110, 1110), [(DAYS[2], D(1000))])
        assert points[-1].return_pct == D(10)
        assert points[-1].gain == D(10)

    def test_a_withdrawal_is_not_a_loss(self) -> None:
        points = performance_series(values(100, 50), [(DAYS[1], D(-50))])
        assert points[-1].return_pct == D(0)
        assert points[-1].gain == D(0)

    def test_the_first_money_counts_from_the_day_it_arrives(self) -> None:
        points = performance_series(values(0, 99), [(DAYS[1], D(100))])
        assert points[-1].return_pct == D(-1)
        assert points[-1].gain == D(-1)

    def test_an_empty_stretch_changes_nothing(self) -> None:
        assert performance_series(values(0, 0), [])[-1].return_pct == D(0)
        assert performance_series([], []) == ()

    @given(st.lists(st.integers(min_value=1, max_value=10**6), min_size=2, max_size=4))
    def test_without_flows_it_is_the_change_in_value(self, amounts: list[int]) -> None:
        last = performance_series(values(*amounts), [])[-1]
        expected = (D(amounts[-1]) / D(amounts[0]) - 1) * 100
        assert abs(last.return_pct - expected) < D("0.000001")
        assert last.gain == amounts[-1] - amounts[0]


def index(closes: dict[date, str], currency: Currency = Currency.PLN) -> Benchmark:
    return Benchmark("x", "X", currency, {day: D(c) for day, c in closes.items()})


class TestIndexLine:
    def test_change_since_the_first_day_with_gaps_carried_forward(self) -> None:
        benchmark = index({DAYS[0]: "200", DAYS[2]: "220"})
        assert benchmark_returns(benchmark, DAYS[:3], Fx()) == (D(0), D(0), D(10))

    def test_a_foreign_index_includes_the_exchange_rate(self) -> None:
        benchmark = index({DAYS[0]: "100", DAYS[1]: "100"}, Currency.USD)
        fx = Fx({DAYS[0]: "4", DAYS[1]: "5"})
        assert benchmark_returns(benchmark, DAYS[:2], fx) == (D(0), D(25))

    def test_a_weekend_at_the_start_is_fine(self) -> None:
        benchmark = index({DAYS[2]: "100", DAYS[3]: "101"})
        assert benchmark_returns(benchmark, DAYS, Fx()) == (D(0), D(0), D(0), D(1))

    @pytest.mark.parametrize(
        "closes",
        [
            {},
            {DAYS[0] + timedelta(days=30): "100"},  # starts too late
            {DAYS[0] - timedelta(days=60): "100"},  # stopped long ago
        ],
    )
    def test_prices_that_do_not_cover_the_period_give_no_line(
        self, closes: dict[date, str]
    ) -> None:
        assert benchmark_returns(index(closes), DAYS, Fx()) is None

    def test_no_exchange_rate_gives_no_line(self) -> None:
        benchmark = index({DAYS[0]: "1", DAYS[3]: "2"}, Currency.USD)
        assert benchmark_returns(benchmark, DAYS, Fx()) is None
