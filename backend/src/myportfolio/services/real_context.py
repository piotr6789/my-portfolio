"""Prices, FX and the portfolio context for real (imported) data.

Unlike the demo, closes are real and cover only what is held today. For earlier days and for
instruments that are no longer held, the price path is anchored on the owner's own trade prices
(linear between trades, flat outside): good enough for the value history and always consistent with
cost basis, and clearly weaker than a real close (documented, unverified for charts)."""

from bisect import bisect_right
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from itertools import pairwise

from myportfolio.demo.engine import instruments_from_snapshot
from myportfolio.demo.ledger import DemoLedger
from myportfolio.demo.snapshot import Snapshot
from myportfolio.domain.ledger import AnyEntry, Buy, FutureTrade, Sell
from myportfolio.domain.money import Currency
from myportfolio.domain.portfolio import Sleeve
from myportfolio.services.dashboard import PortfolioContext


class RealPrices:
    """Real closes (last on or before the day, also after the last close) where an instrument has
    them; otherwise a path through its trade prices."""

    def __init__(self, snapshot: Snapshot, entries: Iterable[AnyEntry]) -> None:
        self._closes: dict[str, tuple[list[date], list[Decimal]]] = {}
        anchors: dict[str, dict[date, Decimal]] = {}
        for instrument in snapshot.instruments:
            days = sorted(instrument.closes)
            if days:
                self._closes[instrument.symbol] = (days, [instrument.closes[d] for d in days])
                anchors.setdefault(instrument.symbol, {})[days[0]] = instrument.closes[days[0]]
        for entry in entries:
            if isinstance(entry, Buy | Sell | FutureTrade):
                anchors.setdefault(entry.symbol, {}).setdefault(entry.on, entry.price)
        self._anchors = {s: sorted(points.items()) for s, points in anchors.items()}

    def price(self, symbol: str, day: date) -> Decimal:
        closes = self._closes.get(symbol)
        if closes is not None and day >= closes[0][0]:
            return closes[1][bisect_right(closes[0], day) - 1]
        points = self._anchors.get(symbol)
        if not points:
            raise KeyError(f"no price for {symbol}")
        if day <= points[0][0]:
            return points[0][1]
        for (d0, p0), (d1, p1) in pairwise(points):
            if d0 <= day <= d1:
                span = Decimal((d1 - d0).days) or Decimal(1)
                return p0 + (p1 - p0) * Decimal((day - d0).days) / span
        return points[-1][1]


class RealFx:
    """NBP table A: the last rate on or before the day; before the first stored rate, the first."""

    def __init__(self, snapshot: Snapshot) -> None:
        self._snapshot = snapshot

    def rate_on_or_before(self, currency: Currency, day: date) -> Decimal:
        if currency is Currency.PLN:
            return Decimal(1)
        rates = self._snapshot.fx.get(currency.value)
        if not rates:
            raise KeyError(f"no {currency.value} rates stored; refresh the market data")
        earliest = min(rates)
        return self._snapshot.fx_rate(currency.value, max(day, earliest))


def real_context(
    ledger: DemoLedger,
    sleeves: Mapping[str, Sleeve] | None = None,
    targets: Mapping[Sleeve, Decimal] | None = None,
) -> PortfolioContext:
    snapshot = ledger.snapshot
    last_entry = max((e.on for e in ledger.entries), default=snapshot.as_of)
    return PortfolioContext(
        entries=ledger.entries,
        accounts=ledger.accounts,
        instruments=instruments_from_snapshot(snapshot, sleeves),
        prices=RealPrices(snapshot, ledger.entries),
        fx=RealFx(snapshot),
        as_of=max(snapshot.as_of, last_entry),
        targets=dict(targets or {}),
    )
