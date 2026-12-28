"""Import XTB statements from a folder into the database (idempotent, never touches the files).

Statements are the XLSX files xStation exports, loose or inside the zip it downloads. Every file is
parsed, mapped to ledger entries and stored; an entry already in the database (same natural key) is
skipped, so importing the same statement twice changes nothing. Issues from every step are kept for
the Import screen: nothing unrecognised is dropped silently."""

import json
import tempfile
import zipfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from myportfolio.db.codec import to_row
from myportfolio.db.market import load_listings, upsert_instrument
from myportfolio.db.models import LedgerEntryRow, MetaRow
from myportfolio.db.repository import mark_own_transfers, save_accounts, save_entries
from myportfolio.db.session import session_scope
from myportfolio.demo.snapshot import DemoInstrument
from myportfolio.domain.ledger import AnyEntry
from myportfolio.domain.money import Currency
from myportfolio.importers.xtb.mapper import (
    MappedStatement,
    SeenInstrument,
    account_for_file,
    map_statement,
)
from myportfolio.importers.xtb.parser import Issue, XtbFormatError, parse_xtb_file
from myportfolio.importers.xtb.xlsx import MAX_MEMBER_BYTES, XlsxError
from myportfolio.providers.symbols import listing_for

REPORT_KEY = "last_import_report"
MAX_ZIP_MEMBERS = 50
ACCOUNT_ORDER = ("pln", "ike", "ikze", "eur", "usd")


@dataclass(frozen=True)
class FileReport:
    name: str
    account: str | None
    added: int = 0
    skipped: int = 0
    issues: tuple[str, ...] = ()
    error: str | None = None


@dataclass(frozen=True)
class ImportReport:
    files: tuple[FileReport, ...]

    @property
    def added(self) -> int:
        return sum(f.added for f in self.files)

    @property
    def issue_count(self) -> int:
        return sum(len(f.issues) + (f.error is not None) for f in self.files)


@contextmanager
def statement_files(directory: Path) -> Iterator[list[Path]]:
    """The XLSX files in ``directory`` (zips are opened into a temporary folder, only ``.xlsx``
    members, by base name, with a limit on count and size)."""
    with tempfile.TemporaryDirectory(prefix="statements-") as temp:
        found: list[Path] = []
        for path in sorted(directory.rglob("*")):
            if path.suffix.lower() == ".xlsx" and path.is_file():
                found.append(path)
            elif path.suffix.lower() == ".zip" and path.is_file():
                found.extend(_unzip(path, Path(temp)))
        yield sorted(found, key=lambda p: p.name)


def _unzip(path: Path, target: Path) -> list[Path]:
    extracted: list[Path] = []
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        return extracted
    with archive:
        members = [m for m in archive.infolist() if m.filename.lower().endswith(".xlsx")]
        for member in members[:MAX_ZIP_MEMBERS]:
            if member.file_size > MAX_MEMBER_BYTES:
                continue
            destination = target / Path(member.filename).name
            destination.write_bytes(archive.read(member))
            extracted.append(destination)
    return extracted


def _instrument(seen: SeenInstrument, price_unit: str = "major") -> DemoInstrument:
    listing = listing_for(seen.ticker)
    return DemoInstrument(
        symbol=seen.ticker,
        name=seen.name,
        kind=seen.kind,
        country=listing.country,
        exchange=listing.exchange or None,
        currency=seen.currency.value,
        price_unit=price_unit,
        provider=listing.provider,
        provider_symbol=listing.provider_symbol,
        synthetic=False,
        closes={},
    )


def _correct_listed(session: Session, entries: tuple[AnyEntry, ...], listed: set[str]) -> None:
    """Trades stored before their listing's currency was confirmed are rewritten in place (the
    order within a day is kept); a currency exchange that is no longer needed is removed."""
    trades = {e.key for e in entries if getattr(e, "symbol", None) in listed}
    keys = trades | {f"{key}:fx" for key in trades}
    fresh = {e.key: to_row(e).payload for e in entries if e.key in keys}
    for row in session.scalars(select(LedgerEntryRow).where(LedgerEntryRow.natural_key.in_(keys))):
        if row.natural_key not in fresh:
            session.delete(row)
        elif row.payload != fresh[row.natural_key]:
            row.payload = fresh[row.natural_key]


def _store(
    engine: Engine,
    mapped: MappedStatement,
    listings: Mapping[str, tuple[str, str]] | None = None,
) -> tuple[int, int]:
    listings = listings or {}
    with session_scope(engine) as session:
        # Shares rebuilt from Closed Positions used to be stored as cash purchases; they are
        # receipts now (no cash moves), so replace the old rows with the corrected entries.
        session.execute(
            delete(LedgerEntryRow).where(
                LedgerEntryRow.kind == "buy",
                LedgerEntryRow.natural_key.like("%:pos:%:open"),
            )
        )
        for seen in mapped.instruments.values():
            unit = listings[seen.ticker][1] if seen.ticker in listings else "major"
            upsert_instrument(session, _instrument(seen, unit))
        session.flush()
        _correct_listed(session, mapped.entries, set(listings))
        if mapped.entries:
            save_accounts(session, [mapped.account])
            session.flush()
        result = save_entries(session, list(mapped.entries))
        mark_own_transfers(session, mapped.entries)
        return result.added, result.skipped


def _describe(issue: Issue) -> str:
    return f"{issue.sheet}, wiersz {issue.row}: {issue.message}" if issue.row else issue.message


CONFIRMED_FILE = "confirmed.txt"


def confirmed_notes(directory: Path) -> tuple[str, ...]:
    """Issues the owner has looked at: one text per line in ``confirmed.txt``; a warning that
    contains such a text is not shown again. Blank lines and ``#`` comments are ignored."""
    try:
        lines = (directory / CONFIRMED_FILE).read_text(encoding="utf-8").splitlines()
    except OSError:
        return ()
    return tuple(s for line in lines if (s := line.strip()) and not s.startswith("#"))


def import_directory(engine: Engine, directory: Path) -> ImportReport:
    """Import every statement found in ``directory``; one broken file never stops the others."""
    confirmed = confirmed_notes(directory)
    reports: list[FileReport] = []
    with session_scope(engine) as session:
        listings = load_listings(session)
    currencies = {symbol: Currency(code) for symbol, (code, _) in listings.items()}
    with statement_files(directory) as paths:
        ordered = sorted(
            paths,
            key=lambda p: (
                ACCOUNT_ORDER.index(p.name.split("_", 1)[0].lower())
                if p.name.split("_", 1)[0].lower() in ACCOUNT_ORDER
                else len(ACCOUNT_ORDER),
                p.name,
            ),
        )
        for path in ordered:
            try:
                account = account_for_file(path)
                mapped = map_statement(parse_xtb_file(path), account, currencies)
            except (ValueError, XtbFormatError, XlsxError) as error:
                reports.append(FileReport(path.name, None, error=str(error)))
                continue
            added, skipped = _store(engine, mapped, listings)
            reports.append(
                FileReport(
                    path.name,
                    account.id,
                    added,
                    skipped,
                    tuple(
                        text
                        for text in map(_describe, mapped.issues)
                        if not any(note in text for note in confirmed)
                    ),
                )
            )
    report = ImportReport(tuple(reports))
    save_report(engine, report)
    return report


def save_report(engine: Engine, report: ImportReport) -> None:
    payload = [
        {
            "name": f.name,
            "account": f.account,
            "added": f.added,
            "skipped": f.skipped,
            "issues": list(f.issues),
            "error": f.error,
        }
        for f in report.files
    ]
    with session_scope(engine) as session:
        session.merge(MetaRow(key=REPORT_KEY, value=json.dumps(payload)))


def load_report(engine: Engine) -> ImportReport | None:
    with session_scope(engine) as session:
        row = session.get(MetaRow, REPORT_KEY)
        if row is None:
            return None
        return ImportReport(
            tuple(
                FileReport(
                    d["name"],
                    d["account"],
                    d["added"],
                    d["skipped"],
                    tuple(d["issues"]),
                    d["error"],
                )
                for d in json.loads(row.value)
            )
        )
