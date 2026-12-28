import zipfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myportfolio.config import Settings
from myportfolio.main import create_app
from myportfolio.providers.base import DailyClose, NotFoundError, PriceSeries
from tests.xtb_support import sheets, write_xlsx

D = Decimal
HEADERS = {"content-type": "application/x-www-form-urlencoded"}


class FakeSource:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.calls: list[str] = []
        self.fail = fail or set()

    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        self.calls.append(symbol)
        if symbol in self.fail:
            raise NotFoundError(f"{symbol} unknown")
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        closes = tuple(
            DailyClose(day, D("100") + D(i) / 10) for i, day in enumerate(days) if day.weekday() < 5
        )
        return PriceSeries(symbol, closes)


class FakeFx:
    def rates(self, currency: str, start: date, end: date) -> dict[date, Decimal]:
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        return {day: D("4.0") for day in days if day.weekday() < 5}


@pytest.fixture
def source(monkeypatch: pytest.MonkeyPatch) -> FakeSource:
    fake = FakeSource()
    monkeypatch.setattr(
        "myportfolio.web.import_screen.build_sources", lambda s, h: {"twelvedata": fake}
    )
    monkeypatch.setattr("myportfolio.web.import_screen.build_fx_source", lambda h: FakeFx())
    return fake


def make(tmp_path: Path, key: bool = True) -> TestClient:
    settings = Settings(
        data_dir=tmp_path,
        version="test",
        demo_mode=False,
        TWELVE_DATA_API_KEY="k" if key else None,  # type: ignore[call-arg]
    )
    return TestClient(create_app(settings), follow_redirects=False)


def statement(tmp_path: Path, name: str = "USD_1_2006.xlsx") -> Path:
    directory = tmp_path / "imports"
    directory.mkdir(exist_ok=True)
    return write_xlsx(directory / name, sheets())


def post(client: TestClient, path: str, origin: str | None = None) -> int:
    headers = dict(HEADERS)
    if origin:
        headers["origin"] = origin
    return client.post(path, headers=headers).status_code


class TestImporting:
    def test_without_statements_the_report_is_empty_and_the_app_has_no_data(
        self, tmp_path: Path
    ) -> None:
        with make(tmp_path) as client:
            assert post(client, "/import/run") == 303
            assert client.get("/import?done=import").status_code == 200
            assert "Brak danych" in client.get("/settings").text
            assert client.get("/").status_code == 200

    def test_a_statement_is_imported_with_its_issues_listed(self, tmp_path: Path) -> None:
        statement(tmp_path)
        with make(tmp_path) as client:
            assert post(client, "/import/run") == 303
            html = client.get("/import").text
            assert "USD_1_2006.xlsx" in html
            assert "konto usd" in html
            assert "nowych wpisów" in html
            assert "Do sprawdzenia" in html
            assert "Margin call" in html  # the unknown operation is shown, not hidden
            assert "Odśwież ceny" in html

    def test_importing_twice_adds_nothing_the_second_time(self, tmp_path: Path) -> None:
        statement(tmp_path)
        with make(tmp_path) as client:
            post(client, "/import/run")
            first = client.get("/import").text
            post(client, "/import/run")
            second = client.get("/import").text
        assert "pominiętych (już były) 0" in first
        assert "nowych wpisów 0," in second

    def test_zips_are_opened_and_a_broken_file_does_not_stop_the_others(
        self, tmp_path: Path
    ) -> None:
        directory = tmp_path / "imports"
        statement(tmp_path, "USD_1_2006.xlsx")
        (directory / "PLN_9_2006.xlsx").write_text("not a workbook")
        with zipfile.ZipFile(directory / "pack.zip", "w") as archive:
            archive.writestr("deep/EUR_2_2006.xlsx", (directory / "USD_1_2006.xlsx").read_bytes())
            archive.writestr("notes.txt", "ignored")
        (directory / "broken.zip").write_text("nope")
        with make(tmp_path) as client:
            post(client, "/import/run")
            html = client.get("/import").text
        assert "konto eur" in html
        assert "konto usd" in html
        assert "PLN_9_2006.xlsx" in html
        assert "błąd" in html

    def test_an_unknown_file_prefix_is_reported_as_an_error(self, tmp_path: Path) -> None:
        directory = tmp_path / "imports"
        statement(tmp_path, "whatever.xlsx")
        with make(tmp_path) as client:
            post(client, "/import/run")
            assert "cannot tell the account" in client.get("/import").text
        assert directory.exists()


class TestPricesAndScreens:
    def test_after_importing_and_refreshing_prices_the_portfolio_is_shown(
        self, tmp_path: Path, source: FakeSource
    ) -> None:
        statement(tmp_path)
        with make(tmp_path) as client:
            post(client, "/import/run")
            assert not hasattr(client.app.state, "portfolio")  # no prices yet
            assert post(client, "/import/prices") == 303
            assert sorted(set(source.calls)) == ["AAA", "BBB", "CCC"]
            html = client.get("/import?done=prices").text
            assert "pobrano 3 instrumentów" in html
            assert "Bez ceny" not in html
            dashboard = client.get("/").text
            assert "AAA.US" in dashboard
            assert "Tryb demo" not in dashboard
            assert "Dane z wyciągów XTB" in client.get("/settings").text
            assert client.get("/positions/usd/AAA.US").status_code == 200
            assert client.get("/instruments").status_code == 200
            assert client.get("/accounts").status_code == 200

    def test_the_data_survives_a_restart(self, tmp_path: Path, source: FakeSource) -> None:
        statement(tmp_path)
        with make(tmp_path) as client:
            post(client, "/import/run")
            post(client, "/import/prices")
        with make(tmp_path) as client:
            assert "AAA.US" in client.get("/").text

    def test_an_instrument_without_a_price_is_listed_and_priced_from_its_trades(
        self, tmp_path: Path, source: FakeSource
    ) -> None:
        source.fail = {"BBB"}
        statement(tmp_path)
        with make(tmp_path) as client:
            post(client, "/import/run")
            post(client, "/import/prices")
            html = client.get("/import?done=prices").text
            assert "Bez ceny: 1" in html
            assert "BBB.US: BBB unknown" in html
            assert "BBB.US" in client.get("/").text

    def test_without_an_api_key_the_us_prices_are_reported_missing(self, tmp_path: Path) -> None:
        statement(tmp_path)
        with make(tmp_path, key=False) as client:
            post(client, "/import/run")
            html = client.get("/import").text
            assert "Brak klucza Twelve Data" in html

    def test_the_import_actions_refuse_cross_site_posts_and_demo_mode(
        self, tmp_path: Path, source: FakeSource
    ) -> None:
        with make(tmp_path) as client:
            assert post(client, "/import/run", origin="http://evil.example") == 403
            assert post(client, "/import/prices", origin="http://evil.example") == 403
        demo = Settings(
            data_dir=tmp_path / "demo", version="test", demo_mode=True, demo_latency_ms=0
        )
        with TestClient(create_app(demo), follow_redirects=False) as client:
            assert post(client, "/import/run") == 404
            assert post(client, "/import/prices") == 404


class TestConfirmedIssues:
    def test_a_confirmed_warning_is_no_longer_shown(self, tmp_path: Path) -> None:
        statement(tmp_path)
        with make(tmp_path) as client:
            post(client, "/import/run")
            assert "Margin call" in client.get("/import").text
            (tmp_path / "imports" / "confirmed.txt").write_text(
                "# checked by the owner\n\nMargin call\n"
            )
            post(client, "/import/run")
            html = client.get("/import").text
        assert "Margin call" not in html

    def test_without_the_file_nothing_is_confirmed(self, tmp_path: Path) -> None:
        from myportfolio.services.importing import confirmed_notes

        assert confirmed_notes(tmp_path) == ()


def test_the_empty_dashboard_points_to_the_import_screen(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        html = client.get("/").text
    assert "Brak danych do wyświetlenia" in html
    assert 'href="/import"' in html


class Quoting(FakeSource):
    def __init__(self, price: str = "123.45") -> None:
        super().__init__()
        self.price = D(price)

    def latest_price(self, symbol: str) -> Decimal:
        self.calls.append(f"quote:{symbol}")
        return self.price


class TestQuotesOnly:
    def test_quotes_are_added_as_todays_price_without_touching_the_history(
        self, tmp_path: Path, source: FakeSource
    ) -> None:
        from datetime import UTC, datetime

        from sqlalchemy import select

        from myportfolio.db.models import PricePointRow
        from myportfolio.db.session import session_scope
        from myportfolio.services.market_refresh import refresh_quotes

        statement(tmp_path)
        with make(tmp_path) as client:
            post(client, "/import/run")
            post(client, "/import/prices")
            engine = client.app.state.db
            with session_scope(engine) as session:
                before = len(session.scalars(select(PricePointRow)).all())
            quoting = Quoting()
            today = datetime.now(UTC).date()
            done = refresh_quotes(engine, {"twelvedata": quoting}, {"twelvedata"}, today)
            assert done == ("AAA.US", "BBB.US", "CCC.US")
            with session_scope(engine) as session:
                rows = session.scalars(select(PricePointRow)).all()
                latest = {r.symbol: r.close for r in rows if r.day == today}
            assert latest == {s: D("123.45") for s in done}
            assert len(rows) - before <= 3  # at most one new point each: history is kept
            assert refresh_quotes(engine, {}, {"twelvedata"}, today) == ()
            assert refresh_quotes(engine, {"twelvedata": quoting}, {"eodhd"}, today) == ()

    def test_a_source_without_quotes_or_with_failures_changes_nothing(
        self, tmp_path: Path, source: FakeSource
    ) -> None:
        from datetime import UTC, datetime

        from myportfolio.providers.base import ProviderError, QuotaExceededError
        from myportfolio.services.market_refresh import refresh_quotes

        class Failing(Quoting):
            def latest_price(self, symbol: str) -> Decimal:
                raise QuotaExceededError("limit") if symbol == "AAA" else ProviderError("x")

        statement(tmp_path)
        with make(tmp_path) as client:
            post(client, "/import/run")
            post(client, "/import/prices")
            engine, today = client.app.state.db, datetime.now(UTC).date()
            assert refresh_quotes(engine, {"twelvedata": Failing()}, {"twelvedata"}, today) == ()
            assert refresh_quotes(engine, {"twelvedata": FakeSource()}, {"twelvedata"}, today) == ()


class TestBackgroundJob:
    def test_it_starts_only_in_real_mode_with_the_switch_on(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import asyncio

        from myportfolio.web import auto_refresh_job

        started: list[object] = []

        async def idle(*args: object, **kwargs: object) -> None:
            started.append(args)
            await asyncio.sleep(3600)

        monkeypatch.setattr(auto_refresh_job.auto_refresh, "run", idle)
        for name, settings, expected in (
            ("real", Settings(data_dir=tmp_path / "a", version="t", auto_refresh=True), True),
            ("off", Settings(data_dir=tmp_path / "b", version="t", auto_refresh=False), False),
            (
                "demo",
                Settings(data_dir=tmp_path / "c", version="t", demo_mode=True, auto_refresh=True),
                False,
            ),
        ):
            with TestClient(create_app(settings)):
                pass
            assert bool(started) is expected, name
            started.clear()

    def test_its_jobs_use_the_configured_sources_and_reload_the_data(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import asyncio

        from myportfolio.web import auto_refresh_job

        captured: dict[str, object] = {}

        async def capture(engine, providers, full, quotes, minutes, **kwargs):  # type: ignore[no-untyped-def]
            captured.update(providers=providers, full=full, quotes=quotes, minutes=minutes)
            await asyncio.sleep(3600)

        monkeypatch.setattr(auto_refresh_job.auto_refresh, "run", capture)
        fake = Quoting()
        monkeypatch.setattr(auto_refresh_job, "build_sources", lambda s, h: {"twelvedata": fake})
        monkeypatch.setattr(auto_refresh_job, "build_fx_source", lambda h: FlatFx())
        statement(tmp_path)
        settings = Settings(data_dir=tmp_path, version="t", auto_refresh=True, refresh_minutes=30)
        with TestClient(create_app(settings), follow_redirects=False) as client:
            post(client, "/import/run")
            assert captured["minutes"] == 30
            assert captured["providers"]() == frozenset({"twelvedata"})  # type: ignore[operator]
            assert captured["full"]() is True  # type: ignore[operator]
            assert hasattr(client.app.state, "portfolio") is not False
            captured["quotes"](frozenset({"twelvedata"}))  # type: ignore[operator]
            assert any(call.startswith("quote:") for call in fake.calls)
            assert "AAA.US" in client.get("/").text


class FlatFx:
    def rates(self, currency: str, start: date, end: date) -> dict[date, Decimal]:
        return {start + timedelta(days=i): D(4) for i in range((end - start).days + 1)}


def test_the_import_screen_says_whether_prices_refresh_by_themselves(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        assert "Automatyczne odświeżanie jest wyłączone" in client.get("/import").text
    on = Settings(data_dir=tmp_path / "x", version="t", demo_mode=False, auto_refresh=True)
    with TestClient(create_app(on)) as client:
        html = client.get("/import").text
    assert "co 60 min (USA) i co 120 min (Europa)" in html


def test_an_import_confirms_london_quotations_when_yahoo_is_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[Path] = []
    monkeypatch.setattr(
        "myportfolio.web.import_screen.confirm_listings",
        lambda engine, quotes, fx, statements, today: asked.append(statements),
    )
    settings = Settings(data_dir=tmp_path, version="test", demo_mode=False, yahoo_history=True)
    with TestClient(create_app(settings), follow_redirects=False) as client:
        assert post(client, "/import/run") == 303
    assert asked == [tmp_path / "imports"]
