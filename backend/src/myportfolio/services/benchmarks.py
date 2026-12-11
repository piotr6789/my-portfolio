"""Fetch the index levels the dashboard compares the portfolio with.

* S&P 500: Yahoo Finance, only when the owner switched it on (ADR-0010); checked about hourly.
* WIG: EODHD (``WIG.INDX``, about a year of history), after every GPW session: one call, and one
  more three hours later if that day's level was not published yet. The free plan has 20 calls a
  day, shared with the owner's own prices. A session missed while the computer was off is fetched
  the next time the app is up.
* WIG before that year: Bankier.pl, once, under the same switch as Yahoo. It is accepted only if it
  agrees with the levels already stored on the days both have.

Only the index symbol and a date range leave the machine."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from statistics import median

from sqlalchemy import Engine, func, select

from myportfolio.db.benchmarks import store_benchmark
from myportfolio.db.models import BenchmarkPointRow, LedgerEntryRow, MetaRow
from myportfolio.db.session import session_scope
from myportfolio.demo.fetch import DailyCloseSource
from myportfolio.providers.base import ProviderError
from myportfolio.providers.symbols import PROVIDER_EODHD
from myportfolio.services.auto_refresh import WARSAW

PROVIDER_YAHOO = "yahoo"
PROVIDER_BANKIER = "bankier"
HISTORY_KEY = "benchmark_history:wig"  # value: the day it was last asked for
AGREEMENT = Decimal("0.01")
TRIED_KEY = "benchmark_at:"  # value: when it was last asked for
OVERLAP = timedelta(days=7)
MARGIN = timedelta(days=14)
AFTER_GPW_CLOSE = time(17, 45)  # Warsaw time; the session ends at 17:05
PUBLICATION_RETRY = timedelta(hours=3)


@dataclass(frozen=True)
class _Index:
    key: str
    provider: str
    symbol: str
    every: timedelta | None  # None: after each GPW session


INDICES = (
    _Index("sp500", PROVIDER_YAHOO, "^GSPC", timedelta(hours=1)),
    _Index("wig", PROVIDER_EODHD, "WIG.INDX", None),
)


def _last_gpw_close(now: datetime) -> datetime:
    """The latest weekday moment, not after ``now``, when a session's level can be asked for.
    Holidays are not known here: they cost one or two calls that bring nothing new."""
    local = now.astimezone(WARSAW)
    day = local.date()
    if local.time() < AFTER_GPW_CLOSE:
        day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return datetime.combine(day, AFTER_GPW_CLOSE, WARSAW)


def _due(index: _Index, asked_at: datetime, last: date | None, now: datetime) -> bool:
    if index.every is not None:
        return now - asked_at >= index.every
    close = _last_gpw_close(now)
    if asked_at < close:
        return True
    unpublished = last is None or last < close.date()
    return unpublished and asked_at < close + PUBLICATION_RETRY <= now


def refresh_benchmarks(
    engine: Engine, sources: Mapping[str, DailyCloseSource], now: datetime
) -> tuple[str, ...]:
    """Fetch every index that is due and has a source. Returns the keys that got new levels.
    A failure keeps what is stored and is not retried before the index is due again."""
    today: date = now.date()
    stored: list[str] = []
    for index in INDICES:
        source = sources.get(index.provider)
        if source is None:
            continue
        with session_scope(engine) as session:
            first_entry = session.scalar(select(func.min(LedgerEntryRow.occurred_on)))
            tried = session.get(MetaRow, TRIED_KEY + index.key)
            known = BenchmarkPointRow.key == index.key
            last = session.scalar(select(func.max(BenchmarkPointRow.day)).where(known))
            asked_at = datetime.fromisoformat(tried.value) if tried else None
        if first_entry is None or (asked_at and not _due(index, asked_at, last, now)):
            continue
        start = last - OVERLAP if last else first_entry - MARGIN
        try:
            series = source.daily_closes(index.symbol, start, today)
        except ProviderError:
            series = None
        with session_scope(engine) as session:
            session.merge(MetaRow(key=TRIED_KEY + index.key, value=now.isoformat()))
            if series is not None and series.closes:
                store_benchmark(session, index.key, {c.day: c.close for c in series.closes})
                stored.append(index.key)
    older = sources.get(PROVIDER_BANKIER)
    if older is not None and _fill_wig_history(engine, older, today) and "wig" not in stored:
        stored.append("wig")
    return tuple(stored)


def _fill_wig_history(engine: Engine, source: DailyCloseSource, today: date) -> bool:
    """Add the WIG levels from before the stored ones, back to the first entry. Tried at most once
    a day, and never again once the history reaches far enough."""
    with session_scope(engine) as session:
        first_entry = session.scalar(select(func.min(LedgerEntryRow.occurred_on)))
        known = {
            row.day: row.close
            for row in session.scalars(
                select(BenchmarkPointRow).where(BenchmarkPointRow.key == "wig")
            )
        }
        tried = session.get(MetaRow, HISTORY_KEY)
        asked_today = tried is not None and tried.value == today.isoformat()
    if first_entry is None or not known or min(known) <= first_entry or asked_today:
        return False
    earliest = min(known)
    try:
        series = source.daily_closes("WIG", first_entry - MARGIN, earliest + OVERLAP * 4)
    except ProviderError:
        series = None
    closes = {c.day: c.close for c in series.closes} if series else {}
    differences = [abs(closes[d] / known[d] - 1) for d in closes.keys() & known.keys()]
    older = {d: c for d, c in closes.items() if d < earliest}
    agrees = bool(differences) and median(differences) <= AGREEMENT
    with session_scope(engine) as session:
        session.merge(MetaRow(key=HISTORY_KEY, value=today.isoformat()))
        if agrees and older:
            store_benchmark(session, "wig", older)
    return agrees and bool(older)
