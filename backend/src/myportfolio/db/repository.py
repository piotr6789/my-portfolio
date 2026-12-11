"""Reads and writes of the domain objects. Imports are idempotent: an entry whose natural key is
already stored is skipped, never duplicated or overwritten (the ledger is immutable)."""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from myportfolio.db.codec import from_row, to_row
from myportfolio.db.models import AccountRow, LedgerEntryRow, TargetRow
from myportfolio.domain.ledger import Account, AccountKind, AnyEntry, Deposit, Withdrawal
from myportfolio.domain.money import Currency
from myportfolio.domain.targets import validate_targets


@dataclass(frozen=True)
class SaveResult:
    added: int
    skipped: int


def save_accounts(session: Session, accounts: list[Account]) -> None:
    for account in accounts:
        session.merge(
            AccountRow(
                id=account.id,
                name=account.name,
                broker=account.broker,
                kind=account.kind.value,
                currency=account.currency.value,
            )
        )


def load_accounts(session: Session) -> list[Account]:
    # insertion order: the order accounts were defined in is the order they are shown in
    rows = session.scalars(select(AccountRow).order_by(text("accounts.rowid")))
    return [
        Account(r.id, r.name, r.broker, AccountKind(r.kind), Currency(r.currency)) for r in rows
    ]


def save_entries(session: Session, entries: list[AnyEntry]) -> SaveResult:
    existing = set(session.scalars(select(LedgerEntryRow.natural_key)))
    added = 0
    for entry in entries:
        if entry.key in existing:
            continue
        existing.add(entry.key)  # also guards duplicates inside one batch
        session.add(to_row(entry))
        added += 1
    return SaveResult(added, len(entries) - added)


def mark_own_transfers(session: Session, entries: Iterable[AnyEntry]) -> None:
    """Rows imported before moves between own accounts were recognised get the mark. Only this
    classification is added; amounts and dates are never touched."""
    marked = {e.key for e in entries if isinstance(e, Deposit | Withdrawal) and e.internal}
    if not marked:
        return
    for row in session.scalars(
        select(LedgerEntryRow).where(LedgerEntryRow.natural_key.in_(marked))
    ):
        if not row.payload.get("internal"):
            row.payload = {**row.payload, "internal": True}


def load_entries(session: Session) -> list[AnyEntry]:
    rows = session.scalars(
        select(LedgerEntryRow).order_by(LedgerEntryRow.occurred_on, LedgerEntryRow.id)
    )
    return [from_row(r) for r in rows]


def save_targets(session: Session, targets: dict[str, Decimal]) -> None:
    validate_targets(targets)
    session.query(TargetRow).delete()
    session.add_all(TargetRow(sleeve=s, percent=p) for s, p in targets.items())


def clear_targets(session: Session) -> None:
    session.query(TargetRow).delete()


def load_targets(session: Session) -> dict[str, Decimal]:
    return {
        r.sleeve: r.percent for r in session.scalars(select(TargetRow).order_by(TargetRow.sleeve))
    }
