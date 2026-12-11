"""Real closes for instruments that are no longer held, so the value history shows what they were
worth rather than a line between the owner's trades.

A sold instrument's past does not change, so each is fetched once: one call covers the whole time it
was held. The daily refresh comes first: with a daily call budget, ``reserve`` calls are left
untouched, and what does not fit waits for another run."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import Engine, select

from myportfolio.db.market import store_close
from myportfolio.db.models import InstrumentRow, MetaRow
from myportfolio.db.repository import load_entries
from myportfolio.db.session import session_scope
from myportfolio.demo.fetch import DailyCloseSource
from myportfolio.domain.ledger import AnyEntry, Buy, Sell, positions
from myportfolio.providers.base import NotFoundError, ProviderError, QuotaExceededError

DONE_KEY = "history:"  # value: the last day covered
TRIED_KEY = "history_tried:"  # value: the day of a failed attempt
MARGIN_DAYS = 7
CHART_DAYS = 365 + MARGIN_DAYS  # the longest chart: older sales would cost calls and show nowhere


@dataclass(frozen=True)
class BackfillReport:
    stored: tuple[str, ...] = ()
    unavailable: tuple[str, ...] = ()  # the provider has no data: the estimate stays


@dataclass(frozen=True)
class _Wanted:
    symbol: str
    provider: str
    provider_symbol: str
    start: date
    end: date


def _sold(entries: Sequence[AnyEntry]) -> dict[str, tuple[date, date]]:
    """Instruments no account holds any more: first purchase and last sale."""
    held = {symbol for (_, symbol) in positions(entries)}
    bought: dict[str, date] = {}
    sold: dict[str, date] = {}
    for entry in entries:
        if isinstance(entry, Buy):
            bought[entry.symbol] = min(bought.get(entry.symbol, entry.on), entry.on)
        elif isinstance(entry, Sell):
            sold[entry.symbol] = max(sold.get(entry.symbol, entry.on), entry.on)
    return {s: (bought[s], sold[s]) for s in bought.keys() & sold.keys() if s not in held}


def _wanted(engine: Engine, today: date) -> list[_Wanted]:
    with session_scope(engine) as session:
        windows = _sold(load_entries(session))
        rows = {r.symbol: r for r in session.scalars(select(InstrumentRow))}
        meta = {m.key: m.value for m in session.scalars(select(MetaRow))}
        return [
            _Wanted(
                symbol,
                row.provider,
                row.provider_symbol,
                first - timedelta(days=MARGIN_DAYS),
                last,
            )
            # the most recently sold matter most: the charts look back at most a year
            for symbol, (first, last) in sorted(
                windows.items(), key=lambda item: (item[1][1], item[0]), reverse=True
            )
            if (row := rows.get(symbol)) is not None
            and last >= today - timedelta(days=CHART_DAYS)
            and meta.get(DONE_KEY + symbol) != last.isoformat()
            and meta.get(TRIED_KEY + symbol) != today.isoformat()
        ]


def _mark(engine: Engine, key: str, value: date) -> None:
    with session_scope(engine) as session:
        session.merge(MetaRow(key=key, value=value.isoformat()))


def backfill_history(
    engine: Engine, sources: dict[str, DailyCloseSource], today: date, reserve: int = 0
) -> BackfillReport:
    stored: list[str] = []
    unavailable: list[str] = []
    exhausted: set[str] = set()
    for item in _wanted(engine, today):
        source = sources.get(item.provider)
        if source is None or item.provider in exhausted:
            continue
        calls_left = getattr(source, "calls_left", None)
        if calls_left is not None and calls_left <= reserve:
            continue
        try:
            series = source.daily_closes(item.provider_symbol, item.start, item.end)
        except QuotaExceededError:
            exhausted.add(item.provider)
            continue
        except NotFoundError:
            series = None
        except ProviderError:
            _mark(engine, TRIED_KEY + item.symbol, today)
            continue
        if series is None or not series.closes:
            unavailable.append(item.symbol)
        else:
            with session_scope(engine) as session:
                for close in series.closes:
                    store_close(session, item.symbol, item.provider, close.day, close.close)
            stored.append(item.symbol)
        _mark(engine, DONE_KEY + item.symbol, item.end)
    return BackfillReport(tuple(stored), tuple(unavailable))
