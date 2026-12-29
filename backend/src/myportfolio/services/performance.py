"""The "result over time" block of the dashboard, in two units: the portfolio's time-weighted
return next to the change of market indices, and its value next to the net capital and what the same
money would be worth in those indices."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from myportfolio.domain.performance import (
    PerformancePoint,
    benchmark_returns,
    cut_days,
    net_capital,
    same_money_in,
    time_weighted_series,
)
from myportfolio.domain.portfolio import value_portfolio
from myportfolio.services.dashboard import PortfolioContext, external_flows, period_start

PERFORMANCE_PERIODS = ("1M", "3M", "6M", "1Y", "YTD", "ALL")
DEFAULT_PERFORMANCE_PERIOD = "1Y"
BENCHMARKS = (("sp500", "S&P 500"), ("wig", "WIG"))
_DAYS = {"1M": 30, "3M": 90, "6M": 180, "1Y": 365}
POINTS = 60


@dataclass(frozen=True)
class BenchmarkLine:
    key: str
    name: str
    returns: tuple[Decimal, ...] | None  # one per portfolio point; None: not enough prices
    worth: tuple[Decimal, ...] | None = None  # the same money in this index, one per point


@dataclass(frozen=True)
class PerformanceData:
    period: str
    points: tuple[PerformancePoint, ...]
    benchmarks: tuple[BenchmarkLine, ...]
    values: tuple[Decimal, ...] = ()  # the portfolio's value, one per point
    capital: tuple[Decimal, ...] = ()  # net money put in, one per point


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

    flows = external_flows(ctx, start)
    drawn = _sample_days(start, ctx.as_of)
    values = [
        (
            day,
            value_portfolio(
                ctx.entries, ctx.accounts, ctx.instruments, ctx.prices, ctx.fx, day
            ).total_value_pln,
        )
        for day in sorted({*drawn, *cut_days(start, ctx.as_of, flows)})
    ]
    shown = set(drawn)
    points = tuple(p for p in time_weighted_series(values, flows) if p.day in shown)
    days = [p.day for p in points]
    valued = dict(values)
    start_value = valued[start]
    # an index is also needed on the days money moved, to buy or sell it then
    priced = sorted({*days, *(on for on, _ in flows)})
    lines = []
    for key, name in BENCHMARKS:
        benchmark = ctx.benchmarks.get(key)
        returns = benchmark_returns(benchmark, priced, ctx.fx) if benchmark else None
        if returns is None:
            lines.append(BenchmarkLine(key, name, None))
            continue
        levels = {day: 1 + change / 100 for day, change in zip(priced, returns, strict=True)}
        lines.append(
            BenchmarkLine(
                key,
                name,
                tuple((levels[day] - 1) * 100 for day in days),
                same_money_in(levels, start_value, flows, days),
            )
        )
    return PerformanceData(
        period,
        points,
        tuple(lines),
        tuple(valued[day] for day in days),
        net_capital(start_value, flows, days),
    )
