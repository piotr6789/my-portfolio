"""Synthetic dashboard data for the Phase 1 prototype (replaced by the real engine in Phase 3).

Everything here is fictional and deterministic: invented tickers, fixed returns, no randomness.
The arithmetic is consistent (sleeves add up to the total, period change and return agree) so the
UI is built against realistic relationships. All money is ``Decimal`` in PLN.
"""

import math
import zlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

from myportfolio.domain.money import Currency, Money
from myportfolio.web.charts import (
    AreaGeometry,
    Bar,
    DonutGeometry,
    area_chart,
    area_series,
    bar_chart,
    donut,
)
from myportfolio.web.formatting import format_date, format_money, format_percent

AS_OF = date(2026, 11, 27)  # the demo snapshot date
PERIOD_KEYS = ("1D", "1W", "1M", "3M", "1Y")
PERIODS = tuple((key, key) for key in PERIOD_KEYS)
DEFAULT_PERIOD = "1M"

PERIOD_LABELS = {
    "1D": "dziś",
    "1W": "ostatni tydzień",
    "1M": "ostatni miesiąc",
    "3M": "ostatnie 3 miesiące",
    "1Y": "ostatni rok",
}
_PERIOD_DAYS = {"1D": 1, "1W": 7, "1M": 30, "3M": 90, "1Y": 365}
_PERIOD_POINTS = {"1D": 24, "1W": 28, "1M": 30, "3M": 45, "1Y": 52}
_PERIOD_SCALE = {"1D": "0.01", "1W": "0.04", "1M": "0.12", "3M": "0.30", "1Y": "1"}


class _SleeveMeta(NamedTuple):
    key: str
    name: str
    caption: str
    tone: int


SLEEVES = (
    _SleeveMeta("core", "Core", "ETF", 1),
    _SleeveMeta("satellite", "Satellite", "Akcje", 2),
    _SleeveMeta("contracts", "Kontrakty", "Futures", 3),
)

# ticker, name, sleeve, account, value in PLN, base 1Y return in percent
_POSITIONS = (
    ("WRLD", "Global equity ETF", "core", "IKE", "58400.00", "11.4"),
    ("SP5X", "US large caps ETF", "core", "Konto PLN", "36900.00", "14.8"),
    ("EMRG", "Emerging markets ETF", "core", "IKE", "13200.00", "-2.3"),
    ("BOND", "Global bond ETF", "core", "IKE", "10500.00", "3.1"),
    ("NOVA", "Nova Systems", "satellite", "Konto USD", "12800.00", "26.5"),
    ("ORBT", "Orbit Semiconductors", "satellite", "Konto USD", "11300.00", "41.2"),
    ("HELX", "Helix Biotech", "satellite", "Konto EUR", "7600.00", "-12.7"),
    ("KRMN", "Kramer Bank", "satellite", "Konto PLN", "8400.00", "18.9"),
    ("ZEUS", "Zeus Energy", "satellite", "Konto PLN", "5900.00", "6.4"),
    ("FWIG", "Index future, Dec", "contracts", "Konto futures", "8700.00", "9.6"),
    ("FBNK", "Bank stock future", "contracts", "Konto futures", "5400.00", "-5.2"),
    ("FENR", "Energy stock future", "contracts", "Konto futures", "3900.00", "7.7"),
)
ACCOUNT_ORDER = ("IKE", "Konto PLN", "Konto EUR", "Konto USD", "Konto futures")
MONTHS = ("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")
DIVIDENDS = tuple(Decimal(v) for v in (120, 0, 340, 90, 410, 150, 80, 0, 520, 210, 180, 0))

_HUNDRED = Decimal(100)
_CENT = Decimal("0.01")


def _money(amount: Decimal) -> Money:
    return Money(amount.quantize(_CENT, rounding=ROUND_HALF_UP), Currency.PLN)


@dataclass(frozen=True)
class Position:
    ticker: str
    name: str
    sleeve: str
    account: str
    value: Money
    weight: Decimal  # percent of the portfolio
    change: Money  # change over the period, PLN
    return_pct: Decimal  # return over the period, percent


@dataclass(frozen=True)
class SleeveSummary:
    key: str
    name: str
    caption: str
    tone: int
    value: Money
    weight: Decimal
    change: Money
    return_pct: Decimal


@dataclass(frozen=True)
class AccountSummary:
    name: str
    value: Money
    weight: Decimal
    tone: int


@dataclass(frozen=True)
class DashboardView:
    period: str
    period_label: str
    as_of: str
    total: Money
    change: Money
    return_pct: Decimal
    sleeves: tuple[SleeveSummary, ...]
    positions: tuple[Position, ...]  # all, largest first
    accounts: tuple[AccountSummary, ...]
    area: AreaGeometry
    area_series: list[dict[str, str | float]]
    donut: DonutGeometry
    donut_labels: tuple[str, ...]
    donut_aria: str
    bars: tuple[Bar, ...]
    dividend_total: Money
    months: tuple[str, ...]
    current_month: int


def period_return(base_1y: Decimal, ticker: str, period: str) -> Decimal:
    """Deterministic, plausible return for a period (a scaled 1Y base plus a stable offset)."""
    offset = Decimal((zlib.crc32(f"{ticker}{period}".encode()) % 13) - 6) / Decimal(20)
    value = base_1y * Decimal(_PERIOD_SCALE[period]) + (offset if period != "1Y" else Decimal(0))
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def _change(value: Decimal, return_pct: Decimal) -> Decimal:
    """Absolute change given the *current* value and the return over the period."""
    return value - value / (1 + return_pct / _HUNDRED)


def _total_return(value: Decimal, change: Decimal) -> Decimal:
    start = value - change
    return (
        (change / start * _HUNDRED).quantize(_CENT, rounding=ROUND_HALF_UP) if start else Decimal(0)
    )


def _value_series(total: Decimal, change: Decimal, period: str) -> list[Decimal]:
    count = _PERIOD_POINTS[period]
    start = total - change
    amplitude = float(total) * 0.006
    values = []
    for i in range(count):
        t = i / (count - 1)
        wave = amplitude * math.sin(math.pi * t) * math.sin(3.2 * math.pi * t)
        values.append((start + change * Decimal(t) + Decimal(wave)).quantize(_CENT))
    values[0], values[-1] = start.quantize(_CENT), total.quantize(_CENT)  # exact endpoints
    return values


def _labels(period: str) -> list[str]:
    count = _PERIOD_POINTS[period]
    if period == "1D":
        return [f"{h:02d}:00" for h in range(count)]
    end = datetime.combine(AS_OF, datetime.min.time())
    step = timedelta(days=_PERIOD_DAYS[period] / (count - 1))
    return [format_date((end - step * (count - 1 - i)).date()) for i in range(count)]


def build_dashboard(period: str = DEFAULT_PERIOD) -> DashboardView:
    if period not in _PERIOD_SCALE:
        raise ValueError(f"unknown period {period!r}")

    total_value = sum((Decimal(p[4]) for p in _POSITIONS), Decimal(0))
    positions: list[Position] = []
    for ticker, name, sleeve, account, raw_value, base in _POSITIONS:
        value = Decimal(raw_value)
        ret = period_return(Decimal(base), ticker, period)
        positions.append(
            Position(
                ticker,
                name,
                sleeve,
                account,
                _money(value),
                (value / total_value * _HUNDRED).quantize(_CENT, rounding=ROUND_HALF_UP),
                _money(_change(value, ret)),
                ret,
            )
        )
    positions.sort(key=lambda p: p.value.amount, reverse=True)

    total_change = sum((p.change.amount for p in positions), Decimal(0))

    sleeves = []
    for meta in SLEEVES:
        members = [p for p in positions if p.sleeve == meta.key]
        value = sum((p.value.amount for p in members), Decimal(0))
        change = sum((p.change.amount for p in members), Decimal(0))
        sleeves.append(
            SleeveSummary(
                meta.key,
                meta.name,
                meta.caption,
                meta.tone,
                _money(value),
                (value / total_value * _HUNDRED).quantize(_CENT, rounding=ROUND_HALF_UP),
                _money(change),
                _total_return(value, change),
            )
        )

    accounts = []
    for index, account in enumerate(ACCOUNT_ORDER):
        value = sum((p.value.amount for p in positions if p.account == account), Decimal(0))
        accounts.append(
            AccountSummary(
                account,
                _money(value),
                (value / total_value * _HUNDRED).quantize(_CENT, rounding=ROUND_HALF_UP),
                index % 5 + 1,
            )
        )

    series_values = _value_series(total_value, total_change, period)
    geometry = area_chart(series_values)
    series = area_series(
        geometry, _labels(period), [format_money(_money(v)) for v in series_values]
    )

    top = positions[:5]
    other = sum((p.value.amount for p in positions[5:]), Decimal(0))
    donut_values = [p.value.amount for p in top] + [other]
    donut_labels = (*(p.ticker for p in top), "INNE")

    built_donut = donut(donut_values, tones=[1, 2, 3, 4, 5, 6])

    return DashboardView(
        period=period,
        period_label=PERIOD_LABELS[period],
        as_of=format_date(AS_OF),
        total=_money(total_value),
        change=_money(total_change),
        return_pct=_total_return(total_value, total_change),
        sleeves=tuple(sleeves),
        positions=tuple(positions),
        accounts=tuple(accounts),
        area=geometry,
        area_series=series,
        donut=built_donut,
        donut_labels=donut_labels,
        donut_aria="Struktura portfela: "
        + ", ".join(
            f"{donut_labels[s.index]} {format_percent(s.share, 0)}" for s in built_donut.segments
        ),
        bars=bar_chart(DIVIDENDS),
        dividend_total=_money(sum(DIVIDENDS, Decimal(0))),
        months=MONTHS,
        current_month=AS_OF.month - 1,
    )
