"""Consistent, verified backups of the real data (the only state the app has).

A backup is a zip holding a point-in-time copy of the SQLite database (taken with SQLite's own
backup API, so it is consistent even while the app writes) and the owner's statement files. Every
archive is restored into a temporary folder and checked right after it is written, because an
untested backup is a hope, not a backup."""

import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

BACKUP_DIR = "backups"
PREFIX = "myportfolio-"
KEEP_DEFAULT = 14
DB_MEMBER = "database.sqlite"
IMPORTS = "imports"


class BackupError(Exception):
    pass


@dataclass(frozen=True)
class BackupInfo:
    path: Path
    created_at: datetime


def backup_dir(data_dir: Path) -> Path:
    return data_dir / BACKUP_DIR


def create_backup(data_dir: Path, database: Path, now: datetime | None = None) -> Path:
    """Write ``myportfolio-<UTC time>.zip`` into ``<data_dir>/backups`` and return it."""
    if not database.is_file():
        raise BackupError("there is no database to back up yet")
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%d-%H%M%S")
    target_dir = backup_dir(data_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    archive = target_dir / f"{PREFIX}{stamp}.zip"
    with tempfile.TemporaryDirectory(prefix="backup-") as temp:
        snapshot = Path(temp) / DB_MEMBER
        source = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)
        destination = sqlite3.connect(snapshot)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        partial = archive.with_suffix(".partial")
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.write(snapshot, DB_MEMBER)
            imports = data_dir / IMPORTS
            if imports.is_dir():
                for file in sorted(p for p in imports.rglob("*") if p.is_file()):
                    bundle.write(file, f"{IMPORTS}/{file.relative_to(imports).as_posix()}")
        partial.replace(archive)
    return archive


def verify_backup(archive: Path) -> int:
    """Restore into a temporary folder and check the database. Returns the ledger entry count."""
    with tempfile.TemporaryDirectory(prefix="restore-") as temp:
        try:
            with zipfile.ZipFile(archive) as bundle:
                if DB_MEMBER not in bundle.namelist():
                    raise BackupError("the archive holds no database")
                restored = Path(temp) / DB_MEMBER
                with bundle.open(DB_MEMBER) as src, restored.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        except zipfile.BadZipFile as error:
            raise BackupError("the archive is not a valid zip") from error
        connection = sqlite3.connect(restored)
        try:
            if connection.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise BackupError("the restored database failed its integrity check")
            tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master")}
            if "ledger_entries" not in tables:
                raise BackupError("the restored database has no ledger")
            row = connection.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()
            return int(row[0])
        except sqlite3.DatabaseError as error:
            raise BackupError("the restored database cannot be read") from error
        finally:
            connection.close()


def restore_backup(archive: Path, data_dir: Path, database: Path) -> None:
    """Put an archive back (the app must be stopped). The current database and imports are
    moved aside first, never deleted."""
    verify_backup(archive)
    aside = data_dir / f"replaced-{datetime.now(UTC):%Y%m%d-%H%M%S}"
    aside.mkdir(parents=True)
    if database.exists():
        shutil.move(database, aside / database.name)
    if (data_dir / IMPORTS).is_dir():
        shutil.move(data_dir / IMPORTS, aside / IMPORTS)
    with zipfile.ZipFile(archive) as bundle:
        with bundle.open(DB_MEMBER) as src, database.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        for name in bundle.namelist():
            if name.startswith(f"{IMPORTS}/") and not name.endswith("/"):
                target = (data_dir / name).resolve()
                if not target.is_relative_to((data_dir / IMPORTS).resolve()):
                    raise BackupError("the archive tries to write outside the imports folder")
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(name) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)


def _parse(path: Path) -> datetime:
    stamp = path.stem.removeprefix(PREFIX)
    return datetime.strptime(stamp, "%Y%m%d-%H%M%S").replace(tzinfo=UTC)


def list_backups(data_dir: Path) -> list[BackupInfo]:
    found = []
    for path in backup_dir(data_dir).glob(f"{PREFIX}*.zip"):
        try:
            created = _parse(path)
        except ValueError:
            continue
        found.append(BackupInfo(path, created))
    return sorted(found, key=lambda b: b.created_at, reverse=True)


def prune(data_dir: Path, keep: int = KEEP_DEFAULT) -> int:
    old = list_backups(data_dir)[keep:]
    for backup in old:
        backup.path.unlink(missing_ok=True)
    return len(old)


def backup_and_verify(data_dir: Path, database: Path, keep: int = KEEP_DEFAULT) -> BackupInfo:
    """One full cycle: write, restore-test, then prune. A failed test removes the bad archive."""
    archive = create_backup(data_dir, database)
    try:
        verify_backup(archive)
    except BackupError:
        archive.unlink(missing_ok=True)
        raise
    prune(data_dir, keep)
    return BackupInfo(archive, _parse(archive))
