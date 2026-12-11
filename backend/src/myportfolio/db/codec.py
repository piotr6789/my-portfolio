"""Ledger entries <-> database rows. The payload is generic over the entry dataclasses, so a new
entry type needs no new code here: Decimal and Money are written as strings, never floats."""

from dataclasses import fields
from decimal import Decimal
from typing import Any

from myportfolio.db.models import LedgerEntryRow
from myportfolio.domain.ledger import (
    AnyEntry,
    Buy,
    Deposit,
    Dividend,
    Fee,
    FutureTrade,
    FxConversion,
    Interest,
    Receipt,
    Sell,
    StockSplit,
    Withdrawal,
)
from myportfolio.domain.money import Currency, Money

KINDS: dict[str, type] = {
    "deposit": Deposit,
    "withdrawal": Withdrawal,
    "fx_conversion": FxConversion,
    "buy": Buy,
    "receipt": Receipt,
    "sell": Sell,
    "dividend": Dividend,
    "fee": Fee,
    "interest": Interest,
    "stock_split": StockSplit,
    "future_trade": FutureTrade,
}
KIND_OF = {cls: kind for kind, cls in KINDS.items()}
BASE_FIELDS = {"account_id", "on", "key"}


def _encode(value: Any) -> Any:
    if isinstance(value, Money):
        return {"amount": format(value.amount, "f"), "currency": value.currency.value}
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, Currency):
        return value.value
    return value


def _decode(annotation: Any, value: Any) -> Any:
    if annotation in (Money, "Money"):
        return Money(Decimal(value["amount"]), Currency(value["currency"]))
    if annotation in (Decimal, "Decimal"):
        return Decimal(value)
    if annotation in (Currency, "Currency"):
        return Currency(value)
    return value


def to_row(entry: AnyEntry) -> LedgerEntryRow:
    payload = {
        f.name: _encode(getattr(entry, f.name)) for f in fields(entry) if f.name not in BASE_FIELDS
    }
    return LedgerEntryRow(
        natural_key=entry.key,
        account_id=entry.account_id,
        occurred_on=entry.on,
        kind=KIND_OF[type(entry)],
        symbol=getattr(entry, "symbol", None),
        payload=payload,
    )


def from_row(row: LedgerEntryRow) -> AnyEntry:
    cls = KINDS[row.kind]
    values = {
        f.name: _decode(f.type, row.payload[f.name])
        for f in fields(cls)
        # a field added later is missing from older rows and keeps its default
        if f.name not in BASE_FIELDS and f.name in row.payload
    }
    return cls(account_id=row.account_id, on=row.occurred_on, key=row.natural_key, **values)  # type: ignore[no-any-return]
