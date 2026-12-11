import re
from dataclasses import replace
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from myportfolio.domain.money import Currency, Money
from myportfolio.domain.portfolio import Sleeve
from myportfolio.services.dashboard import build_dashboard_data
from myportfolio.services.holdings import build_sleeve_page
from myportfolio.web.formatting import format_money
from myportfolio.web.sleeves_view import build_sleeve_screen, parse_sleeve, sleeve_tabs


def page_for(client: TestClient, sleeve: Sleeve):  # type: ignore[no-untyped-def]
    return build_sleeve_page(client.app.state.portfolio, sleeve)  # type: ignore[attr-defined]


def pln(amount: Decimal) -> str:
    return format_money(Money(amount, Currency.PLN))


class TestCore:
    def test_tabs_select_the_requested_sleeve(self, demo_client: TestClient) -> None:
        html = demo_client.get("/sleeves").text
        assert html.count('href="/sleeves?sleeve=') == 4
        assert re.search(r'href="/sleeves\?sleeve=core" aria-current="page">Core<', html)
        satellite = demo_client.get("/sleeves", params={"sleeve": "satellite"}).text
        assert re.search(
            r'href="/sleeves\?sleeve=satellite" aria-current="page">Satellite<', satellite
        )

    def test_the_table_lists_every_position_with_values_from_the_engine(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/sleeves").text
        page = page_for(demo_client, Sleeve.CORE)
        tickers = re.findall(r'<div class="row-ticker"><a[^>]*>(\w+)</a></div>', html)
        assert tickers == [h.symbol for h in page.holdings]
        assert pln(page.holdings[0].value_pln) in html
        assert pln(page.value_pln) in html

    def test_the_result_split_is_explained_and_shown(self, demo_client: TestClient) -> None:
        html = demo_client.get("/sleeves").text
        for label in ("Cena papieru", "Kurs walutowy", "Opłaty"):
            assert label in html
        assert "Wynik rozbity na zmianę ceny" in html

    def test_signed_figures_use_a_sign_and_color(self, demo_client: TestClient) -> None:
        html = demo_client.get("/sleeves").text
        assert "text-gain" in html
        assert re.search("text-loss[^>]*>\N{MINUS SIGN}", html)  # a loss carries the minus sign

    def test_the_table_is_a_keyboard_reachable_scroll_region(self, demo_client: TestClient) -> None:
        html = demo_client.get("/sleeves").text
        assert 'class="table-scroll" tabindex="0" role="region"' in html
        assert 'aria-label="Skład portfela Core: ' in html


class TestContracts:
    def test_futures_have_their_own_columns_and_exposure(self, demo_client: TestClient) -> None:
        html = demo_client.get("/sleeves", params={"sleeve": "contracts"}).text
        for column in ("Kontrakt", "Mnożnik", "Ekspozycja", "Depozyt"):
            assert column in html
        assert "Cena papieru" not in html  # no instrument/FX split without a cost basis
        assert len(re.findall(r'<div class="row-ticker"><a[^>]*>F\w+Z26</a></div>', html)) == 8
        page = page_for(demo_client, Sleeve.CONTRACTS)
        assert pln(page.exposure_pln) in html
        assert pln(page.margin_pln) in html

    def test_a_missing_return_is_a_dash(self, demo_client: TestClient) -> None:
        html = demo_client.get("/sleeves", params={"sleeve": "contracts"}).text
        assert 'title="Brak danych za ten okres">—</span>' in html


class TestEdgeCases:
    def test_an_unknown_sleeve_is_a_404(self, demo_client: TestClient) -> None:
        assert demo_client.get("/sleeves", params={"sleeve": "moon"}).status_code == 404

    def test_without_data_the_page_explains_what_to_do(self, client: TestClient) -> None:
        html = client.get("/sleeves").text
        assert "Brak danych do wyświetlenia" in html
        assert 'class="tabs"' not in html

    def test_sleeves_is_the_active_navigation_item(self, demo_client: TestClient) -> None:
        assert demo_client.get("/sleeves").text.count('aria-current="page"') == 3  # 2 nav + tab


class TestViewModel:
    def test_tabs_follow_the_dashboard_sleeves(self) -> None:
        assert [t.name for t in sleeve_tabs()] == ["Core", "Satellite", "Crypto", "Kontrakty"]
        assert [t.key for t in sleeve_tabs()] == ["core", "satellite", "crypto", "contracts"]

    def test_parse_accepts_keys_and_rejects_the_rest(self) -> None:
        assert parse_sleeve("contracts") is Sleeve.CONTRACTS
        with pytest.raises(KeyError):
            parse_sleeve("nope")

    def test_the_donut_has_a_segment_for_every_company(self, demo_client: TestClient) -> None:
        page = page_for(demo_client, Sleeve.SATELLITE)
        screen = build_sleeve_screen(page)
        assert set(screen.donut_labels) == {h.symbol for h in page.holdings}
        names = {h.symbol: h.name for h in page.holdings}
        assert [t.name for t in screen.donut_tips] == [names[s] for s in screen.donut_labels]
        assert (
            len(screen.donut_labels) == len(set(screen.donut_labels)) == len(screen.donut.segments)
        )
        assert screen.weight == page.weight * 100

    def test_fees_are_shown_as_a_negative_amount(self, demo_client: TestClient) -> None:
        screen = build_sleeve_screen(page_for(demo_client, Sleeve.CORE))
        assert screen.fees.amount < 0
        assert screen.unrealized.amount == (
            screen.instrument.amount + screen.fx.amount + screen.fees.amount
        )


def test_a_sleeve_with_nothing_held_says_so_instead_of_showing_a_futures_table(
    demo_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = replace(page_for(demo_client, Sleeve.CORE), holdings=(), futures=())
    monkeypatch.setattr("myportfolio.web.routes.build_sleeve_page", lambda *_: empty)
    html = demo_client.get("/sleeves", params={"sleeve": "core"}).text
    assert "brak otwartych pozycji" in html
    assert "<table" not in html


@pytest.mark.parametrize("sleeve", ["core", "satellite"])
def test_the_since_the_start_figure_matches_the_dashboard(
    demo_client: TestClient, sleeve: str
) -> None:
    context = demo_client.app.state.portfolio  # type: ignore[attr-defined]
    card = next(s for s in build_dashboard_data(context, "1M").sleeves if s.sleeve.value == sleeve)
    page = page_for(demo_client, Sleeve(sleeve))
    assert page.lifetime_pl_pln == card.lifetime_pl_pln
    assert page.lifetime_return_pct == card.lifetime_return_pct
    html = demo_client.get("/sleeves", params={"sleeve": sleeve}).text
    assert "obecne pozycje, od zakupu" in html
    assert "od początku portfela, ze sprzedanymi i dywidendami" in html
