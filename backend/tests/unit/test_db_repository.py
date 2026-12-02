from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine

from myportfolio.db.repository import (
    load_accounts,
    load_entries,
    load_targets,
    save_accounts,
    save_entries,
    save_targets,
)
from myportfolio.db.session import make_engine, migrate, session_scope, sqlite_url
from myportfolio.demo.ledger import build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = make_engine(sqlite_url(tmp_path / "t.db"))
    migrate(engine)
    yield engine
    engine.dispose()


def test_the_whole_demo_ledger_round_trips_exactly(engine: Engine) -> None:
    ledger = build_demo_ledger(load_snapshot())
    with session_scope(engine) as session:
        save_accounts(session, list(ledger.accounts))
        result = save_entries(session, list(ledger.entries))
    assert result.added == len(ledger.entries)
    with session_scope(engine) as session:
        assert load_accounts(session) == list(ledger.accounts)
        loaded = load_entries(session)
    assert sorted(loaded, key=lambda e: e.key) == sorted(ledger.entries, key=lambda e: e.key)
    assert [e.on for e in loaded] == sorted(e.on for e in loaded)


def test_importing_the_same_entries_twice_adds_nothing(engine: Engine) -> None:
    ledger = build_demo_ledger(load_snapshot())
    with session_scope(engine) as session:
        save_accounts(session, list(ledger.accounts))
        save_entries(session, list(ledger.entries))
    with session_scope(engine) as session:
        again = save_entries(session, list(ledger.entries) + list(ledger.entries))
    assert (again.added, again.skipped) == (0, 2 * len(ledger.entries))
    with session_scope(engine) as session:
        assert len(load_entries(session)) == len(ledger.entries)


def test_targets_must_add_up_to_100(engine: Engine) -> None:
    with session_scope(engine) as session:
        save_targets(
            session,
            {"core": Decimal("60"), "satellite": Decimal("30.5"), "contracts": Decimal("9.5")},
        )
    with session_scope(engine) as session:
        assert load_targets(session)["satellite"] == Decimal("30.5")
    for bad in (
        {"core": Decimal("60"), "satellite": Decimal("30")},
        {"core": Decimal("110"), "satellite": Decimal("-10")},
    ):
        with (
            pytest.raises(ValueError, match=r"przedziale|sumować"),
            session_scope(engine) as session,
        ):
            save_targets(session, bad)


def test_every_ledger_entry_type_has_a_codec() -> None:
    from typing import get_args

    from myportfolio.db.codec import KINDS
    from myportfolio.domain.ledger import AnyEntry

    assert set(KINDS.values()) == set(get_args(AnyEntry))
