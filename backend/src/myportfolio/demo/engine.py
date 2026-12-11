"""Adapters that let the calculation engine run on the demo snapshot and ledger."""

import itertools
import math
import zlib
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date, timedelta
from decimal import Decimal

from myportfolio.demo.ledger import DemoLedger, demo_fx_rate
from myportfolio.demo.snapshot import Snapshot
from myportfolio.domain.ledger import AnyEntry, Buy, FutureTrade, Sell
from myportfolio.domain.money import Currency
from myportfolio.domain.performance import Benchmark
from myportfolio.domain.portfolio import (
    InstrumentInfo,
    PortfolioValuation,
    Sleeve,
    default_sleeve,
    value_portfolio,
)
from myportfolio.domain.price_units import PriceUnit, to_major
from myportfolio.services.dashboard import PortfolioContext


def instruments_from_snapshot(
    snapshot: Snapshot, sleeves: Mapping[str, Sleeve] | None = None
) -> dict[str, InstrumentInfo]:
    """Engine instruments; ``sleeves`` are the owner's assignments (default: by kind)."""
    sleeves = sleeves or {}
    return {
        i.symbol: InstrumentInfo(
            symbol=i.symbol,
            name=i.name,
            kind=i.kind,
            currency=Currency(i.currency),
            sleeve=sleeves.get(i.symbol) or Sleeve(i.sleeve or default_sleeve(i.kind).value),
            multiplier=i.multiplier or Decimal(1),
        )
        for i in snapshot.instruments
    }


class SnapshotPrices:
    """Last close on or before a day, in the major currency unit (pence become pounds)."""

    def __init__(self, snapshot: Snapshot) -> None:
        self._snapshot = snapshot

    def price(self, symbol: str, day: date) -> Decimal:
        instrument = self._snapshot.instrument(symbol)
        eligible = [d for d in instrument.closes if d <= day]
        if not eligible:
            raise KeyError(f"{symbol} has no close on or before {day}")
        unit = PriceUnit.MINOR if instrument.price_unit == "minor" else PriceUnit.MAJOR
        return to_major(instrument.closes[max(eligible)], unit)


def _wiggle(symbol: str, fraction: float) -> Decimal:
    """A deterministic, natural-looking wobble (up to 3%) that is exactly zero at both ends of a
    segment, so the path still passes through every anchor price."""
    seed = zlib.crc32(symbol.encode())
    frequency = 3 + seed % 4
    phase = (seed >> 3) % 628 / 100
    value = (
        0.03 * math.sin(math.pi * fraction) * math.sin(2 * math.pi * frequency * fraction + phase)
    )
    return Decimal(str(round(value, 8)))


class LedgerAnchoredPrices:
    """Prices for any day: the real snapshot closes inside the snapshot window, and before it a
    synthetic path that passes exactly through every trade price in the ledger (linear in time with
    a small deterministic wobble in between, so charts do not look like straight lines).

    The snapshot only holds about a week of closes, but the engine must value the portfolio on
    earlier days too. Anchoring on the ledger's own trade prices keeps cost basis and the value
    history consistent. Demo only: real data brings real price history."""

    def __init__(self, snapshot: Snapshot, entries: Iterable[AnyEntry]) -> None:
        self._real = SnapshotPrices(snapshot)
        self._window_start = min(min(i.closes) for i in snapshot.instruments)
        anchors: dict[str, dict[date, Decimal]] = defaultdict(dict)
        for instrument in snapshot.instruments:
            first_day = min(instrument.closes)
            anchors[instrument.symbol][first_day] = self._real.price(instrument.symbol, first_day)
        for entry in entries:
            if isinstance(entry, Buy | Sell | FutureTrade):
                anchors[entry.symbol][entry.on] = entry.price
        self._anchors = {symbol: sorted(points.items()) for symbol, points in anchors.items()}

    def price(self, symbol: str, day: date) -> Decimal:
        if day >= self._window_start:
            return self._real.price(symbol, day)
        points = self._anchors[symbol]
        if day <= points[0][0]:
            return points[0][1]
        for (d0, p0), (d1, p1) in itertools.pairwise(points):
            if d0 <= day <= d1:
                span = Decimal((d1 - d0).days) or Decimal(1)
                fraction = Decimal((day - d0).days) / span
                linear = p0 + (p1 - p0) * fraction
                return (linear * (1 + _wiggle(symbol, float(fraction)))).quantize(
                    Decimal("0.000001")
                )
        return points[-1][1]  # pragma: no cover - the window start is always the last anchor


class DemoFx:
    """NBP rates inside the snapshot window, a synthetic wave before it (see ``demo_fx_rate``)."""

    def __init__(self, snapshot: Snapshot) -> None:
        self._snapshot = snapshot

    def rate_on_or_before(self, currency: Currency, day: date) -> Decimal:
        return demo_fx_rate(self._snapshot, currency.value, day)


def demo_benchmarks(start: date, end: date) -> dict[str, Benchmark]:
    """Made-up index paths (a steady climb with a wobble), so the comparison chart has something
    to show without any request leaving the machine."""

    def path(key: str, level: int, yearly: str) -> dict[date, Decimal]:
        closes = {}
        for offset in range((end - start).days + 1):
            drift = 1 + Decimal(yearly) * offset / 365
            wave = 1 + _wiggle(key, offset / max((end - start).days, 1)) * 2
            closes[start + timedelta(days=offset)] = (level * drift * wave).quantize(
                Decimal("0.01")
            )
        return closes

    return {
        "sp500": Benchmark("sp500", "S&P 500", Currency.USD, path("sp500", 5000, "0.10")),
        "wig": Benchmark("wig", "WIG", Currency.PLN, path("wig", 80000, "0.08")),
    }


def value_demo_portfolio(ledger: DemoLedger, as_of: date | None = None) -> PortfolioValuation:
    snapshot = ledger.snapshot
    return value_portfolio(
        ledger.entries,
        ledger.accounts,
        instruments_from_snapshot(snapshot),
        LedgerAnchoredPrices(snapshot, ledger.entries),
        DemoFx(snapshot),
        as_of or snapshot.as_of,
    )


def demo_context(
    ledger: DemoLedger,
    as_of: date | None = None,
    sleeves: Mapping[str, Sleeve] | None = None,
    targets: Mapping[Sleeve, Decimal] | None = None,
) -> PortfolioContext:
    """Everything the services need to compute on the demo ledger."""
    snapshot = ledger.snapshot
    return PortfolioContext(
        entries=ledger.entries,
        accounts=ledger.accounts,
        instruments=instruments_from_snapshot(snapshot, sleeves),
        prices=LedgerAnchoredPrices(snapshot, ledger.entries),
        fx=DemoFx(snapshot),
        as_of=as_of or snapshot.as_of,
        targets=dict(targets or {}),
        benchmarks=demo_benchmarks(
            min(e.on for e in ledger.entries) - timedelta(days=14), as_of or snapshot.as_of
        ),
    )
