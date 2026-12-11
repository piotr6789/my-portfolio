"""A tiny real-mode database with invented instruments and trades."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Engine

from myportfolio.db.market import set_market_meta, upsert_instrument
from myportfolio.db.models import Base
from myportfolio.db.repository import save_accounts, save_entries
from myportfolio.db.session import make_engine, session_scope, sqlite_url
from myportfolio.demo.snapshot import DemoInstrument, Snapshot
from myportfolio.domain.ledger import Account, AccountKind, AnyEntry, Buy, Sell
from myportfolio.domain.money import Currency, Money

THURSDAY, FRIDAY, TODAY = date(2026, 12, 3), date(2026, 12, 4), date(2026, 12, 7)
ACCOUNT = Account("usd", "USD", "xtb", AccountKind.TAXABLE, Currency.USD)


def instrument(
    symbol: str,
    currency: str = "USD",
    provider: str = "twelvedata",
    closes: dict[date, Decimal] | None = None,
) -> DemoInstrument:
    return DemoInstrument(
        symbol=symbol,
        name=symbol,
        kind="stock",
        country="US",
        exchange=None,
        currency=currency,
        price_unit="major",
        provider=provider,
        provider_symbol=symbol.split(".")[0],
        synthetic=False,
        closes=closes or {},
    )


def _trade(
    kind: type[Buy] | type[Sell],
    symbol: str,
    on: date,
    quantity: str,
    price: str,
    currency: Currency,
) -> AnyEntry:
    return kind(
        ACCOUNT.id,
        on,
        f"{kind.__name__}:{symbol}:{on}",
        symbol,
        Decimal(quantity),
        Decimal(price),
        currency,
        Money(Decimal(0), currency),
    )


def buy(
    symbol: str,
    on: date,
    quantity: str = "1",
    price: str = "100",
    currency: Currency = Currency.USD,
) -> AnyEntry:
    return _trade(Buy, symbol, on, quantity, price, currency)


def sell(
    symbol: str,
    on: date,
    quantity: str = "1",
    price: str = "110",
    currency: Currency = Currency.USD,
) -> AnyEntry:
    return _trade(Sell, symbol, on, quantity, price, currency)


def snapshot(**overrides: Any) -> Snapshot:
    values: dict[str, Any] = {
        "as_of": TODAY,
        "generated_at": "2026-12-07T10:00:00Z",
        "note": "test",
        "fx": {},
        "instruments": [],
        "complete": False,
    }
    return Snapshot(**(values | overrides))


def new_database(
    directory: Path, instruments: list[DemoInstrument], entries: list[AnyEntry]
) -> Engine:
    engine = make_engine(sqlite_url(directory / "market.db"))
    Base.metadata.create_all(engine)
    with session_scope(engine) as session:
        for item in instruments:
            upsert_instrument(session, item)
        session.flush()
        save_accounts(session, [ACCOUNT])
        session.flush()
        save_entries(session, entries)
        set_market_meta(session, TODAY, "test", "2026-12-07T10:00:00Z")
    return engine
