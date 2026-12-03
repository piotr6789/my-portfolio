import re
from pathlib import Path

from fastapi.testclient import TestClient
from httpx import Response

from myportfolio.config import Settings
from myportfolio.db.bootstrap import FINGERPRINT_KEY, load_instrument_sleeves, seed_demo
from myportfolio.db.models import MetaRow
from myportfolio.db.session import session_scope
from myportfolio.demo.ledger import build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot
from myportfolio.demo.universe import CRYPTO_ETFS, CRYPTO_STOCKS
from myportfolio.domain.portfolio import Sleeve
from myportfolio.main import create_app

CRYPTO = {spec.symbol for spec in CRYPTO_STOCKS + CRYPTO_ETFS}


def make(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path, version="test", demo_mode=True, demo_latency_ms=0)
    return TestClient(create_app(settings), follow_redirects=False)


def post(client: TestClient, symbol: str, body: str) -> Response:
    return client.post(
        f"/instruments/{symbol}",
        content=body,
        headers={"content-type": "application/x-www-form-urlencoded"},
    )


def tickers(html: str) -> set[str]:
    return set(re.findall(r'<div class="row-ticker">(?:<a [^>]*>)?(\w+)(?:</a>)?</div>', html))


def sleeve_of(client: TestClient, symbol: str) -> Sleeve:
    return client.app.state.portfolio.instruments[symbol].sleeve  # type: ignore[attr-defined,no-any-return]


class TestDefaults:
    def test_the_demo_crypto_listings_start_in_the_crypto_sleeve(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            assert {s for s in CRYPTO if sleeve_of(client, s) is Sleeve.CRYPTO} == CRYPTO
            assert len(CRYPTO) == 8
            assert sleeve_of(client, "AAPL") is Sleeve.SATELLITE
            assert sleeve_of(client, "SPY") is Sleeve.CORE

    def test_the_crypto_page_holds_exactly_those_positions(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            crypto = tickers(client.get("/sleeves?sleeve=crypto").text)
            assert crypto == CRYPTO
            assert not crypto & tickers(client.get("/sleeves?sleeve=core").text)
            assert not crypto & tickers(client.get("/sleeves?sleeve=satellite").text)

    def test_the_dashboard_shows_a_crypto_card_between_satellite_and_contracts(
        self, tmp_path: Path
    ) -> None:
        with make(tmp_path) as client:
            html = client.get("/").text
            names = re.findall(r'<a class="card sleeve" href="/sleeves" aria-label="(\w+):', html)
            assert names == ["Core", "Satellite", "Crypto", "Kontrakty"]

    def test_the_sleeves_still_partition_the_portfolio(self, tmp_path: Path) -> None:
        from myportfolio.services.dashboard import build_dashboard_data

        with make(tmp_path) as client:
            data = build_dashboard_data(client.app.state.portfolio, "1M")  # type: ignore[attr-defined]
            assert (
                sum((s.value_pln for s in data.sleeves), start=data.cash_pln * 0)
                == data.total_pln - data.cash_pln
            )
            crypto = data.sleeves[2]
            assert crypto.sleeve is Sleeve.CRYPTO
            assert crypto.value_pln > 0

    def test_a_crypto_position_links_back_to_the_crypto_page(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            html = client.get("/positions/usd/MSTR").text
            assert 'href="/sleeves?sleeve=crypto"' in html


class TestTheMarker:
    def test_crypto_rows_are_ticked_and_others_are_not(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            html = client.get("/instruments").text
            assert 'name="crypto" value="1" form="f-MSTR" checked' in html
            assert 'name="crypto" value="1" form="f-AAPL"' in html
            assert 'form="f-AAPL" checked' not in html
            assert 'name="crypto" value="1" form="f-FPKOZ26"' not in html  # futures: no marker

    def test_ticking_moves_a_stock_to_crypto_and_everything_follows(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            assert (
                post(client, "AAPL", "sleeve=satellite&provider_symbol=AAPL&crypto=1").status_code
                == 303
            )
            assert sleeve_of(client, "AAPL") is Sleeve.CRYPTO
            assert "AAPL" in tickers(client.get("/sleeves?sleeve=crypto").text)
            assert "AAPL" not in tickers(client.get("/sleeves?sleeve=satellite").text)
            assert 'form="f-AAPL" checked' in client.get("/instruments").text

    def test_unticking_returns_to_the_sleeve_chosen_in_the_select(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            assert post(client, "MSTR", "sleeve=satellite&provider_symbol=MSTR").status_code == 303
            assert sleeve_of(client, "MSTR") is Sleeve.SATELLITE
            assert post(client, "IBIT", "sleeve=core&provider_symbol=IBIT").status_code == 303
            assert sleeve_of(client, "IBIT") is Sleeve.CORE

    def test_the_select_shows_the_kind_default_for_a_crypto_row(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            html = client.get("/instruments").text
            row = html.split('id="f-MSTR"')[0].rsplit("<tr>", 1)[1]
            assert '<option value="satellite" selected>' in row  # a stock
            etf = html.split('id="f-IBIT"')[0].rsplit("<tr>", 1)[1]
            assert '<option value="core" selected>' in etf  # an ETF

    def test_a_future_can_never_be_crypto_and_nothing_changes(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            response = post(client, "FPKOZ26", "sleeve=contracts&provider_symbol=X&crypto=1")
            assert response.status_code == 422
            assert sleeve_of(client, "FPKOZ26") is Sleeve.CONTRACTS

    def test_the_choice_survives_a_restart(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            post(client, "AAPL", "sleeve=satellite&provider_symbol=AAPL&crypto=1")
            post(client, "MSTR", "sleeve=satellite&provider_symbol=MSTR")
        with make(tmp_path) as client:
            assert sleeve_of(client, "AAPL") is Sleeve.CRYPTO
            assert sleeve_of(client, "MSTR") is Sleeve.SATELLITE

    def test_a_refresh_of_the_market_data_keeps_the_owners_choice(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            post(client, "MSTR", "sleeve=satellite&provider_symbol=MSTR")
            engine = client.app.state.db  # type: ignore[attr-defined]
            with session_scope(engine) as session:
                session.merge(MetaRow(key=FINGERPRINT_KEY, value="stale"))
            assert seed_demo(engine, build_demo_ledger(load_snapshot())) is True
            sleeves = load_instrument_sleeves(engine)
            assert sleeves["MSTR"] is Sleeve.SATELLITE
            assert sleeves["COIN"] is Sleeve.CRYPTO  # untouched ones keep the seeded hint


class TestTargets:
    def test_the_crypto_target_is_part_of_the_split(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            form = client.get("/settings").text
            assert 'name="crypto"' in form
            body = "core=55&satellite=30&crypto=15"
            ok = client.post("/settings/targets", content=body, headers=HEADERS)
            assert ok.status_code == 303
            html = client.get("/").text
            assert html.count('class="target-line muted"') == 3
            assert "Cel 15,0%" in html

    def test_a_split_without_crypto_counts_it_as_zero(self, tmp_path: Path) -> None:
        with make(tmp_path) as client:
            assert (
                client.post(
                    "/settings/targets", content="core=60&satellite=40&crypto=", headers=HEADERS
                ).status_code
                == 303
            )
            assert client.app.state.portfolio.targets[Sleeve.CRYPTO] == 0  # type: ignore[attr-defined]
            assert "Cel 0,0%" in client.get("/").text


HEADERS = {"content-type": "application/x-www-form-urlencoded"}
