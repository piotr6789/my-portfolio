import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myportfolio.config import Settings
from myportfolio.main import create_app
from myportfolio.web.instruments_view import instrument_rows
from myportfolio.web.settings_view import assumptions, data_sources

FAKE_TWELVE = "twelve-key-0123456789abcdef"
FAKE_EODHD = "eodhd-token-fedcba9876543210"


@pytest.fixture
def keyed_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "d",
        version="test",
        demo_mode=True,
        demo_latency_ms=0,
        TWELVE_DATA_API_KEY=FAKE_TWELVE,  # type: ignore[call-arg]
        EODHD_API_KEY=FAKE_EODHD,  # type: ignore[call-arg]
    )
    with TestClient(create_app(settings)) as client:
        return client


class TestSettings:
    def test_it_describes_the_data_and_the_version(self, demo_client: TestClient) -> None:
        html = demo_client.get("/settings").text
        assert "Demo (dane przykładowe)" in html
        assert "27.11.2026" in html
        assert ">45<" in html  # instruments
        assert ">147<" in html  # ledger entries
        assert 'href="/instruments"' in html
        assert 'href="/import"' in html

    def test_without_data_the_mode_says_so(self, client: TestClient) -> None:
        assert "Brak danych" in client.get("/settings").text

    def test_missing_keys_are_reported(self, demo_client: TestClient) -> None:
        html = demo_client.get("/settings").text
        assert html.count("brak klucza") == 2
        assert "bez klucza" in html  # NBP

    def test_configured_keys_are_reported_but_never_shown(self, keyed_client: TestClient) -> None:
        html = keyed_client.get("/settings").text
        assert html.count("klucz ustawiony") == 2
        assert "brak klucza" not in html
        assert FAKE_TWELVE not in html
        assert FAKE_EODHD not in html
        assert "nigdy jego wartość" in html

    def test_secrets_are_not_exposed_through_the_settings_repr(self) -> None:
        settings = Settings(TWELVE_DATA_API_KEY=FAKE_TWELVE)  # type: ignore[call-arg]
        assert FAKE_TWELVE not in repr(settings)
        assert FAKE_TWELVE not in str(settings.model_dump())

    def test_the_unverified_assumptions_are_listed(self, demo_client: TestClient) -> None:
        html = demo_client.get("/settings").text
        for label in ("Depozyt zabezpieczający", "Roczne limity wpłat na IKE", "Spread przy"):
            assert label in html
        assert html.count("niezweryfikowane") == len(assumptions())
        assert "10% ekspozycji" in html

    def test_the_theme_can_be_chosen_explicitly(self, demo_client: TestClient) -> None:
        html = demo_client.get("/settings").text
        assert 'data-theme-set="light"' in html
        assert 'data-theme-set="dark"' in html
        assert re.search(r'href="/settings" aria-current="page"', html)


class TestSettingsModel:
    def test_sources_follow_the_configured_keys(self) -> None:
        none = {s.name: s.configured for s in data_sources(Settings())}
        assert none == {"Twelve Data": False, "EODHD": False, "NBP": None}
        both = Settings(TWELVE_DATA_API_KEY="a", EODHD_API_KEY="b")  # type: ignore[call-arg]
        assert all(s.configured in (True, None) for s in data_sources(both))

    def test_assumptions_are_formatted_for_polish_readers(self) -> None:
        values = {a.label: a.value for a in assumptions()}
        assert values["Prowizja za kontrakt"] == "4\N{NO-BREAK SPACE}zł"
        assert values["Spread przy przewalutowaniu"] == "0,5%"
        assert "26\N{NO-BREAK SPACE}019\N{NO-BREAK SPACE}zł" in values["Roczne limity wpłat na IKE"]
        assert "DE 26,375%" in values["Podatek u źródła od dywidend"]


class TestImport:
    def test_demo_mode_explains_that_import_needs_real_mode(self, demo_client: TestClient) -> None:
        html = demo_client.get("/import").text
        assert "Tryb demo" in html
        assert "MYPORTFOLIO_DEMO_MODE=false" in html
        assert "/import/run" not in html

    def test_real_mode_offers_the_two_steps_and_how_it_works(self, client: TestClient) -> None:
        html = client.get("/import").text
        assert 'action="/import/run"' in html
        assert 'action="/import/prices"' in html
        assert "Nic jeszcze nie zaimportowano" in html
        for promise in ("Bezpieczeństwo", "Prywatność"):
            assert promise in html
        assert 'href="/settings"' in html


class TestInstruments:
    def test_every_instrument_is_listed_by_sleeve_then_symbol(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/instruments").text
        symbols = re.findall(r'<div class="row-ticker">(\w+)</div>', html)
        assert len(symbols) == 45
        app = demo_client.app
        stored = {s: i.sleeve for s, i in app.state.portfolio.instruments.items()}  # type: ignore[attr-defined]
        rows = instrument_rows(app.state.demo.snapshot, stored)  # type: ignore[attr-defined]
        assert symbols == [r.symbol for r in rows]
        assert [r.sleeve for r in rows[:8]] == ["Core"] * 8
        assert [r.sleeve for r in rows[-8:]] == ["Kontrakty"] * 8
        assert [r.sleeve for r in rows if r.sleeve == "Crypto"] == ["Crypto"] * 8

    def test_london_stocks_are_flagged_as_quoted_in_pence(self, demo_client: TestClient) -> None:
        rows = {
            r.symbol: r
            for r in instrument_rows(demo_client.app.state.demo.snapshot)  # type: ignore[attr-defined]
        }
        assert rows["SHEL"].unit == "grosze (GBX)"
        assert rows["AAPL"].unit == "waluta główna"
        assert rows["FPKOZ26"].source == "wyliczony (demo)"
        assert rows["AAPL"].source == "Twelve Data"
        assert rows["PKO"].provider_symbol == "PKO.WAR"

    def test_it_explains_what_can_be_edited(self, demo_client: TestClient) -> None:
        html = demo_client.get("/instruments").text
        assert "Kontrakty zawsze należą do Kontrakty" in html
        assert 'method="post" action="/instruments/AAPL"' in html

    def test_without_data_it_explains_what_to_do(self, client: TestClient) -> None:
        html = client.get("/instruments").text
        assert "Brak danych do wyświetlenia" in html


class TestHermeticSettings:
    """The suite must never pick up a developer's real keys (see tests/conftest.py)."""

    def test_an_env_file_in_the_working_directory_is_ignored(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / ".env").write_text("TWELVE_DATA_API_KEY=would-be-a-real-key\n")
        monkeypatch.chdir(tmp_path)
        assert Settings().twelve_data_api_key is None

    def test_an_explicit_environment_variable_still_works(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("EODHD_API_KEY", "set-by-the-test")
        settings = Settings()
        assert settings.eodhd_api_key is not None
        assert settings.eodhd_api_key.get_secret_value() == "set-by-the-test"
