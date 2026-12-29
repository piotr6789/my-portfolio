"""Time-weighted and money-weighted returns, and the index to compare with."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from myportfolio.domain.money import Currency
from myportfolio.domain.performance import (
    Benchmark,
    benchmark_returns,
    cut_days,
    money_weighted_return,
    net_capital,
    same_money_in,
    time_weighted_return,
    time_weighted_series,
)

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


class TestTimeWeighted:
    def test_returns_of_consecutive_pieces_are_multiplied(self) -> None:
        points = time_weighted_series(values(100, 110, 99), [])
        assert [p.return_pct for p in points] == [D(0), D(10), D(-1)]
        assert [p.gain for p in points] == [D(0), D(10), D(-1)]

    def test_a_deposit_has_no_effect_however_large(self) -> None:
        # 10 000 earns 10%, then 100 000 more arrives and nothing moves
        points = time_weighted_series(values(10000, 11000, 111000), [(DAYS[2], D(100000))])
        assert points[-1].return_pct == D(10)
        assert points[-1].gain == D(1000)

    def test_a_withdrawal_is_not_a_loss(self) -> None:
        points = time_weighted_series(values(100, 50), [(DAYS[1], D(-50))])
        assert points[-1].return_pct == D(0)
        assert points[-1].gain == D(0)

    def test_the_first_money_counts_from_the_day_it_arrives(self) -> None:
        points = time_weighted_series(values(0, 99), [(DAYS[1], D(100))])
        assert points[-1].return_pct == D(-1)
        assert points[-1].gain == D(-1)

    def test_without_money_nothing_happens(self) -> None:
        assert time_weighted_series(values(0, 0), [])[-1].return_pct == 0
        assert time_weighted_series([], []) == ()

    def test_it_is_cut_on_every_flow_day_and_the_day_before(self) -> None:
        flows = [(DAYS[2], D(1)), (DAYS[0], D(1))]  # the starting day is already in the value
        assert cut_days(DAYS[0], DAYS[3], flows) == [DAYS[0], DAYS[1], DAYS[2], DAYS[3]]
        assert cut_days(DAYS[0], DAYS[3], []) == [DAYS[0], DAYS[3]]

    def test_a_year_or_more_is_also_given_per_year(self) -> None:
        two_years = time_weighted_return(D(21), 730)
        assert two_years.annual_pct is not None
        assert abs(two_years.annual_pct - D(10)) < D("0.000001")
        assert time_weighted_return(D(21), 90).annual_pct is None
        assert time_weighted_return(D(-100), 730).annual_pct == D(-100)

    @given(st.lists(st.integers(min_value=1, max_value=10**6), min_size=2, max_size=4))
    def test_without_flows_it_is_the_change_in_value(self, amounts: list[int]) -> None:
        last = time_weighted_series(values(*amounts), [])[-1]
        expected = (D(amounts[-1]) / D(amounts[0]) - 1) * 100
        assert abs(last.return_pct - expected) < D("0.000001")
        assert last.gain == amounts[-1] - amounts[0]


class TestMoneyWeighted:
    START = date(2024, 1, 1)

    def test_two_years_at_ten_percent(self) -> None:
        end = self.START + timedelta(days=730)
        result = money_weighted_return(D(100), D(121), [], self.START, end)
        assert result is not None
        assert result.annual_pct is not None
        assert abs(result.annual_pct - 10) < D("0.0001")
        assert abs(result.period_pct - 21) < D("0.0001")

    def test_a_short_period_is_not_annualized(self) -> None:
        end = self.START + timedelta(days=30)
        result = money_weighted_return(D(100), D(90), [], self.START, end)
        assert result is not None
        assert result.annual_pct is None
        assert abs(result.period_pct + 10) < D("0.0001")

    def test_a_large_late_deposit_drags_it_towards_what_that_money_did(self) -> None:
        # +10% on 100, then 1000 more just before a flat end: far less than 10% on the money
        middle, end = self.START + timedelta(days=180), self.START + timedelta(days=365)
        result = money_weighted_return(D(100), D(1110), [(middle, D(1000))], self.START, end)
        assert result is not None
        assert D(0) < result.period_pct < D(3)

    @pytest.mark.parametrize("days", [0, 30, 400])
    def test_nothing_invested_gives_no_rate(self, days: int) -> None:
        end = self.START + timedelta(days=days)
        assert money_weighted_return(D(0), D(0), [], self.START, end) is None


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


def test_net_capital_follows_deposits_and_withdrawals_only() -> None:
    days = [date(2026, 1, 1), date(2026, 1, 5), date(2026, 1, 9)]
    flows = [(date(2026, 1, 1), D(7)), (date(2026, 1, 3), D(50)), (date(2026, 1, 9), D(-30))]
    # money moved on the first day is already in the starting value
    assert net_capital(D(100), flows, days) == (D(100), D(150), D(120))


def test_the_same_money_in_an_index_buys_and_sells_at_the_days_level() -> None:
    days = [date(2026, 1, 1), date(2026, 1, 9)]
    levels = {days[0]: D(1), date(2026, 1, 3): D(2), date(2026, 1, 5): D(4), days[1]: D(3)}
    flows = [(date(2026, 1, 5), D(-40)), (date(2026, 1, 3), D(50))]
    # 100 units, 25 more at 2, 10 sold at 4: 115 units worth 3 each
    assert same_money_in(levels, D(100), flows, days) == (D(100), D(345))
