"""The "result over time" block of the dashboard: the whole portfolio next to what the same money
would have done in market indices."""

from dataclasses import dataclass
from datetime import date, timedelta

from myportfolio.domain.fx import rate_before
from myportfolio.domain.ledger import Deposit, Withdrawal
from myportfolio.domain.performance import PerformancePoint, index_values, performance_series
from myportfolio.domain.portfolio import value_portfolio
from myportfolio.services.dashboard import PortfolioContext, period_start

PERFORMANCE_PERIODS = ("1M", "3M", "6M", "1Y", "YTD", "ALL")
DEFAULT_PERFORMANCE_PERIOD = "1Y"
BENCHMARKS = (("sp500", "S&P 500"), ("wig", "WIG"))
_DAYS = {"1M": 30, "3M": 90, "6M": 180, "1Y": 365}
POINTS = 60


@dataclass(frozen=True)
class BenchmarkLine:
    key: str
    name: str
    points: tuple[PerformancePoint, ...] | None  # on the portfolio's days; None: no prices


@dataclass(frozen=True)
class PerformanceData:
    period: str
    points: tuple[PerformancePoint, ...]
    benchmarks: tuple[BenchmarkLine, ...]


def _sample_days(start: date, end: date) -> list[date]:
    window = (end - start).days
    step = max(-(-window // POINTS), 1)
    # counted back from today, so the last stretch is never a stub
    days = [end - timedelta(days=offset) for offset in range(0, window, step)]
    return [start, *reversed(days)]


def build_performance(ctx: PortfolioContext, period: str) -> PerformanceData:
    if period not in PERFORMANCE_PERIODS:
        raise ValueError(f"unknown period {period!r}")
    first = period_start("ALL", ctx.as_of, ctx.entries)
    if period in _DAYS:
        start = ctx.as_of - timedelta(days=_DAYS[period])
    else:
        start = period_start(period, ctx.as_of, ctx.entries)
    start = max(start, first)  # nothing to compare before the first purchase

    values = [
        (
            day,
            value_portfolio(
                ctx.entries, ctx.accounts, ctx.instruments, ctx.prices, ctx.fx, day
            ).total_value_pln,
        )
        for day in _sample_days(start, ctx.as_of)
    ]
    flows = [
        (
            e.on,
            (e.amount.amount if isinstance(e, Deposit) else -e.amount.amount)
            * rate_before(ctx.fx, e.amount.currency, e.on),
        )
        for e in ctx.entries
        if isinstance(e, Deposit | Withdrawal) and not e.internal and start < e.on <= ctx.as_of
    ]
    whole = period == "ALL"
    points = performance_series(values, flows, over_paid_in=whole)
    days = [day for day, _ in values]
    lines = []
    for key, name in BENCHMARKS:
        benchmark = ctx.benchmarks.get(key)
        worth = index_values(benchmark, values[0][1], flows, days, ctx.fx) if benchmark else None
        line = performance_series(worth, flows, over_paid_in=whole) if worth else None
        lines.append(BenchmarkLine(key, name, line))
    return PerformanceData(period, points, tuple(lines))
