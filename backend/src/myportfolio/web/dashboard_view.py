"""Turns the engine's ``DashboardData`` into what the dashboard template shows: Polish text
fragments, money objects and chart geometry. No calculations of its own."""

from dataclasses import dataclass
from decimal import Decimal

from myportfolio.domain.money import Money
from myportfolio.domain.targets import TargetGap
from myportfolio.services.dashboard import DashboardData, SleeveRow
from myportfolio.web.charts import (
    AreaGeometry,
    Bar,
    DonutGeometry,
    area_chart,
    area_series,
    bar_chart,
    donut,
)
from myportfolio.web.display import from_pln
from myportfolio.web.formatting import format_date, format_money, format_percent

PERIODS = tuple((key, key) for key in ("1D", "1W", "1M", "3M", "1Y"))
PERIOD_LABELS = {
    "1D": "dziś",
    "1W": "ostatni tydzień",
    "1M": "ostatni miesiąc",
    "3M": "ostatnie 3 miesiące",
    "1Y": "ostatni rok",
}
MONTHS = ("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")
HUNDRED = Decimal(100)
TOP_POSITIONS_IN_DONUT = 4


def _pln(amount: Decimal) -> Money:
    return from_pln(amount)


@dataclass(frozen=True)
class PositionView:
    account_id: str
    ticker: str
    name: str
    value: Money
    weight: Decimal  # percent
    return_pct: Decimal | None  # price move over the period


@dataclass(frozen=True)
class SleeveView:
    name: str
    caption: str
    tone: int
    value: Money
    weight: Decimal  # percent
    change: Money  # result since purchase (futures: the unrealized result)
    return_pct: Decimal | None
    note: str
    gap: TargetGap | None = None


@dataclass(frozen=True)
class AccountView:
    name: str
    value: Money
    weight: Decimal  # percent
    tone: int


@dataclass(frozen=True)
class DashboardView:
    period: str
    period_label: str
    as_of: str
    total: Money
    change: Money
    return_pct: Decimal | None
    sleeves: tuple[SleeveView, ...]
    positions: tuple[PositionView, ...]
    accounts: tuple[AccountView, ...]
    area: AreaGeometry
    area_series: list[dict[str, str | float]]
    donut: DonutGeometry
    donut_labels: tuple[str, ...]
    donut_aria: str
    bars: tuple[Bar, ...]
    months: tuple[str, ...]
    current_month: int
    dividend_total: Money
    history_note: str = ""


MAX_NAMED_IN_NOTE = 5


def _history_note(symbols: tuple[str, ...]) -> str:
    if not symbols:
        return ""
    named = ", ".join(symbols[:MAX_NAMED_IN_NOTE])
    rest = len(symbols) - MAX_NAMED_IN_NOTE
    more = f" i {rest} innych" if rest > 0 else ""
    return f"Wykres jest częściowo szacowany (brak pełnych notowań: {named}{more})."


def _sleeve_note(row: SleeveRow) -> str:
    if row.exposure_pln is not None:
        return f"ekspozycja {format_money(_pln(row.exposure_pln))}"
    return "wynik od zakupu"


def build_dashboard_view(data: DashboardData) -> DashboardView:
    geometry = area_chart([value for _, value in data.series])
    series = area_series(
        geometry,
        [format_date(day) for day, _ in data.series],
        [format_money(_pln(value)) for _, value in data.series],
    )

    spot = [p for p in data.positions if p.kind != "future"]
    top = spot[:TOP_POSITIONS_IN_DONUT]
    other = sum((p.value_pln for p in spot[TOP_POSITIONS_IN_DONUT:]), Decimal(0))
    labels = (*(p.symbol for p in top), "INNE", "GOT")
    ring = donut([*(p.value_pln for p in top), other, data.cash_pln], tones=[1, 2, 3, 4, 5, 6])
    total = data.total_pln
    aria = "Struktura portfela: " + ", ".join(
        f"{labels[s.index]} {format_percent(s.share, 0)}" for s in ring.segments
    )

    return DashboardView(
        period=data.period,
        period_label=PERIOD_LABELS[data.period],
        as_of=format_date(data.as_of),
        total=_pln(total),
        change=_pln(data.change_pln),
        return_pct=data.return_pct,
        sleeves=tuple(
            SleeveView(
                s.name,
                s.caption,
                s.tone,
                _pln(s.value_pln),
                s.weight * HUNDRED,
                _pln(s.unrealized_pl_pln),
                s.return_on_cost_pct,
                _sleeve_note(s),
                s.gap,
            )
            for s in data.sleeves
        ),
        positions=tuple(
            PositionView(
                p.account_id,
                p.symbol,
                p.name,
                _pln(p.value_pln),
                p.weight * HUNDRED,
                p.period_return_pct,
            )
            for p in data.positions
        ),
        accounts=tuple(
            AccountView(a.name, _pln(a.value_pln), a.weight * HUNDRED, index % 5 + 1)
            for index, a in enumerate(data.accounts)
        ),
        area=geometry,
        area_series=series,
        donut=ring,
        donut_labels=labels,
        donut_aria=aria,
        bars=bar_chart([max(value, Decimal(0)) for _, value in data.dividends_by_month]),
        months=tuple(MONTHS[month.month - 1] for month, _ in data.dividends_by_month),
        current_month=len(data.dividends_by_month) - 1,
        dividend_total=_pln(data.dividends_net_12m_pln),
        history_note=_history_note(data.approximate_history),
    )
