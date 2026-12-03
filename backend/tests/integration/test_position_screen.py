import json
import re
from decimal import Decimal

from fastapi.testclient import TestClient

from myportfolio.domain.money import Currency, Money
from myportfolio.services.position import build_position_detail
from myportfolio.web.formatting import format_money


def detail(client: TestClient, account: str, symbol: str):  # type: ignore[no-untyped-def]
    return build_position_detail(client.app.state.portfolio, account, symbol)  # type: ignore[attr-defined]


def pln(amount: Decimal) -> str:
    return format_money(Money(amount, Currency.PLN))


class TestSpotPosition:
    def test_header_summary_and_back_link(self, demo_client: TestClient) -> None:
        html = demo_client.get("/positions/usd/AAPL").text
        d = detail(demo_client, "usd", "AAPL")
        assert "<title>AAPL · Apple · MyPortfolio</title>" in html
        assert 'href="/sleeves?sleeve=satellite"' in html
        assert "Konto USD" in html
        assert pln(d.value_pln) in html
        assert pln(d.cost_pln) in html
        for label in ("Cena papieru", "Kurs walutowy", "Opłaty", "Śr. koszt"):
            assert label in html

    def test_it_shows_lots_trades_realized_results_and_dividends(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/positions/usd/AAPL").text
        for heading in ("Partie", "Transakcje", "Zrealizowane wyniki", "Dywidendy"):
            assert f">{heading}" in html
        assert "FIFO" in html
        assert html.count(">Kupno<") == 2
        assert html.count(">Sprzedaż<") == 1

    def test_sections_without_content_are_left_out(self, demo_client: TestClient) -> None:
        html = demo_client.get("/positions/usd/SPY").text  # two buys, no sale, no dividends
        assert ">Partie" in html
        assert ">Zrealizowane wyniki" not in html
        assert ">Dywidendy" not in html

    def test_the_price_chart_describes_itself_and_ends_at_the_current_price(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/positions/usd/AAPL").text
        assert 'aria-label="Kurs AAPL w walucie USD"' in html
        raw = re.search(r"data-series='([^']+)'", html)
        assert raw is not None
        series = json.loads(raw.group(1).replace("&#34;", '"'))
        assert series[-1]["label"] == "27.11.2026"
        d = detail(demo_client, "usd", "AAPL")
        assert series[-1]["value"] == format_money(Money(d.price, d.currency))

    def test_tables_are_keyboard_reachable_regions(self, demo_client: TestClient) -> None:
        html = demo_client.get("/positions/usd/AAPL").text
        assert html.count('class="table-scroll" tabindex="0" role="region"') == 4

    def test_london_prices_are_shown_in_pounds(self, demo_client: TestClient) -> None:
        html = demo_client.get("/positions/pln/SHEL").text
        d = detail(demo_client, "pln", "SHEL")
        assert format_money(Money(d.price, Currency.GBP)) in html
        assert "GBP" in html


class TestFuture:
    def test_a_future_shows_exposure_margin_and_no_equity_only_sections(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/positions/futures/FPKOZ26").text
        for label in ("Kontrakt", "Ekspozycja", "Depozyt (szac.)", "Niezrealizowany wynik"):
            assert label in html
        assert "Cena papieru" not in html
        assert ">Dywidendy" not in html
        assert ">Otwarcie<" in html
        assert 'href="/sleeves?sleeve=contracts"' in html


class TestNotFound:
    def test_unknown_or_unheld_positions_are_a_404(self, demo_client: TestClient) -> None:
        assert demo_client.get("/positions/usd/NOPE").status_code == 404
        assert demo_client.get("/positions/nope/AAPL").status_code == 404
        assert demo_client.get("/positions/pln/AAPL").status_code == 404

    def test_without_data_there_is_nothing_to_show(self, client: TestClient) -> None:
        assert client.get("/positions/usd/AAPL").status_code == 404


class TestLinks:
    def test_dashboard_rows_link_to_the_position(self, demo_client: TestClient) -> None:
        html = demo_client.get("/").text
        assert '<a class="row row--link" href="/positions/usd/SPY">' in html
        assert html.count('class="row row--link"') == 45

    def test_the_sleeves_table_links_every_instrument(self, demo_client: TestClient) -> None:
        html = demo_client.get("/sleeves", params={"sleeve": "satellite"}).text
        assert re.search(r'<a href="/positions/usd/AAPL">AAPL</a>', html)

    def test_the_sleeves_item_stays_active_on_a_position_page(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/positions/usd/AAPL").text
        assert re.search(r'href="/sleeves" aria-current="page"', html)
