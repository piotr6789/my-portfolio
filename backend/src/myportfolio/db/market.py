"""Instruments, price history and FX rates in the database.

Closes are stored exactly as the provider quoted them (``price_unit`` says whether that is the
major unit or pence), so a round trip through the database reproduces the snapshot bit for bit.
The sleeve of an instrument is owner data: refreshing the market data never overwrites it."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from myportfolio.db.models import FxRateRow, InstrumentRow, MetaRow, PricePointRow
from myportfolio.demo.snapshot import DemoInstrument, Snapshot
from myportfolio.domain.portfolio import Sleeve, default_sleeve

NOTE_KEY, AS_OF_KEY, GENERATED_KEY = "market_note", "market_as_of", "market_generated_at"
FX_SOURCE = "nbp"
LISTING_KEY = "listing:"  # confirmed quotation of a listing: value "currency|price_unit"
LIVE_FX_KEY = "fx_live:"  # current rates, kept apart from the NBP table: value "day|rate"


def save_market(session: Session, snapshot: Snapshot) -> None:
    """Replace prices and FX with the snapshot's; refresh instruments but keep their sleeve."""
    session.execute(delete(PricePointRow))
    session.execute(delete(FxRateRow))
    keep = {i.symbol for i in snapshot.instruments}
    for stale in session.scalars(select(InstrumentRow)):
        if stale.symbol not in keep:
            session.delete(stale)
    session.flush()

    for item in snapshot.instruments:
        row = session.get(InstrumentRow, item.symbol)
        sleeve = row.sleeve if row is not None else item.sleeve or default_sleeve(item.kind).value
        session.merge(
            InstrumentRow(
                symbol=item.symbol,
                name=item.name,
                kind=item.kind,
                currency=item.currency,
                country=item.country,
                exchange=item.exchange,
                price_unit=item.price_unit,
                sleeve=sleeve,
                multiplier=item.multiplier,
                tick_size=item.tick_size,
                expiry=item.expiry,
                underlying=item.underlying,
                provider=item.provider,
                provider_symbol=item.provider_symbol,
                synthetic=item.synthetic,
            )
        )
        session.add_all(
            PricePointRow(symbol=item.symbol, day=day, close=close, source=item.provider)
            for day, close in item.closes.items()
        )
    for currency, rates in snapshot.fx.items():
        session.add_all(
            FxRateRow(currency=currency, day=day, rate=rate, source=FX_SOURCE)
            for day, rate in rates.items()
        )
    for key, value in (
        (NOTE_KEY, snapshot.note),
        (AS_OF_KEY, snapshot.as_of.isoformat()),
        (GENERATED_KEY, snapshot.generated_at),
    ):
        session.merge(MetaRow(key=key, value=value))


def load_snapshot(session: Session, complete: bool = True) -> Snapshot:
    """The market data as a ``Snapshot`` (the shape the engine adapters already consume).
    ``complete=False`` for real data, where not every instrument has a close on the as-of date."""
    closes: dict[str, dict[date, Decimal]] = {}
    for point in session.scalars(select(PricePointRow)):
        closes.setdefault(point.symbol, {})[point.day] = point.close
    fx: dict[str, dict[date, Decimal]] = {}
    for rate in session.scalars(select(FxRateRow)):
        fx.setdefault(rate.currency, {})[rate.day] = rate.rate
    instruments = [
        DemoInstrument(
            symbol=r.symbol,
            name=r.name,
            kind=r.kind,
            country=r.country,
            exchange=r.exchange,
            currency=r.currency,
            price_unit=r.price_unit,
            provider=r.provider,
            provider_symbol=r.provider_symbol,
            synthetic=r.synthetic,
            closes=dict(sorted(closes.get(r.symbol, {}).items())),
            underlying=r.underlying,
            multiplier=r.multiplier,
            tick_size=r.tick_size,
            expiry=r.expiry,
            sleeve=r.sleeve,
        )
        for r in session.scalars(select(InstrumentRow).order_by(text("instruments.rowid")))
    ]
    meta = {m.key: m.value for m in session.scalars(select(MetaRow))}
    live_fx = {}
    for key, value in meta.items():
        if key.startswith(LIVE_FX_KEY):
            on, current = value.split("|")
            live_fx[key.removeprefix(LIVE_FX_KEY)] = (date.fromisoformat(on), Decimal(current))
    return Snapshot(
        complete=complete,
        live_fx=live_fx,
        as_of=date.fromisoformat(meta[AS_OF_KEY]),
        generated_at=meta[GENERATED_KEY],
        note=meta[NOTE_KEY],
        fx={currency: dict(sorted(rates.items())) for currency, rates in sorted(fx.items())},
        instruments=instruments,
    )


def upsert_instrument(session: Session, item: DemoInstrument) -> None:
    """Add an instrument or refresh its description; the owner's sleeve and symbol stay."""
    row = session.get(InstrumentRow, item.symbol)
    if row is None:
        session.add(
            InstrumentRow(
                symbol=item.symbol,
                name=item.name,
                kind=item.kind,
                currency=item.currency,
                country=item.country,
                exchange=item.exchange,
                price_unit=item.price_unit,
                sleeve=item.sleeve or default_sleeve(item.kind).value,
                provider=item.provider,
                provider_symbol=item.provider_symbol,
                synthetic=False,
            )
        )
        return
    row.name, row.kind, row.currency = item.name, item.kind, item.currency


def store_closes(session: Session, symbol: str, source: str, closes: dict[date, Decimal]) -> None:
    """Replace one instrument's closes from the first day given: history older than what a
    provider returns (a free plan often stops at a year) is kept."""
    if not closes:
        return
    session.execute(
        delete(PricePointRow).where(
            PricePointRow.symbol == symbol, PricePointRow.day >= min(closes)
        )
    )
    session.add_all(
        PricePointRow(symbol=symbol, day=d, close=c, source=source) for d, c in closes.items()
    )


def store_close(session: Session, symbol: str, source: str, day: date, close: Decimal) -> None:
    """Add or replace one day's price, leaving the rest of the history alone."""
    session.merge(PricePointRow(symbol=symbol, day=day, close=close, source=source))


def store_fx(session: Session, currency: str, rates: dict[date, Decimal]) -> None:
    """Merge NBP rates of one currency (older stored days are kept)."""
    for day, rate in rates.items():
        session.merge(FxRateRow(currency=currency, day=day, rate=rate, source=FX_SOURCE))


def store_live_fx(session: Session, currency: str, day: date, rate: Decimal) -> None:
    session.merge(MetaRow(key=LIVE_FX_KEY + currency, value=f"{day.isoformat()}|{rate}"))


def store_listing(session: Session, symbol: str, currency: str, price_unit: str) -> None:
    """Remember what currency and unit a listing is really quoted in, and apply it."""
    session.merge(MetaRow(key=LISTING_KEY + symbol, value=f"{currency}|{price_unit}"))
    row = session.get(InstrumentRow, symbol)
    if row is not None:
        row.currency, row.price_unit = currency, price_unit


def load_listings(session: Session) -> dict[str, tuple[str, str]]:
    """Confirmed listings: symbol -> (currency, price unit)."""
    listings = {}
    for row in session.scalars(select(MetaRow).where(MetaRow.key.startswith(LISTING_KEY))):
        currency, price_unit = row.value.split("|")
        listings[row.key.removeprefix(LISTING_KEY)] = (currency, price_unit)
    return listings


def set_market_meta(session: Session, as_of: date, note: str, generated_at: str) -> None:
    for key, value in (
        (NOTE_KEY, note),
        (AS_OF_KEY, as_of.isoformat()),
        (GENERATED_KEY, generated_at),
    ):
        session.merge(MetaRow(key=key, value=value))


def market_updated_at(session: Session) -> datetime | None:
    """When prices were last written by a refresh (real mode), or ``None``."""
    row = session.get(MetaRow, GENERATED_KEY)
    if row is None:
        return None
    try:
        return datetime.fromisoformat(row.value.replace("Z", "+00:00"))
    except ValueError:
        return None


def has_market(session: Session) -> bool:
    return session.get(MetaRow, AS_OF_KEY) is not None


def load_sleeves(session: Session) -> dict[str, Sleeve]:
    return {r.symbol: Sleeve(r.sleeve) for r in session.scalars(select(InstrumentRow))}


MAX_PROVIDER_SYMBOL = 64


def update_instrument(
    session: Session, symbol: str, sleeve: Sleeve, provider_symbol: str
) -> InstrumentRow:
    """The owner's edits of one instrument. Futures always belong to Contracts and nothing else
    can, because the engine values futures by their result, not as holdings."""
    row = session.get(InstrumentRow, symbol)
    if row is None:
        raise KeyError(symbol)
    provider_symbol = provider_symbol.strip()
    if not provider_symbol or len(provider_symbol) > MAX_PROVIDER_SYMBOL:
        raise ValueError("Symbol u dostawcy musi mieć od 1 do 64 znaków.")
    if not provider_symbol.isprintable():
        raise ValueError("Symbol u dostawcy zawiera niedozwolone znaki.")
    if (row.kind == "future") != (sleeve is Sleeve.CONTRACTS):
        raise ValueError(
            "Kontrakty należą do portfela Kontrakty, a akcje i ETF-y do Core lub Satellite."
        )
    row.sleeve = sleeve.value
    row.provider_symbol = provider_symbol
    return row
