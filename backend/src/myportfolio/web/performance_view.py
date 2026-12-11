"""Turns ``PerformanceData`` into the chart block: lines, legend and the hover texts."""

from dataclasses import dataclass
from decimal import Decimal

from myportfolio.services.performance import PerformanceData
from myportfolio.web.charts import LineGeometry, line_chart
from myportfolio.web.display import shown
from myportfolio.web.formatting import format_date, format_money, format_percent

PERIOD_OPTIONS = (*((key, key) for key in ("1M", "3M", "6M", "1Y", "YTD")), ("ALL", "Całość"))
PORTFOLIO = "portfolio"


@dataclass(frozen=True)
class LegendItem:
    key: str  # also picks the line's style
    name: str
    return_pct: Decimal


@dataclass(frozen=True)
class PerformanceView:
    period: str
    chart: LineGeometry
    keys: tuple[str, ...]  # one per line of the chart
    series: list[dict[str, str | float]]
    legend: tuple[LegendItem, ...]
    gain: str
    gain_sign: Decimal
    first_day: str
    last_day: str
    missing: tuple[str, ...]  # indices without prices for this period
    aria: str


def _signed_percent(value: Decimal) -> str:
    return ("+" if value > 0 else "") + format_percent(value, 1)


def _signed_money(value: Decimal) -> str:
    return ("+" if value > 0 else "") + format_money(shown(value))


def build_performance_view(data: PerformanceData) -> PerformanceView:
    drawn = [(PORTFOLIO, "Portfel", data.points)]
    drawn += [(b.key, b.name, b.points) for b in data.benchmarks if b.points is not None]
    chart = line_chart([[p.return_pct for p in points] for _, _, points in drawn])

    series: list[dict[str, str | float]] = []
    for i, point in enumerate(data.points):
        lines = [
            f"{name}: {_signed_percent(points[i].return_pct)} ({_signed_money(points[i].gain)})"
            for _, name, points in drawn
        ]
        series.append(
            {
                "x": round(chart.xs[i], 2),
                "y": round(chart.ys[0][i], 2),
                "label": format_date(point.day),
                "value": "\n".join(lines),
            }
        )

    legend = tuple(LegendItem(key, name, points[-1].return_pct) for key, name, points in drawn)
    gain = data.points[-1].gain
    return PerformanceView(
        period=data.period,
        chart=chart,
        keys=tuple(key for key, _, _ in drawn),
        series=series,
        legend=legend,
        gain=_signed_money(gain),
        gain_sign=gain,
        first_day=format_date(data.points[0].day),
        last_day=format_date(data.points[-1].day),
        missing=tuple(b.name for b in data.benchmarks if b.points is None),
        aria="Wynik w czasie: "
        + ", ".join(f"{item.name} {_signed_percent(item.return_pct)}" for item in legend),
    )
