"""Portfolio result over time next to the same money put into market indices."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from myportfolio.domain.money import Currency
from myportfolio.domain.performance import Benchmark, index_values, performance_series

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
    def test_each_day_is_measured_from_the_start(self) -> None:
        points = performance_series(values(100, 110, 99), [])
        assert [p.return_pct for p in points] == [D(0), D(10), D(-1)]
        assert [p.gain for p in points] == [D(0), D(10), D(-1)]

    def test_a_deposit_is_not_a_gain(self) -> None:
        points = performance_series(values(100, 110, 1110), [(DAYS[2], D(1000))])
        assert points[-1].gain == D(10)
        assert points[-1].return_pct == D(10)  # paid in on the last day: not yet at work

    def test_a_withdrawal_is_not_a_loss(self) -> None:
        points = performance_series(values(100, 50), [(DAYS[1], D(-50))])
        assert points[-1].return_pct == D(0)
        assert points[-1].gain == D(0)

    def test_over_the_whole_life_the_result_is_over_the_money_paid_in(self) -> None:
        # 10 000 earns 10%, then 100 000 more arrives
        flows = [(DAYS[1], D(10000)), (DAYS[3], D(100000))]
        points = performance_series(values(0, 10000, 11000, 111000), flows, over_paid_in=True)
        assert points[2].return_pct == D(10)
        assert points[-1].return_pct == D(1000) / D(110000) * 100

    def test_without_money_at_work_it_shows_zero(self) -> None:
        for whole in (False, True):
            assert performance_series(values(0, 0), [], over_paid_in=whole)[-1].return_pct == 0
        assert performance_series([], []) == ()

    @given(st.lists(st.integers(min_value=1, max_value=10**6), min_size=2, max_size=4))
    def test_without_flows_it_is_the_change_in_value(self, amounts: list[int]) -> None:
        for whole in (False, True):
            last = performance_series(values(*amounts), [], over_paid_in=whole)[-1]
            expected = (D(amounts[-1]) / D(amounts[0]) - 1) * 100
            assert abs(last.return_pct - expected) < D("0.000001")
            assert last.gain == amounts[-1] - amounts[0]


def index(closes: dict[date, str], currency: Currency = Currency.PLN) -> Benchmark:
    return Benchmark("x", "X", currency, {day: D(c) for day, c in closes.items()})


def worth(
    benchmark: Benchmark,
    days: list[date],
    start: int = 1000,
    flows: list[tuple[date, Decimal]] | None = None,
    fx: Fx | None = None,
) -> list[Decimal] | None:
    result = index_values(benchmark, D(start), flows or [], days, fx or Fx())
    return None if result is None else [value for _, value in result]


class TestSameMoneyInAnIndex:
    def test_the_starting_money_follows_the_index_with_gaps_carried_forward(self) -> None:
        benchmark = index({DAYS[0]: "200", DAYS[2]: "220"})
        assert worth(benchmark, DAYS[:3]) == [D(1000), D(1000), D(1100)]

    def test_a_deposit_buys_at_the_price_of_its_day(self) -> None:
        # 1000 buys 10 units, 600 buys 5 more at 120, all worth 150 at the end
        benchmark = index({DAYS[0]: "100", DAYS[1]: "120", DAYS[2]: "150"})
        assert worth(benchmark, DAYS[:3], flows=[(DAYS[1], D(600))]) == [D(1000), D(1800), D(2250)]

    def test_a_withdrawal_sells(self) -> None:
        benchmark = index({DAYS[0]: "100", DAYS[1]: "200"})
        assert worth(benchmark, DAYS[:2], flows=[(DAYS[1], D(-500))]) == [D(1000), D(1500)]

    def test_a_foreign_index_includes_the_exchange_rate(self) -> None:
        benchmark = index({DAYS[0]: "100", DAYS[1]: "100"}, Currency.USD)
        fx = Fx({DAYS[0]: "4", DAYS[1]: "5"})
        assert worth(benchmark, DAYS[:2], fx=fx) == [D(1000), D(1250)]

    def test_a_weekend_at_the_start_is_fine(self) -> None:
        benchmark = index({DAYS[2]: "100", DAYS[3]: "101"})
        assert worth(benchmark, DAYS) == [D(1000), D(1000), D(1000), D(1010)]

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
        assert worth(index(closes), DAYS) is None

    def test_no_exchange_rate_gives_no_line(self) -> None:
        benchmark = index({DAYS[0]: "1", DAYS[3]: "2"}, Currency.USD)
        assert worth(benchmark, DAYS) is None
