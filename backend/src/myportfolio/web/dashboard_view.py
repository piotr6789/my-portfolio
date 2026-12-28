"""Turns the engine's ``DashboardData`` into what the dashboard template shows: Polish text
fragments, money objects and chart geometry. No calculations of its own."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from myportfolio.domain.money import Money
from myportfolio.domain.performance import Return
from myportfolio.domain.targets import TargetGap
from myportfolio.services.dashboard import (
    PERIOD_DAYS,
    DashboardData,
    HoldingsData,
    SleeveRow,
)
from myportfolio.web.charts import (
    AreaGeometry,
    Bar,
    DonutGeometry,
    area_chart,
    area_series,
    bar_chart,
    donut,
)
from myportfolio.web.display import shown
from myportfolio.web.formatting import format_date, format_money, format_percent
from myportfolio.web.slice_tips import SliceTip, result_tip

PERIODS = (*((key, key) for key in ("1D", "1W", "1M", "3M", "1Y", "YTD")), ("ALL", "Całość"))
PERIOD_LABELS = {
    "1D": "dziś",
    "1W": "ostatni tydzień",
    "1M": "ostatni miesiąc",
    "3M": "ostatnie 3 miesiące",
    "1Y": "ostatni rok",
    "YTD": "od początku roku",
    "ALL": "od pierwszego zakupu",
}
MONTHS = ("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")
HUNDRED = Decimal(100)
DONUT_TONES = 12


def month_tips(by_month: Sequence[tuple[date, Decimal]]) -> tuple[str, ...]:
    return tuple(
        f"{MONTHS[day.month - 1]} {day.year}: {format_money(shown(value))}"
        for day, value in by_month
    )


def _pln(amount: Decimal) -> Money:
    return shown(amount)


@dataclass(frozen=True)
class PositionView:
    account_id: str
    ticker: str
    name: str
    value: Money
    weight: Decimal  # percent
    gain: Money  # over the period chosen on the card
    price: Money | None  # one unit, as quoted
    return_pct: Decimal | None
    quantity: Decimal | None = None  # units held


@dataclass(frozen=True)
class HoldingsView:
    period: str
    period_label: str
    positions: tuple[PositionView, ...]


@dataclass(frozen=True)
class SleeveView:
    name: str
    caption: str
    tone: int
    value: Money
    weight: Decimal  # percent
    change: Money  # result over the chosen period, sales and dividends included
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
    paid_in_return_pct: Decimal | None
    investor_return: Return | None
    portfolio_return: Return | None
    show_returns: bool  # TWR and MWR say little about a period shorter than three months
    sleeves: tuple[SleeveView, ...]
    accounts: tuple[AccountView, ...]
    area: AreaGeometry
    area_series: list[dict[str, str | float]]
    donut: DonutGeometry
    donut_labels: tuple[str, ...]
    donut_aria: str
    donut_tips: tuple[SliceTip, ...]  # one per label
    companies: int
    bars: tuple[Bar, ...]
    bar_tips: tuple[str, ...]  # "lis 2026: 12,34 zł"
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


def _sleeve_note(row: SleeveRow, period: str) -> str:
    if row.exposure_pln is not None:
        return f"ekspozycja {format_money(_pln(row.exposure_pln))}"
    if period == "ALL":
        return "zysk od początku portfela"
    return f"zysk: {PERIOD_LABELS[period]}"


def build_dashboard_view(data: DashboardData) -> DashboardView:
    geometry = area_chart([value for _, value in data.series])
    series = area_series(
        geometry,
        [format_date(day) for day, _ in data.series],
        [format_money(_pln(value)) for _, value in data.series],
    )

    spot = [h for h in data.holdings if h.kind != "future"]
    # cash that would read "0%" gets no slice: its badge would only crowd the ring
    cash = data.cash_pln if data.cash_pln * 200 >= data.total_pln else Decimal(0)
    labels = (*(h.symbol for h in spot), "GOT")
    values = [*(h.value_pln for h in spot), max(cash, Decimal(0))]
    ring = donut(values, tones=[i % DONUT_TONES + 1 for i in range(len(values))])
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
        paid_in_return_pct=data.paid_in_return_pct,
        investor_return=data.investor_return,
        portfolio_return=data.portfolio_return,
        show_returns=(data.as_of - data.start).days >= PERIOD_DAYS["3M"],
        sleeves=tuple(
            SleeveView(
                s.name,
                s.caption,
                s.tone,
                _pln(s.value_pln),
                s.weight * HUNDRED,
                _pln(s.period_pl_pln),
                s.period_return_pct,
                _sleeve_note(s, data.period),
                s.gap,
            )
            for s in data.sleeves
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
        donut_tips=(
            *(result_tip(h.name, _pln(h.pl_pln), h.return_pct) for h in spot),
            SliceTip("Gotówka"),
        ),
        companies=len(spot),
        bars=bar_chart([max(value, Decimal(0)) for _, value in data.dividends_by_month]),
        bar_tips=month_tips(data.dividends_by_month),
        months=tuple(MONTHS[month.month - 1] for month, _ in data.dividends_by_month),
        current_month=len(data.dividends_by_month) - 1,
        dividend_total=_pln(data.dividends_net_12m_pln),
        history_note=_history_note(data.approximate_history),
    )


def build_holdings_view(data: HoldingsData) -> HoldingsView:
    return HoldingsView(
        data.period,
        PERIOD_LABELS[data.period],
        tuple(
            PositionView(
                row.holding.account_id,
                row.holding.symbol,
                row.holding.name,
                _pln(row.holding.value_pln),
                row.holding.weight * HUNDRED,
                _pln(row.gain_pln),
                row.holding.price,
                row.return_pct,
                row.holding.quantity,
            )
            for row in data.rows
        ),
    )
