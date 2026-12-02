from pathlib import Path

from fastapi.testclient import TestClient
from httpx import Response

from myportfolio.config import Settings
from myportfolio.main import create_app


def make(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path, version="test", demo_mode=True, demo_latency_ms=0)
    return TestClient(create_app(settings), follow_redirects=False)


def post(
    client: TestClient,
    symbol: str,
    sleeve: str,
    provider_symbol: str,
    origin: str | None = None,
) -> Response:
    headers = {"content-type": "application/x-www-form-urlencoded"}
    if origin:
        headers["origin"] = origin
    return client.post(
        f"/instruments/{symbol}",
        content=f"sleeve={sleeve}&provider_symbol={provider_symbol}",
        headers=headers,
    )


def sleeve_of(client: TestClient, symbol: str) -> str:
    return client.app.state.portfolio.instruments[symbol].sleeve.value  # type: ignore[attr-defined,no-any-return]


def test_moving_a_stock_to_core_updates_the_whole_app(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        before = client.get("/sleeves?sleeve=core").text
        assert sleeve_of(client, "AAPL") == "satellite"
        response = post(client, "AAPL", "core", "AAPL")
        assert response.status_code == 303
        assert response.headers["location"] == "/instruments?saved=AAPL"
        assert sleeve_of(client, "AAPL") == "core"
        assert client.get("/sleeves?sleeve=core").text != before
        page = client.get(response.headers["location"]).text
        assert "Zapisano zmiany dla AAPL" in page


def test_the_choice_survives_a_restart(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        post(client, "AAPL", "core", "AAPL.US")
    with make(tmp_path) as client:
        assert sleeve_of(client, "AAPL") == "core"
        assert 'value="AAPL.US"' in client.get("/instruments").text


def test_futures_cannot_leave_contracts_and_stocks_cannot_join_them(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        wrong_future = post(client, "FPKOZ26", "core", "FPKOZ26")
        assert wrong_future.status_code == 422
        assert "Kontrakty należą do portfela Kontrakty" in wrong_future.text
        assert post(client, "AAPL", "contracts", "AAPL").status_code == 422
        assert sleeve_of(client, "FPKOZ26") == "contracts"
        assert sleeve_of(client, "AAPL") == "satellite"
        assert post(client, "FPKOZ26", "contracts", "NEW.SYMBOL").status_code == 303


def test_invalid_input_is_rejected_with_a_message(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        assert "Nieznany portfel" in post(client, "AAPL", "moon", "AAPL").text
        assert post(client, "AAPL", "core", "%20%20").status_code == 422
        assert post(client, "AAPL", "core", "x" * 65).status_code == 422
        assert post(client, "AAPL", "core", "bad%00symbol").status_code == 422
        assert sleeve_of(client, "AAPL") == "satellite"


def test_unknown_instrument_is_404(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        assert post(client, "NOPE", "core", "NOPE").status_code == 404


def test_cross_site_posts_are_refused(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        evil = post(client, "AAPL", "core", "AAPL", origin="http://evil.example")
        assert evil.status_code == 403
        assert sleeve_of(client, "AAPL") == "satellite"
        same = post(client, "AAPL", "core", "AAPL", origin="http://testserver")
        assert same.status_code == 303


def test_without_demo_data_there_is_nothing_to_edit(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, version="test", demo_mode=False)
    with TestClient(create_app(settings), follow_redirects=False) as client:
        assert post(client, "AAPL", "core", "AAPL").status_code == 404


def test_futures_rows_have_a_fixed_portfolio_in_the_form(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        html = client.get("/instruments").text
        assert 'name="sleeve" value="contracts" form="f-FPKOZ26"' in html
        assert 'form="f-AAPL" aria-label="Portfel dla AAPL"' in html
