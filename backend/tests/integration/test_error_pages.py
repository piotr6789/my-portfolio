from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from myportfolio.config import Settings
from myportfolio.db.market import set_market_meta
from myportfolio.db.session import session_scope
from myportfolio.main import create_app
from myportfolio.services.freshness import ErrorKind

HTML = {"accept": "text/html"}


def real_client(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path, version="test", demo_mode=False)
    return TestClient(create_app(settings), raise_server_exceptions=False)


def test_unknown_page_is_a_friendly_polish_page(client: TestClient) -> None:
    response = client.get("/nope", headers=HTML)
    assert response.status_code == 404
    assert "Nie znaleziono strony" in response.text
    assert 'href="/"' in response.text


def test_missing_position_keeps_its_own_message(client: TestClient) -> None:
    response = client.get("/positions/x/y", headers=HTML)
    assert response.status_code == 404
    assert "Nie ma takiej pozycji" in response.text


def test_bad_query_is_a_friendly_page_not_json(client: TestClient) -> None:
    response = client.get("/?period=9Y", headers=HTML)
    assert response.status_code == 422
    assert "Nieprawidłowe zapytanie" in response.text


def test_api_and_probes_keep_json_errors(client: TestClient) -> None:
    response = client.get("/api/nope", headers=HTML)
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_unexpected_error_does_not_leak_details(tmp_path: Path) -> None:
    client = real_client(tmp_path)

    @client.app.get("/boom")  # type: ignore[attr-defined]
    async def boom() -> None:
        raise RuntimeError("secret internals")

    response = client.get("/boom", headers=HTML)
    assert response.status_code == 500
    assert "Coś poszło nie tak" in response.text
    assert "secret internals" not in response.text
    assert client.get("/boom").text == "Internal Server Error"


def test_demo_mode_has_no_freshness_notice(demo_client: TestClient) -> None:
    assert "data-notice" not in demo_client.get("/").text


def test_real_mode_without_prices_shows_no_notice(tmp_path: Path) -> None:
    html = real_client(tmp_path).get("/").text
    assert "data-notice" not in html


def test_stale_prices_are_flagged_on_every_page(tmp_path: Path) -> None:
    client = real_client(tmp_path)
    old = (datetime.now(UTC) - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with session_scope(client.app.state.db) as session:  # type: ignore[attr-defined]
        set_market_meta(session, datetime.now(UTC).date(), "n", old)
    for path in ("/", "/settings"):
        html = client.get(path).text
        assert "data-notice--stale" in html
        assert "starsze niż doba" in html


def test_a_failed_refresh_explains_the_reason(tmp_path: Path) -> None:
    client = real_client(tmp_path)
    client.app.state.refresh_health.failed(ErrorKind.QUOTA, datetime.now(UTC))  # type: ignore[attr-defined]
    html = client.get("/settings").text
    assert "data-notice--problem" in html
    assert "limit" in html


def test_fresh_prices_show_their_time_on_the_dashboard(tmp_path: Path) -> None:
    client = real_client(tmp_path)
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with session_scope(client.app.state.db) as session:  # type: ignore[attr-defined]
        set_market_meta(session, datetime.now(UTC).date(), "n", stamp)
    html = client.get("/").text
    assert "Ceny: dziś" in html
    assert "data-notice" not in html
