"""SQLAlchemy models. The ledger is the source of truth; positions, cost basis and returns are
derived by replaying it (docs/02-domain-model.md), so there are no position tables."""

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Boolean, Date, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from myportfolio.db.types import DecimalText


class Base(DeclarativeBase):
    pass


class AccountRow(Base):
    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    broker: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(16))  # ike | taxable | futures
    currency: Mapped[str] = mapped_column(String(3))


class InstrumentRow(Base):
    __tablename__ = "instruments"

    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))  # stock | etf | future
    currency: Mapped[str] = mapped_column(String(3))
    country: Mapped[str] = mapped_column(String(2))
    exchange: Mapped[str | None] = mapped_column(String(64))
    price_unit: Mapped[str] = mapped_column(String(8))  # major | minor (pence)
    sleeve: Mapped[str] = mapped_column(String(16))  # editable; defaults from the kind
    multiplier: Mapped[Decimal | None] = mapped_column(DecimalText)
    tick_size: Mapped[Decimal | None] = mapped_column(DecimalText)
    expiry: Mapped[date | None] = mapped_column(Date)
    underlying: Mapped[str | None] = mapped_column(String(32))
    provider: Mapped[str] = mapped_column(String(16))
    provider_symbol: Mapped[str] = mapped_column(String(64))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)


class LedgerEntryRow(Base):
    """One immutable ledger entry. The typed columns are what we query and sort by; the payload
    holds the entry's own fields as strings (decimals as text, so nothing is rounded)."""

    __tablename__ = "ledger_entries"
    __table_args__ = (Index("ix_ledger_account_day", "account_id", "occurred_on"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    natural_key: Mapped[str] = mapped_column(String(128), unique=True)  # idempotent imports
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"))
    occurred_on: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(16))
    symbol: Mapped[str | None] = mapped_column(String(32), index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class PricePointRow(Base):
    __tablename__ = "price_points"

    symbol: Mapped[str] = mapped_column(ForeignKey("instruments.symbol"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    close: Mapped[Decimal] = mapped_column(DecimalText)  # in the instrument's major unit
    source: Mapped[str] = mapped_column(String(16))


class BenchmarkPointRow(Base):
    """A market index level, kept apart from instruments: nothing here is held."""

    __tablename__ = "benchmark_points"

    key: Mapped[str] = mapped_column(String(16), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    close: Mapped[Decimal] = mapped_column(DecimalText)


class FxRateRow(Base):
    __tablename__ = "fx_rates"

    currency: Mapped[str] = mapped_column(String(3), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    rate: Mapped[Decimal] = mapped_column(DecimalText)  # PLN per unit
    source: Mapped[str] = mapped_column(String(16))


class TargetRow(Base):
    """Target allocation per sleeve, in percent. The three rows must add up to 100."""

    __tablename__ = "targets"

    sleeve: Mapped[str] = mapped_column(String(16), primary_key=True)
    percent: Mapped[Decimal] = mapped_column(DecimalText)


class MetaRow(Base):
    __tablename__ = "meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
