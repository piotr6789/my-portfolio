"""Performance over time, comparable with a market index.

The portfolio's line is the time-weighted return: the chain of the returns between consecutive
sample days, each excluding the money moved in or out (Modified Dietz). Deposits therefore never
look like gains, which is what makes the line comparable with an index. The amount next to it is
the plain result: value now - value at the start - net money put in."""

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

from myportfolio.domain.fx import FxRates
from myportfolio.domain.money import Currency
from myportfolio.domain.returns import modified_dietz

ZERO = Decimal(0)
HUNDRED = Decimal(100)
START_SLACK = timedelta(days=7)  # weekends and holidays at the start of a period
STALE_AFTER = timedelta(days=10)


@dataclass(frozen=True)
class PerformancePoint:
    day: date
    return_pct: Decimal  # time-weighted, since the first point
    gain: Decimal  # money earned or lost since the first point


@dataclass(frozen=True)
class Benchmark:
    key: str
    name: str
    currency: Currency
    closes: Mapping[date, Decimal]


def performance_series(
    values: Sequence[tuple[date, Decimal]], flows: Sequence[tuple[date, Decimal]]
) -> tuple[PerformancePoint, ...]:
    """``values`` are the portfolio's value on ascending sample days, ``flows`` the external money
    (deposits positive). A flow belongs to the stretch that ends on or after its day."""
    if not values:
        return ()
    points = [PerformancePoint(values[0][0], ZERO, ZERO)]
    growth = Decimal(1)
    gain = ZERO
    for (start, before), (end, after) in pairwise(values):
        moved = [(day, amount) for day, amount in flows if start < day <= end]
        net = sum((amount for _, amount in moved), ZERO)
        step = after - before - net
        gain += step
        result = modified_dietz(before, after, moved, start, end)
        if result is not None:
            growth *= 1 + result.return_pct / HUNDRED
        elif before + net > 0:
            # the first money arrived on the last day: it was all the capital there was
            growth *= 1 + step / (before + net)
        points.append(PerformancePoint(end, (growth - 1) * HUNDRED, gain))
    return tuple(points)


def benchmark_returns(
    benchmark: Benchmark, days: Sequence[date], fx: FxRates
) -> tuple[Decimal, ...] | None:
    """The index's change since the first day, in percent, measured in the currency ``fx``
    converts to (so a dollar index includes what the dollar did).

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
