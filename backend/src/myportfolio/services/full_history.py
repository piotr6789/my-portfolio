"""Fill in every instrument's price history from the first purchase (to the last sale when it is no
longer held), so charts show real closes instead of lines between the owner's trades.

Only days without a stored price are written. A series that does not agree with the prices the owner
actually traded at is rejected: it belongs to another instrument or another unit."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

from sqlalchemy import Engine, select

from myportfolio.db.market import store_close
from myportfolio.db.models import InstrumentRow, MetaRow, PricePointRow
from myportfolio.db.repository import load_entries
from myportfolio.db.session import session_scope
from myportfolio.demo.fetch import DailyCloseSource
from myportfolio.domain.ledger import AnyEntry, Buy, Sell, positions
from myportfolio.domain.price_units import PriceUnit, to_minor
from myportfolio.providers.base import (
    NotFoundError,
    PriceSeries,
    ProviderError,
    QuotaExceededError,
)
from myportfolio.providers.yahoo import yahoo_symbol
from myportfolio.services.history_backfill import BackfillReport

SOURCE = "yahoo"
DONE_KEY = "yahoo:"  # value: the window fetched
TRIED_KEY = "yahoo_tried:"  # value: the day of a failed attempt
MARGIN_DAYS = 7
AGREEMENT = (Decimal("0.8"), Decimal("1.25"))  # median close / trade price on trade days


@dataclass(frozen=True)
class _Wanted:
    symbol: str
    yahoo: str
    currency: str  # as Yahoo spells it
    start: date
    end: date
    window: str
    trades: tuple[tuple[date, Decimal], ...]


def _wanted(engine: Engine, today: date) -> list[_Wanted]:
    with session_scope(engine) as session:
        entries: Sequence[AnyEntry] = load_entries(session)
        rows = {r.symbol: r for r in session.scalars(select(InstrumentRow))}
        meta = {m.key: m.value for m in session.scalars(select(MetaRow))}
        held = {symbol for (_, symbol) in positions(entries)}
        trades: dict[str, list[Buy | Sell]] = {}
        for entry in entries:
            if isinstance(entry, Buy | Sell):
                trades.setdefault(entry.symbol, []).append(entry)
        wanted = []
        for symbol, mine in sorted(trades.items()):
            row = rows.get(symbol)
            name = yahoo_symbol(row.provider, row.provider_symbol) if row else None
            if row is None or name is None:
                continue
            start = min(t.on for t in mine) - timedelta(days=MARGIN_DAYS)
            end = today if symbol in held else max(t.on for t in mine)
            window = f"{start}|{'held' if symbol in held else end}"
            if meta.get(DONE_KEY + symbol) == window:
                continue
            if meta.get(TRIED_KEY + symbol) == today.isoformat():
                continue
            # compared with the provider's closes, so in the unit it quotes (pence for minor)
            unit = PriceUnit.MINOR if row.price_unit == "minor" else PriceUnit.MAJOR
            wanted.append(
                _Wanted(
                    symbol,
                    name,
                    "GBp" if row.price_unit == "minor" else row.currency,
                    start,
                    end,
                    window,
                    tuple((t.on, to_minor(t.price, unit)) for t in mine if t.price > 0),
                )
            )
    return wanted


def _agrees(series: PriceSeries, item: _Wanted) -> bool:
    if series.currency != item.currency:
        return False
    closes = {c.day: c.close for c in series.closes}
    ratios = [closes[day] / price for day, price in item.trades if day in closes]
    return not ratios or AGREEMENT[0] <= median(ratios) <= AGREEMENT[1]


def _mark(engine: Engine, key: str, value: str) -> None:
    with session_scope(engine) as session:
        session.merge(MetaRow(key=key, value=value))


def fill_history(engine: Engine, source: DailyCloseSource, today: date) -> BackfillReport:
    stored: list[str] = []
    unavailable: list[str] = []
    for item in _wanted(engine, today):
        try:
            series = source.daily_closes(item.yahoo, item.start, item.end)
        except QuotaExceededError:
            break
        except NotFoundError:
            series = None
        except ProviderError:
            _mark(engine, TRIED_KEY + item.symbol, today.isoformat())
            continue
        if series is None or not series.closes or not _agrees(series, item):
            unavailable.append(item.symbol)
        else:
            with session_scope(engine) as session:
                known = set(
                    session.scalars(
                        select(PricePointRow.day).where(PricePointRow.symbol == item.symbol)
                    )
                )
                for close in series.closes:
                    # today's price is the daily refresh's job
                    if close.day not in known and item.start <= close.day < today:
                        store_close(session, item.symbol, SOURCE, close.day, close.close)
            stored.append(item.symbol)
        _mark(engine, DONE_KEY + item.symbol, item.window)
    return BackfillReport(tuple(stored), tuple(unavailable))
