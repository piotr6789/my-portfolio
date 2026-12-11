import sqlite3
import time
import zipfile
from contextlib import closing
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myportfolio.config import Settings
from myportfolio.db.repository import save_accounts, save_entries
from myportfolio.db.session import session_scope
from myportfolio.domain.ledger import Account, AccountKind, Deposit
from myportfolio.domain.money import Currency, Money
from myportfolio.main import create_app
from myportfolio.services import backup
from myportfolio.web import backup_job

NOW = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)


def make_database(path: Path, entries: int = 2) -> None:
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE ledger_entries (id INTEGER PRIMARY KEY, key TEXT)")
        connection.executemany(
            "INSERT INTO ledger_entries (key) VALUES (?)", [(f"k{i}",) for i in range(entries)]
        )
        connection.commit()


@pytest.fixture
def data(tmp_path: Path) -> Path:
    (tmp_path / "imports").mkdir()
    (tmp_path / "imports" / "PLN_1.txt").write_text("statement", encoding="utf-8")
    make_database(tmp_path / "myportfolio.db")
    return tmp_path


def test_backup_holds_a_consistent_database_and_the_statements(data: Path) -> None:
    archive = backup.create_backup(data, data / "myportfolio.db", NOW)
    assert archive.name == "myportfolio-20261203-100000.zip"
    with zipfile.ZipFile(archive) as bundle:
        assert set(bundle.namelist()) == {"database.sqlite", "imports/PLN_1.txt"}
    assert backup.verify_backup(archive) == 2


def test_nothing_to_back_up_before_the_first_import(tmp_path: Path) -> None:
    with pytest.raises(backup.BackupError):
        backup.create_backup(tmp_path, tmp_path / "myportfolio.db")


@pytest.mark.parametrize("content", [b"not a zip", b""])
def test_verify_rejects_a_broken_archive(tmp_path: Path, content: bytes) -> None:
    broken = tmp_path / "x.zip"
    broken.write_bytes(content)
    with pytest.raises(backup.BackupError):
        backup.verify_backup(broken)


def test_verify_rejects_an_archive_without_database_or_ledger(tmp_path: Path) -> None:
    empty = tmp_path / "a.zip"
    with zipfile.ZipFile(empty, "w") as bundle:
        bundle.writestr("readme.txt", "x")
    with pytest.raises(backup.BackupError, match="no database"):
        backup.verify_backup(empty)
    other = tmp_path / "b.zip"
    with zipfile.ZipFile(other, "w") as bundle:
        bundle.writestr("database.sqlite", b"this is not sqlite at all, just text" * 10)
    with pytest.raises(backup.BackupError):
        backup.verify_backup(other)
    no_ledger = tmp_path / "c.sqlite"
    with closing(sqlite3.connect(no_ledger)) as connection:
        connection.execute("CREATE TABLE other (x)")
        connection.commit()
    third = tmp_path / "c.zip"
    with zipfile.ZipFile(third, "w") as bundle:
        bundle.write(no_ledger, "database.sqlite")
    with pytest.raises(backup.BackupError, match="no ledger"):
        backup.verify_backup(third)


def test_pruning_keeps_only_the_newest(data: Path) -> None:
    for day in range(1, 6):
        backup.create_backup(data, data / "myportfolio.db", datetime(2026, 12, day, tzinfo=UTC))
    assert backup.prune(data, keep=2) == 3
    assert [b.created_at.day for b in backup.list_backups(data)] == [5, 4]


def test_unrelated_files_in_the_backup_folder_are_ignored(data: Path) -> None:
    (data / "backups").mkdir()
    (data / "backups" / "myportfolio-garbage.zip").write_bytes(b"x")
    (data / "backups" / "notes.txt").write_text("x", encoding="utf-8")
    assert backup.list_backups(data) == []


def test_backup_and_verify_removes_an_archive_that_fails_its_test(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_: Path) -> int:
        raise backup.BackupError("nope")

    monkeypatch.setattr(backup, "verify_backup", refuse)
    with pytest.raises(backup.BackupError):
        backup.backup_and_verify(data, data / "myportfolio.db")
    assert backup.list_backups(data) == []


def test_restore_puts_the_data_back_and_keeps_the_replaced_copy(data: Path) -> None:
    database = data / "myportfolio.db"
    info = backup.backup_and_verify(data, database)
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("DELETE FROM ledger_entries")
        connection.commit()
    (data / "imports" / "PLN_1.txt").write_text("changed", encoding="utf-8")
    backup.restore_backup(info.path, data, database)
    assert backup.verify_backup(info.path) == 2
    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM ledger_entries").fetchone() == (2,)
    assert (data / "imports" / "PLN_1.txt").read_text(encoding="utf-8") == "statement"
    aside = next(data.glob("replaced-*"))
    assert (aside / "imports" / "PLN_1.txt").read_text(encoding="utf-8") == "changed"


def test_restore_refuses_a_path_escaping_archive(
    data: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    evil = tmp_path_factory.mktemp("evil") / "evil.zip"
    make_database(evil.parent / "d.sqlite")
    with zipfile.ZipFile(evil, "w") as bundle:
        bundle.write(evil.parent / "d.sqlite", "database.sqlite")
        bundle.writestr("imports/../../outside.txt", "x")
    with pytest.raises(backup.BackupError, match="outside"):
        backup.restore_backup(evil, data, data / "myportfolio.db")


def test_the_cli_round_trip(data: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "backup_cli", Path(__file__).resolve().parents[3] / "scripts" / "backup.py"
    )
    assert spec is not None
    assert spec.loader is not None
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    assert cli.main(["create", "--data", str(data)]) == 0
    assert cli.main(["verify", "--data", str(data)]) == 0
    archive = backup.list_backups(data)[0].path
    assert cli.main(["restore", str(archive), "--data", str(data)]) == 0
    assert "OK, 2 ledger entries" in capsys.readouterr().out
    assert cli.main(["verify", "--data", str(data / "nowhere")]) == 1
    assert cli.main(["create", "--data", str(data / "nowhere")]) == 1


def real_app(tmp_path: Path, **kwargs: object) -> TestClient:
    settings = Settings(data_dir=tmp_path, version="t", demo_mode=False, **kwargs)  # type: ignore[arg-type]
    return TestClient(create_app(settings))


def test_daily_job_writes_a_verified_backup_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backup_job, "FIRST_DELAY_SECONDS", 0)
    monkeypatch.setattr(backup_job, "TICK_SECONDS", 0.2)
    with real_app(tmp_path) as client:
        engine = client.app.state.db  # type: ignore[attr-defined]
        with session_scope(engine) as session:
            save_accounts(session, [Account("a", "A", "xtb", AccountKind.TAXABLE, Currency.PLN)])
            save_entries(
                session, [Deposit("a", date(2026, 1, 2), "d1", Money(Decimal(10), Currency.PLN))]
            )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not backup.list_backups(tmp_path):
            time.sleep(0.1)
        found = backup.list_backups(tmp_path)
        assert len(found) == 1
        text = client.get("/metrics").text
        # the archive appears a moment before the job records that it succeeded
        while time.monotonic() < deadline and "last_backup_timestamp_seconds" not in text:
            time.sleep(0.1)
            text = client.get("/metrics").text
        assert "myportfolio_backup_failing 0.0" in text
        assert "myportfolio_last_backup_timestamp_seconds" in text


def test_job_is_off_in_demo_and_when_disabled(tmp_path: Path) -> None:
    demo = create_app(Settings(data_dir=tmp_path / "d", version="t", demo_mode=True))
    assert backup_job.start(demo) is None
    off = real_app(tmp_path / "o", backups=False).app
    assert backup_job.start(off) is None  # type: ignore[arg-type]
