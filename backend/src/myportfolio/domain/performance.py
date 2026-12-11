"""Performance over time, next to what the same money would have done in a market index.

The portfolio's figure on each day is computed like the headline of the value card: the result
(value - starting value - net money put in) as a Modified Dietz return, or, over the whole life of
the portfolio, over the money paid in. An index gets exactly the same money on the same days: the
starting value buys it on the first day, every deposit buys more and every withdrawal sells."""

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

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
    return_pct: Decimal  # since the first point
    gain: Decimal  # money earned or lost since the first point


@dataclass(frozen=True)
class Benchmark:
    key: str
    name: str
    currency: Currency
    closes: Mapping[date, Decimal]


def performance_series(
    values: Sequence[tuple[date, Decimal]],
    flows: Sequence[tuple[date, Decimal]],
    *,
    over_paid_in: bool = False,
) -> tuple[PerformancePoint, ...]:
    """``values`` on ascending days, the first being the starting point; ``flows`` the external
    money (deposits positive). ``over_paid_in`` is the whole-life measure. A day without any money
    at work shows 0%."""
    if not values:
        return ()
    start, start_value = values[0]
    points = [PerformancePoint(start, ZERO, ZERO)]
    for day, value in values[1:]:
        moved = [(on, amount) for on, amount in flows if start < on <= day]
        net = sum((amount for _, amount in moved), ZERO)
        gain = value - start_value - net
        if over_paid_in:
            paid_in = start_value + net
            pct = gain / paid_in * HUNDRED if paid_in > 0 else ZERO
        else:
            result = modified_dietz(start_value, value, moved, start, day)
            pct = result.return_pct if result else ZERO
        points.append(PerformancePoint(day, pct, gain))
    return tuple(points)


def index_values(
    benchmark: Benchmark,
    start_value: Decimal,
    flows: Sequence[tuple[date, Decimal]],
    days: Sequence[date],
    fx: FxRates,
) -> tuple[tuple[date, Decimal], ...] | None:
    """What the money would be worth on each day had it been in the index, in the currency ``fx``
    converts to (so a dollar index includes what the dollar did).

    ``None`` when the index's prices do not cover the whole stretch: a line starting later would
    compare different periods."""
    known = sorted(benchmark.closes)
    if not known or not days:
        return None
    if known[0] > days[0] + START_SLACK or known[-1] < days[-1] - STALE_AFTER:
        return None

    def price(day: date) -> Decimal:
        close_day = known[max(bisect_right(known, day) - 1, 0)]
        return benchmark.closes[close_day] * fx.rate_on_or_before(benchmark.currency, day)

    try:
        start_units = start_value / price(days[0])
        bought = [(on, amount / price(on)) for on, amount in flows if on > days[0]]
        return tuple(
            (day, (start_units + sum((u for on, u in bought if on <= day), ZERO)) * price(day))
            for day in days
        )
    except KeyError:  # no exchange rate for the index's currency
        return None
