"""Turns ``PerformanceData`` into the chart block: lines, legend and the hover texts."""

from dataclasses import dataclass
from decimal import Decimal

from myportfolio.services.performance import PerformanceData
from myportfolio.web.charts import LineGeometry, line_chart
from myportfolio.web.display import shown
from myportfolio.web.formatting import format_date, format_money, format_percent

PERIOD_OPTIONS = (*((key, key) for key in ("1M", "3M", "6M", "1Y", "YTD")), ("ALL", "Całość"))
PORTFOLIO = "portfolio"
CAPITAL = "capital"
THOUSAND = Decimal(1000)


@dataclass(frozen=True)
class LegendItem:
    key: str  # also picks the line's style
    name: str
    return_pct: Decimal


@dataclass(frozen=True)
class AmountItem:
    key: str
    name: str
    amount: str


@dataclass(frozen=True)
class AmountsView:
    """The same block in money."""

    chart: LineGeometry
    ticks: tuple[str, ...]  # one label per gridline
    keys: tuple[str, ...]
    series: list[dict[str, str | float]]
    legend: tuple[AmountItem, ...]
    aria: str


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
    amounts: AmountsView
    currency: str


def _signed_percent(value: Decimal) -> str:
    return ("+" if value > 0 else "") + format_percent(value, 1)


def _signed_money(value: Decimal) -> str:
    return ("+" if value > 0 else "") + format_money(shown(value))


def _tick(value: Decimal) -> str:
    if abs(value) < THOUSAND:
        return f"{value:f}"
    return f"{(value / THOUSAND).normalize():f}".replace(".", ",") + " tys."


def _build_amounts(data: PerformanceData) -> AmountsView:
    drawn = [(PORTFOLIO, "Portfel", data.values), (CAPITAL, "Kapitał netto", data.capital)]
    drawn += [(b.key, b.name, b.worth) for b in data.benchmarks if b.worth is not None]
    chart = line_chart([values for _, _, values in drawn], include_zero=False)
    series: list[dict[str, str | float]] = []
    for i, point in enumerate(data.points):
        lines = []
        for key, name, values in drawn:
            text = f"{name}: {format_money(shown(values[i]))}"
            if key == PORTFOLIO:
                text += f" ({_signed_money(values[i] - data.capital[i])})"
            lines.append(text)
        series.append(
            {
                "x": round(chart.xs[i], 2),
                "y": round(chart.ys[0][i], 2),
                "label": format_date(point.day),
                "value": "\n".join(lines),
            }
        )
    legend = tuple(
        AmountItem(key, name, format_money(shown(values[-1]))) for key, name, values in drawn
    )
    return AmountsView(
        chart=chart,
        ticks=tuple(_tick(value) for value, _ in chart.ticks),
        keys=tuple(key for key, _, _ in drawn),
        series=series,
        legend=legend,
        aria="Wartość i kapitał netto: "
        + ", ".join(f"{item.name} {item.amount}" for item in legend),
    )


def build_performance_view(data: PerformanceData) -> PerformanceView:
    drawn = [(PORTFOLIO, "Portfel", tuple(point.return_pct for point in data.points))]
    drawn += [(b.key, b.name, b.returns) for b in data.benchmarks if b.returns is not None]
    chart = line_chart([values for _, _, values in drawn])

    series: list[dict[str, str | float]] = []
    for i, point in enumerate(data.points):
        lines = []
        for key, name, values in drawn:
            text = f"{name}: {_signed_percent(values[i])}"
            if key == PORTFOLIO:
                text += f" ({_signed_money(point.gain)})"
            lines.append(text)
        series.append(
            {
                "x": round(chart.xs[i], 2),
                "y": round(chart.ys[0][i], 2),
                "label": format_date(point.day),
                "value": "\n".join(lines),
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
        gain=_signed_money(gain),
        gain_sign=gain,
        first_day=format_date(data.points[0].day),
        last_day=format_date(data.points[-1].day),
        missing=tuple(b.name for b in data.benchmarks if b.returns is None),
        aria="Wynik w czasie: "
        + ", ".join(f"{item.name} {_signed_percent(item.return_pct)}" for item in legend),
        amounts=_build_amounts(data),
        currency=shown(Decimal(0)).currency.value,
    )
