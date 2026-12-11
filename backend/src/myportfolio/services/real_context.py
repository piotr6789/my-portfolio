"""Prices, FX and the portfolio context for real (imported) data.

Unlike the demo, closes are real and cover only what is held today. For earlier days and for
instruments that are no longer held, the price path is anchored on the owner's own trade prices
(linear between trades, flat outside): good enough for the value history and always consistent with
cost basis, and clearly weaker than a real close (documented, unverified for charts)."""

from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

from myportfolio.demo.engine import instruments_from_snapshot
from myportfolio.demo.ledger import DemoLedger
from myportfolio.demo.snapshot import Snapshot
from myportfolio.domain.ledger import AnyEntry, Buy, FutureTrade, Sell, positions
from myportfolio.domain.money import Currency
from myportfolio.domain.portfolio import Sleeve
from myportfolio.services.dashboard import PortfolioContext

CHART_DAYS = 365
COVERAGE_SLACK_DAYS = 7  # weekends and holidays at the start of a holding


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
    """NBP table A: the last rate on or before the day; before the first stored rate, the first.

    From the valuation day on, the current rate is used instead when there is one that is not older
    than the last NBP table. Costs are never affected: they ask for the day *before* a trade, and no
    trade is later than the valuation day."""

    def __init__(self, snapshot: Snapshot, valuation_day: date | None = None) -> None:
        self._snapshot = snapshot
        self._valuation_day = valuation_day

    def rate_on_or_before(self, currency: Currency, day: date) -> Decimal:
        if currency is Currency.PLN:
            return Decimal(1)
        rates = self._snapshot.fx.get(currency.value)
        if not rates:
            raise KeyError(f"no {currency.value} rates stored; refresh the market data")
        live = self._snapshot.live_fx.get(currency.value)
        if live and self._valuation_day and day >= self._valuation_day and live[0] >= max(rates):
            return live[1]
        earliest = min(rates)
        return self._snapshot.fx_rate(currency.value, max(day, earliest))


def _approximate_history(
    snapshot: Snapshot, entries: Sequence[AnyEntry], as_of: date
) -> tuple[str, ...]:
    """Instruments held during the last year (the longest chart) whose closes do not reach back to
    when that holding began, so part of their path is estimated from the trade prices."""
    since = as_of - timedelta(days=CHART_DAYS)
    held = {symbol for (_, symbol) in positions(entries)}
    bought: dict[str, date] = {}
    sold: dict[str, date] = {}
    for entry in entries:
        if isinstance(entry, Buy):
            bought[entry.symbol] = min(bought.get(entry.symbol, entry.on), entry.on)
        elif isinstance(entry, Sell):
            sold[entry.symbol] = max(sold.get(entry.symbol, entry.on), entry.on)
    first_close = {i.symbol: min(i.closes) for i in snapshot.instruments if i.closes}
    missing = []
    for symbol, first in bought.items():
        if symbol not in held and sold.get(symbol, since) <= since:
            continue
        needed = max(first, since) + timedelta(days=COVERAGE_SLACK_DAYS)
        if symbol not in first_close or first_close[symbol] > needed:
            missing.append(symbol)
    return tuple(sorted(missing))


def real_context(
    ledger: DemoLedger,
    sleeves: Mapping[str, Sleeve] | None = None,
    targets: Mapping[Sleeve, Decimal] | None = None,
) -> PortfolioContext:
    snapshot = ledger.snapshot
    last_entry = max((e.on for e in ledger.entries), default=snapshot.as_of)
    as_of = max(snapshot.as_of, last_entry)
    return PortfolioContext(
        entries=ledger.entries,
        accounts=ledger.accounts,
        instruments=instruments_from_snapshot(snapshot, sleeves),
        prices=RealPrices(snapshot, ledger.entries),
        fx=RealFx(snapshot, as_of),
        as_of=as_of,
        targets=dict(targets or {}),
        approximate_history=_approximate_history(snapshot, ledger.entries, as_of),
    )
