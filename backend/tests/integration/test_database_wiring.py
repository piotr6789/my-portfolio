from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text

from myportfolio.config import Settings
from myportfolio.db.bootstrap import (
    FINGERPRINT_KEY,
    is_ready,
    load_instrument_sleeves,
    seed_demo,
)
from myportfolio.db.models import InstrumentRow as InstrumentRowModel
from myportfolio.db.models import LedgerEntryRow, MetaRow
from myportfolio.db.session import session_scope
from myportfolio.demo.ledger import build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot
from myportfolio.domain.portfolio import default_sleeve
from myportfolio.main import create_app


def settings(tmp_path: Path, *, demo: bool = True) -> Settings:
    return Settings(data_dir=tmp_path, version="test", demo_mode=demo, demo_latency_ms=0)


def count(engine: Engine) -> int:
    with session_scope(engine) as session:
        return len(session.scalars(select(LedgerEntryRow.id)).all())


def test_demo_mode_stores_the_ledger_in_its_own_file(tmp_path: Path) -> None:
    with TestClient(create_app(settings(tmp_path))) as client:
        assert (tmp_path / "demo.db").exists()
        assert not (tmp_path / "myportfolio.db").exists()
        stored = count(client.app.state.db)  # type: ignore[attr-defined]
        assert stored == len(client.app.state.demo.entries)  # type: ignore[attr-defined]
        assert stored > 0


def test_pages_are_served_from_the_stored_ledger(tmp_path: Path) -> None:
    generated = build_demo_ledger(load_snapshot())
    with TestClient(create_app(settings(tmp_path))) as client:
        assert client.app.state.demo.entries == generated.entries  # type: ignore[attr-defined]
        assert client.get("/").status_code == 200
        assert client.get("/sleeves").status_code == 200


def test_restart_reuses_the_stored_ledger(tmp_path: Path) -> None:
    with TestClient(create_app(settings(tmp_path))):
        pass
    with TestClient(create_app(settings(tmp_path))) as client:
        engine = client.app.state.db  # type: ignore[attr-defined]
        assert seed_demo(engine, build_demo_ledger(load_snapshot())) is False


def test_a_changed_generator_replaces_the_stored_copy(tmp_path: Path) -> None:
    with TestClient(create_app(settings(tmp_path))) as client:
        engine = client.app.state.db  # type: ignore[attr-defined]
        with session_scope(engine) as session:
            session.merge(MetaRow(key=FINGERPRINT_KEY, value="stale"))
            session.query(LedgerEntryRow).filter(LedgerEntryRow.id <= 5).delete()
        assert seed_demo(engine, build_demo_ledger(load_snapshot())) is True
        assert count(engine) == len(client.app.state.demo.entries)  # type: ignore[attr-defined]


def test_ready_reports_the_database(tmp_path: Path) -> None:
    with TestClient(create_app(settings(tmp_path))) as client:
        body = client.get("/ready").json()
        assert body["checks"]["database"] is True
        engine = client.app.state.db  # type: ignore[attr-defined]
    engine.dispose()
    assert is_ready(engine) is True  # a disposed engine reconnects

    with TestClient(create_app(settings(tmp_path))) as client:
        real = client.app.state.db  # type: ignore[attr-defined]
        client.app.state.db = "not an engine"  # type: ignore[attr-defined]
        assert client.get("/ready").status_code == 503
        client.app.state.db = real  # type: ignore[attr-defined]


def test_without_demo_mode_the_real_database_is_empty_until_an_import(tmp_path: Path) -> None:
    with TestClient(create_app(settings(tmp_path, demo=False))) as client:
        assert (tmp_path / "myportfolio.db").exists()
        assert not (tmp_path / "demo.db").exists()
        assert client.get("/ready").json()["checks"]["database"] is True
        assert not hasattr(client.app.state, "portfolio")
        assert "Brak danych" in client.get("/settings").text


@pytest.mark.parametrize("path", ["/", "/accounts", "/settings"])
def test_screens_still_render(tmp_path: Path, path: str) -> None:
    with TestClient(create_app(settings(tmp_path))) as client:
        assert client.get(path).status_code == 200


class TestMarketData:
    def test_the_snapshot_round_trips_through_the_database_exactly(self, tmp_path: Path) -> None:
        original = load_snapshot()
        # the stored copy also carries the sleeve each instrument ended up in (the hint or the
        # default of its kind), so give the original the same before comparing
        for instrument in original.instruments:
            instrument.sleeve = instrument.sleeve or default_sleeve(instrument.kind).value
        with TestClient(create_app(settings(tmp_path))) as client:
            assert client.app.state.demo.snapshot == original  # type: ignore[attr-defined]

    def test_prices_are_stored_in_the_quoted_unit_as_text(self, tmp_path: Path) -> None:
        with TestClient(create_app(settings(tmp_path))) as client:
            engine = client.app.state.db  # type: ignore[attr-defined]
            with engine.connect() as connection:
                kinds = connection.execute(text("select distinct typeof(close) from price_points"))
                assert [row[0] for row in kinds] == ["text"]
                assert connection.execute(text("select count(*) from fx_rates")).scalar() > 0

    def test_a_chosen_sleeve_survives_a_refresh_of_the_market_data(self, tmp_path: Path) -> None:
        with TestClient(create_app(settings(tmp_path))) as client:
            engine = client.app.state.db  # type: ignore[attr-defined]
            with session_scope(engine) as session:
                session.get(InstrumentRowModel, "AAPL").sleeve = "core"  # type: ignore[union-attr]
                session.merge(MetaRow(key=FINGERPRINT_KEY, value="stale"))
            assert seed_demo(engine, build_demo_ledger(load_snapshot())) is True
            assert load_instrument_sleeves(engine)["AAPL"].value == "core"

    def test_instruments_missing_from_new_market_data_are_removed(self, tmp_path: Path) -> None:
        with TestClient(create_app(settings(tmp_path))) as client:
            engine = client.app.state.db  # type: ignore[attr-defined]
            with session_scope(engine) as session:
                session.merge(
                    InstrumentRowModel(
                        symbol="OLD",
                        name="Old",
                        kind="stock",
                        currency="USD",
                        country="US",
                        exchange=None,
                        price_unit="major",
                        sleeve="satellite",
                        provider="eodhd",
                        provider_symbol="OLD",
                        synthetic=False,
                    )
                )
                session.merge(MetaRow(key=FINGERPRINT_KEY, value="stale"))
            seed_demo(engine, build_demo_ledger(load_snapshot()))
            assert "OLD" not in load_instrument_sleeves(engine)

    def test_the_instruments_screen_shows_the_stored_sleeve(self, tmp_path: Path) -> None:
        with TestClient(create_app(settings(tmp_path))) as client:
            page = client.get("/instruments").text
            assert "Satellite" in page
