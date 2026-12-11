"""The Portfele (sleeves) screen: tabs and a holdings table with the P/L split."""

from dataclasses import dataclass
from decimal import Decimal

from myportfolio.domain.money import Money
from myportfolio.domain.portfolio import Sleeve
from myportfolio.domain.targets import TargetGap
from myportfolio.services.dashboard import SLEEVE_META
from myportfolio.services.holdings import FutureRow, HoldingRow, SleevePage
from myportfolio.web.charts import DonutGeometry, donut
from myportfolio.web.display import from_pln
from myportfolio.web.formatting import format_percent

HUNDRED = Decimal(100)
DONUT_TONES = 12


def _pln(amount: Decimal) -> Money:
    return from_pln(amount)


@dataclass(frozen=True)
class SleeveTab:
    key: str
    name: str
    tone: int


@dataclass(frozen=True)
class SleeveScreen:
    tabs: tuple[SleeveTab, ...]
    selected: str
    page: SleevePage
    donut: DonutGeometry
    donut_labels: tuple[str, ...]
    donut_aria: str
    value: Money
    cost: Money
    unrealized: Money
    instrument: Money
    fx: Money
    fees: Money
    weight: Decimal  # percent of the portfolio
    exposure: Money
    margin: Money
    gap: TargetGap | None = None


def sleeve_tabs() -> tuple[SleeveTab, ...]:
    return tuple(SleeveTab(s.value, meta[0], meta[2]) for s, meta in SLEEVE_META.items())


def parse_sleeve(key: str) -> Sleeve:
    try:
        return Sleeve(key)
    except ValueError:
        raise KeyError(key) from None


def build_sleeve_screen(page: SleevePage) -> SleeveScreen:
    rows: dict[str, Decimal] = {}  # an instrument held in two accounts is one slice
    for h in page.holdings:
        rows[h.symbol] = rows.get(h.symbol, Decimal(0)) + h.value_pln
    for f in page.futures:
        rows[f.symbol] = rows.get(f.symbol, Decimal(0)) + abs(f.notional_pln)
    ordered = sorted(rows.items(), key=lambda row: (-row[1], row[0]))
    labels = tuple(label for label, _ in ordered)
    ring = donut(
        [value for _, value in ordered],
        tones=[i % DONUT_TONES + 1 for i in range(len(ordered))],
    )
    aria = f"Skład portfela {page.name}: " + ", ".join(
        f"{labels[s.index]} {format_percent(s.share, 0)}" for s in ring.segments
    )
    return SleeveScreen(
        tabs=sleeve_tabs(),
        selected=page.sleeve.value,
        page=page,
        donut=ring,
        donut_labels=labels,
        donut_aria=aria,
        value=_pln(page.value_pln),
        cost=_pln(page.cost_pln),
        unrealized=_pln(page.unrealized_pl_pln),
        instrument=_pln(page.instrument_pl_pln),
        fx=_pln(page.fx_pl_pln),
        fees=_pln(-page.fees_pln),
        weight=page.weight * HUNDRED,
        exposure=_pln(page.exposure_pln),
        margin=_pln(page.margin_pln),
        gap=page.gap,
    )


__all__ = ["FutureRow", "HoldingRow", "SleeveScreen", "build_sleeve_screen", "parse_sleeve"]
