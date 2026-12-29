"""The two ways of measuring a return, as portfolio trackers (e.g. FundStat) define them, and the
change of a market index to compare with.

* Time-weighted (TWR, "the portfolio's result"): the period is cut at every deposit and
  withdrawal and the returns of the pieces are multiplied, so money moved in or out has no effect.
  This is the one comparable with an index.
* Money-weighted (MWR, "the investor's return"): the XIRR of the dated flows, so it matters when
  and how much was paid in. The figure for the period is the annual rate compounded over it."""

from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, localcontext
from itertools import pairwise

from myportfolio.domain.fx import FxRates
from myportfolio.domain.money import Currency
from myportfolio.domain.returns import xirr

ZERO = Decimal(0)
ONE = Decimal(1)
HUNDRED = Decimal(100)
YEAR = 365
START_SLACK = timedelta(days=7)  # weekends and holidays at the start of a period
STALE_AFTER = timedelta(days=10)


@dataclass(frozen=True)
class PerformancePoint:
    day: date
    return_pct: Decimal  # time-weighted, since the first point
    gain: Decimal  # money earned or lost since the first point


@dataclass(frozen=True)
class Return:
    period_pct: Decimal
    annual_pct: Decimal | None  # only for periods of a year or more


@dataclass(frozen=True)
class Benchmark:
    key: str
    name: str
    currency: Currency
    closes: Mapping[date, Decimal]


def cut_days(start: date, end: date, flows: Iterable[tuple[date, Decimal]]) -> list[date]:
    """The days a time-weighted return needs a valuation on: both ends, every day money moved and
    the day before it."""
    days = {start, end}
    for on, _ in flows:
        if start < on <= end:
            days |= {on, on - timedelta(days=1)}
    return sorted(d for d in days if start <= d <= end)


def time_weighted_series(
    values: Sequence[tuple[date, Decimal]], flows: Sequence[tuple[date, Decimal]]
) -> tuple[PerformancePoint, ...]:
    """``values`` on ascending days that include every ``cut_days`` day; ``flows`` the external
    money (deposits positive). A deposit counts as working from the start of its day, a withdrawal
    leaves at the end of it."""
    if not values:
        return ()
    points = [PerformancePoint(values[0][0], ZERO, ZERO)]
    growth = ONE
    gain = ZERO
    for (start, before), (end, after) in pairwise(values):
        moved = [amount for on, amount in flows if start < on <= end]
        paid_in = sum((a for a in moved if a > 0), ZERO)
        taken_out = -sum((a for a in moved if a < 0), ZERO)
        base = before + paid_in
        if base > 0:
            growth *= (after + taken_out) / base
        gain += after - before - paid_in + taken_out
        points.append(PerformancePoint(end, (growth - 1) * HUNDRED, gain))
    return tuple(points)


def _compound(rate: Decimal, exponent: Decimal) -> Decimal:
    """``(1 + rate) ** exponent - 1`` for fractions; a total loss stays a total loss."""
    if rate <= -1:
        return -ONE
    with localcontext() as context:
        context.prec = 40
        return ((1 + rate).ln() * exponent).exp() - 1


def time_weighted_return(period_pct: Decimal, days: int) -> Return:
    annual = None
    if days >= YEAR:
        annual = _compound(period_pct / HUNDRED, Decimal(YEAR) / days) * HUNDRED
    return Return(period_pct, annual)


def money_weighted_return(
    start_value: Decimal,
    end_value: Decimal,
    flows: Iterable[tuple[date, Decimal]],
    start: date,
    end: date,
) -> Return | None:
    """``None`` when the flows allow no rate (nothing invested, or no length)."""
    days = (end - start).days
    if days <= 0:
        return None
    cash = [(start, -start_value)]
    cash += [(on, -amount) for on, amount in flows if start < on <= end]
    cash.append((end, end_value))
    if days < YEAR:
        # The rate does not depend on the unit of time, so a short period is stretched to a year
        # and solved for directly: annualized, a few bad days would be out of any sensible range.
        cash = [
            (start + timedelta(days=round((on - start).days * YEAR / days)), amount)
            for on, amount in cash
        ]
        rate = xirr(cash)
        return None if rate is None else Return(rate * HUNDRED, None)
    annual = xirr(cash)
    if annual is None:
        return None
    return Return(_compound(annual, Decimal(days) / YEAR) * HUNDRED, annual * HUNDRED)


def benchmark_returns(
    benchmark: Benchmark, days: Sequence[date], fx: FxRates
) -> tuple[Decimal, ...] | None:
    """The index's change since the first day, in percent, in the currency ``fx`` converts to at
    each day's rate (so a dollar index includes what the dollar did).

    ``None`` when its prices do not cover the whole stretch: a line starting later would compare
    different periods."""
    known = sorted(benchmark.closes)
    if not known or not days:
        return None
    if known[0] > days[0] + START_SLACK or known[-1] < days[-1] - STALE_AFTER:
        return None

    def value(day: date) -> Decimal:
        close_day = known[max(bisect_right(known, day) - 1, 0)]
        return benchmark.closes[close_day] * fx.rate_on_or_before(benchmark.currency, day)

    try:
        base = value(days[0])
        return tuple((value(day) / base - 1) * HUNDRED for day in days)
    except KeyError:  # no exchange rate for the index's currency
        return None


def net_capital(
    start_value: Decimal, flows: Sequence[tuple[date, Decimal]], days: Sequence[date]
) -> tuple[Decimal, ...]:
    """The owner's money at work on each day: what was there on the first one plus deposits less
    withdrawals since, with no gains or losses."""
    return tuple(
        start_value + sum((a for on, a in flows if days[0] < on <= day), ZERO) for day in days
    )


def same_money_in(
    levels: Mapping[date, Decimal],
    start_value: Decimal,
    flows: Sequence[tuple[date, Decimal]],
    days: Sequence[date],
) -> tuple[Decimal, ...]:
    """What the net capital would be worth in an index: the starting value buys it on the first day,
    every deposit buys more and every withdrawal sells some at that day's level.

    ``levels`` is the index on every day in ``days`` and every day money moved."""
    units = start_value / levels[days[0]]
    waiting = sorted((on, a) for on, a in flows if days[0] < on <= days[-1])
    worth = []
    for day in days:
        while waiting and waiting[0][0] <= day:
            on, amount = waiting.pop(0)
            units += amount / levels[on]
        worth.append(units * levels[day])
    return tuple(worth)
