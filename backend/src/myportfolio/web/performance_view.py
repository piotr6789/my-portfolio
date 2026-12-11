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
    return_pct: Decimal | None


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


def build_performance_view(data: PerformanceData) -> PerformanceView:
    portfolio = tuple(p.return_pct for p in data.points)
    drawn = [(PORTFOLIO, "Portfel", portfolio)]
    drawn += [(b.key, b.name, b.returns) for b in data.benchmarks if b.returns is not None]
    chart = line_chart([values for _, _, values in drawn])

    series: list[dict[str, str | float]] = []
    for i, point in enumerate(data.points):
        lines = [format_date(point.day)]
        for key, name, values in drawn:
            text = f"{name}: {_signed_percent(values[i])}"
            if key == PORTFOLIO:
                text += f" ({format_money(shown(point.gain))})"
            lines.append(text)
        series.append(
            {
                "x": round(chart.xs[i], 2),
                "y": round(chart.ys[0][i], 2),
                "label": lines[0],
                "value": "\n".join(lines[1:]),
            }
        )

    legend = tuple(LegendItem(key, name, values[-1]) for key, name, values in drawn)
    gain = data.points[-1].gain
    return PerformanceView(
        period=data.period,
        chart=chart,
        keys=tuple(key for key, _, _ in drawn),
        series=series,
        legend=legend,
        gain=("+" if gain > 0 else "") + format_money(shown(gain)),
        gain_sign=gain,
        first_day=format_date(data.points[0].day),
        last_day=format_date(data.points[-1].day),
        missing=tuple(b.name for b in data.benchmarks if b.returns is None),
        aria="Wynik w czasie: "
        + ", ".join(f"{name} {_signed_percent(values[-1])}" for _, name, values in drawn),
    )
