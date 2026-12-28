"""Fetch the market data real holdings need: end-of-day closes of what is held today, and NBP rates.

Only public lookups leave the machine: tickers and dates, never amounts or account data. Responses
are cached on disk by the same machinery the demo snapshot uses, so a re-run does not repeat calls
that already answered (the free plans are small)."""

from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import Engine, select

from myportfolio.db.market import (
    set_market_meta,
    store_close,
    store_closes,
    store_fx,
    store_live_fx,
)
from myportfolio.db.models import InstrumentRow
from myportfolio.db.repository import load_accounts, load_entries
from myportfolio.db.session import session_scope
from myportfolio.demo.fetch import DailyCloseSource, FxSource, collect_series
from myportfolio.demo.universe import InstrumentSpec
from myportfolio.domain.ledger import Account, AnyEntry, Buy, positions
from myportfolio.providers.base import (
    DailyClose,
    PriceSeries,
    ProviderError,
    QuotaExceededError,
)
from myportfolio.providers.symbols import PROVIDER_MANUAL, PROVIDER_TWELVE_DATA
from myportfolio.services.freshness import ErrorKind

NOTE = "Real data: end-of-day prices (Twelve Data, EODHD) and NBP table A rates."
FX_WINDOW_DAYS = 90
HISTORY_MARGIN_DAYS = 7


@dataclass(frozen=True)
class MarketReport:
    priced: tuple[str, ...]
    failed: dict[str, str]
    as_of: date | None
    currencies: tuple[str, ...]
    fx_error: str | None = None
    live: tuple[str, ...] = ()  # instruments priced with a latest quote rather than a close

    @property
    def error_kind(self) -> ErrorKind | None:
        """Why nothing could be priced, or ``None`` when something was (or nothing was needed)."""
        if self.priced or (not self.failed and not self.fx_error):
            return None
        reasons = " ".join([*self.failed.values(), self.fx_error or ""]).lower()
        if "budget" in reasons or "quota" in reasons or "limit" in reasons:
            return ErrorKind.QUOTA
        if "no api key" in reasons or "no automatic" in reasons:
            return None  # configuration, not an outage
        if "request failed" in reasons:
            return ErrorKind.NETWORK
        return ErrorKind.PROVIDER


def fetch_fx_rates(source: FxSource, currency: str, start: date, end: date) -> dict[date, Decimal]:
    rates: dict[date, Decimal] = {}
    cursor = start
    while cursor <= end:
        stop = min(cursor + timedelta(days=FX_WINDOW_DAYS), end)
        rates.update(source.rates(currency, cursor, stop))
        cursor = stop + timedelta(days=1)
    return rates


def refresh_market(
    engine: Engine,
    sources: dict[str, DailyCloseSource],
    fx_source: FxSource,
    today: date,
    cache_dir: Path,
    log: Callable[[str], None] = lambda _: None,
) -> MarketReport:
    with session_scope(engine) as session:
        entries = load_entries(session)
        accounts = load_accounts(session)
        rows = {r.symbol: r for r in session.scalars(select(InstrumentRow))}
    held = {symbol for (_, symbol) in positions(entries)}
    first_buy: dict[str, date] = {}
    for entry in entries:
        if isinstance(entry, Buy) and entry.symbol in held:
            first_buy[entry.symbol] = min(first_buy.get(entry.symbol, entry.on), entry.on)

    specs = [
        InstrumentSpec(
            symbol=row.symbol,
            name=row.name,
            kind=row.kind,
            country=row.country,
            currency=row.currency,
            price_unit=row.price_unit,
            provider=row.provider,
            provider_symbol=row.provider_symbol,
            exchange=row.exchange,
        )
        for symbol in sorted(held)
        if (row := rows.get(symbol)) is not None and row.provider != PROVIDER_MANUAL
    ]
    failed = {
        symbol: "no automatic price source"
        for symbol in sorted(held)
        if symbol not in {s.symbol for s in specs}
    }
    for spec in [s for s in specs if s.provider not in sources]:
        failed[spec.symbol] = f"no API key for {spec.provider}"
    specs = [s for s in specs if s.provider in sources]
    start = min(first_buy.values(), default=today) - timedelta(days=HISTORY_MARGIN_DAYS)
    collected = collect_series(specs, sources, start, today, cache_dir, log)
    failed.update(collected.failures)
    live = _apply_latest(specs, sources, collected.series, today)

    currencies = sorted(_currencies(entries, rows, accounts) - {"PLN"})
    fx_error = None
    fx: dict[str, dict[date, Decimal]] = {}
    if entries:
        fx_start = min(e.on for e in entries) - timedelta(days=10)
        try:
            for currency in currencies:
                fx[currency] = fetch_fx_rates(fx_source, currency, fx_start, today)
        except ProviderError as error:
            fx_error = str(error)
    refresh_live_fx(engine, sources, today)

    last_days = [last.day for s in collected.series.values() if (last := s.last()) is not None]
    as_of = max(last_days) if last_days else None
    with session_scope(engine) as session:
        for symbol, series in collected.series.items():
            row = rows[symbol]
            store_closes(session, symbol, row.provider, {c.day: c.close for c in series.closes})
        for currency, rates in fx.items():
            store_fx(session, currency, rates)
        set_market_meta(
            session,
            as_of or today,
            NOTE,
            datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
    return MarketReport(
        priced=tuple(sorted(collected.series)),
        failed=failed,
        as_of=as_of,
        currencies=tuple(currencies),
        fx_error=fx_error,
        live=live,
    )


def refresh_quotes(
    engine: Engine,
    sources: dict[str, DailyCloseSource],
    providers: Collection[str],
    today: date,
    errors: list[ErrorKind] | None = None,
) -> tuple[str, ...]:
    """Only the latest quotes of held instruments from the given providers, stored as today's
    price (history and NBP rates stay as they are). A failed quote keeps the previous price.
    Current exchange rates are refreshed along with them, whichever providers are due."""
    refresh_live_fx(engine, sources, today)
    with session_scope(engine) as session:
        held = {symbol for (_, symbol) in positions(load_entries(session))}
        rows = [
            r
            for r in session.scalars(select(InstrumentRow))
            if r.symbol in held and r.provider in providers and r.provider in sources
        ]
        targets = [(r.symbol, r.provider, r.provider_symbol) for r in rows]
    stored: dict[str, Decimal] = {}
    exhausted: set[str] = set()
    for symbol, provider, provider_symbol in targets:
        fetch = getattr(sources[provider], "latest_price", None)
        if fetch is None or provider in exhausted:
            continue
        try:
            stored[symbol] = fetch(provider_symbol)
        except QuotaExceededError:
            exhausted.add(provider)
            if errors is not None:
                errors.append(ErrorKind.QUOTA)
        except ProviderError:
            if errors is not None:
                errors.append(ErrorKind.PROVIDER)
            continue
    if stored:
        with session_scope(engine) as session:
            for row in rows:
                if row.symbol in stored:
                    store_close(session, row.symbol, row.provider, today, stored[row.symbol])
            set_market_meta(session, today, NOTE, datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return tuple(sorted(stored))


def refresh_live_fx(
    engine: Engine, sources: dict[str, DailyCloseSource], today: date
) -> tuple[str, ...]:
    """Current rates to PLN (Twelve Data) for valuing today's holdings. Cost basis, history and
    tax keep using NBP. A failed lookup keeps the previous rate."""
    fetch = getattr(sources.get(PROVIDER_TWELVE_DATA), "latest_price", None)
    if fetch is None:
        return ()
    with session_scope(engine) as session:
        rows = {r.symbol: r for r in session.scalars(select(InstrumentRow))}
        currencies = _currencies(load_entries(session), rows, load_accounts(session)) - {"PLN"}
    rates: dict[str, Decimal] = {}
    for currency in sorted(currencies):
        try:
            rates[currency] = fetch(f"{currency}/PLN")
        except QuotaExceededError:
            break
        except ProviderError:
            continue
    with session_scope(engine) as session:
        for currency, rate in rates.items():
            store_live_fx(session, currency, today, rate)
    return tuple(rates)


def _apply_latest(
    specs: list[InstrumentSpec],
    sources: dict[str, DailyCloseSource],
    series: dict[str, PriceSeries],
    today: date,
) -> tuple[str, ...]:
    """Replace today's close with the latest quote where the provider offers one. A failed quote
    is not an error: the last close stays."""
    live: list[str] = []
    exhausted: set[str] = set()
    for spec in specs:
        current = series.get(spec.symbol)
        fetch = getattr(sources[spec.provider], "latest_price", None)
        if current is None or fetch is None or spec.provider in exhausted:
            continue
        try:
            price = fetch(spec.provider_symbol)
        except QuotaExceededError:
            exhausted.add(spec.provider)
            continue
        except ProviderError:
            continue
        closes = {c.day: c.close for c in current.closes}
        closes[today] = price
        series[spec.symbol] = PriceSeries(
            current.symbol,
            tuple(DailyClose(d, c) for d, c in sorted(closes.items())),
            current.currency,
            current.exchange,
        )
        live.append(spec.symbol)
    return tuple(live)


def _currencies(
    entries: list[AnyEntry], rows: dict[str, InstrumentRow], accounts: list[Account]
) -> set[str]:
    """Every currency money can be in: account currencies and the quotation currency of traded
    instruments."""
    found = {account.currency.value for account in accounts}
    for entry in entries:
        symbol = getattr(entry, "symbol", None)
        if symbol in rows:
            found.add(rows[symbol].currency)
    return found
