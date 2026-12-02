from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, StatementError

from myportfolio.db.models import AccountRow, Base, FxRateRow, LedgerEntryRow
from myportfolio.db.session import make_engine, migrate, session_scope, sqlite_url


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = make_engine(sqlite_url(tmp_path / "test.db"))
    migrate(engine)
    yield engine
    engine.dispose()


def test_migrations_match_the_models(engine: Engine) -> None:
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert diff == []


def test_migrating_twice_is_harmless(engine: Engine) -> None:
    migrate(engine)
    with engine.connect() as connection:
        assert (
            connection.execute(text("select version_num from alembic_version")).scalar() == "0001"
        )


def test_decimals_round_trip_exactly_and_are_stored_as_text(engine: Engine) -> None:
    rate = Decimal("4.123456789012345678")
    with session_scope(engine) as session:
        session.add(FxRateRow(currency="EUR", day=date(2026, 1, 2), rate=rate, source="nbp"))
    with session_scope(engine) as session:
        assert session.get(FxRateRow, ("EUR", date(2026, 1, 2))).rate == rate  # type: ignore[union-attr]
    with engine.connect() as connection:
        raw = connection.execute(text("select typeof(rate), rate from fx_rates")).one()
    assert raw == ("text", "4.123456789012345678")


def test_floats_are_rejected_as_money(engine: Engine) -> None:
    with pytest.raises(StatementError, match="expected Decimal"), session_scope(engine) as session:
        session.add(FxRateRow(currency="EUR", day=date(2026, 1, 2), rate=4.2, source="x"))  # type: ignore[arg-type]


def test_foreign_keys_and_natural_key_are_enforced(engine: Engine) -> None:
    with pytest.raises(IntegrityError), session_scope(engine) as session:
        session.add(
            LedgerEntryRow(
                natural_key="a",
                account_id="missing",
                occurred_on=date(2026, 1, 1),
                kind="deposit",
                payload={},
            )
        )
    with session_scope(engine) as session:
        session.add(AccountRow(id="ike", name="IKE", broker="xtb", kind="ike", currency="PLN"))
    entry = {"account_id": "ike", "occurred_on": date(2026, 1, 1), "kind": "deposit", "payload": {}}
    with session_scope(engine) as session:
        session.add(LedgerEntryRow(natural_key="k1", **entry))
    with pytest.raises(IntegrityError), session_scope(engine) as session:
        session.add(LedgerEntryRow(natural_key="k1", **entry))
