"""The phone screen: an empty shell plus a partial with the figures."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myportfolio.domain.money import Currency, Money
from myportfolio.services.dashboard import build_dashboard_data
from myportfolio.web.formatting import format_money

STATIC = Path(__file__).parents[3] / "frontend" / "static"


def test_the_shell_holds_no_figures_and_no_navigation(demo_client: TestClient) -> None:
    html = demo_client.get("/m").text
    total = build_dashboard_data(demo_client.app.state.portfolio, "1M").total_pln  # type: ignore[attr-defined]
    assert format_money(Money(total, Currency.PLN)) not in html
    assert 'id="m-body"' in html
    assert "js/mobile.js" in html
    assert "htmx" not in html
    assert 'class="tabbar"' not in html
    assert html.count("<h1") == 1


def test_the_shell_is_light_enough_to_open_at_once(demo_client: TestClient) -> None:
    import gzip

    assert len(gzip.compress(demo_client.get("/m").content)) < 2 * 1024


def test_the_partial_shows_value_sleeves_and_holdings(demo_client: TestClient) -> None:
    html = demo_client.get("/partials/mobile", params={"period": "1M"}).text
    total = build_dashboard_data(demo_client.app.state.portfolio, "1M").total_pln  # type: ignore[attr-defined]
    assert format_money(Money(total, Currency.PLN)) in html
    assert "<html" not in html
    for sleeve in ("Core", "Satellite", "Crypto", "Kontrakty"):
        assert f"<strong>{sleeve}</strong>" in html
    assert html.count('class="row-result"') == 45
    assert "Zysk lub strata: ostatni miesiąc" in html
    assert 'data-period="3M"' in html
    assert re.search(r'aria-pressed="true">1M<', html)


@pytest.mark.parametrize("period", ["1D", "1W", "1M", "3M", "1Y", "YTD", "ALL"])
def test_every_period_can_be_shown(demo_client: TestClient, period: str) -> None:
    assert demo_client.get("/partials/mobile", params={"period": period}).status_code == 200


def test_an_invalid_period_is_rejected(demo_client: TestClient) -> None:
    assert demo_client.get("/partials/mobile", params={"period": "x"}).status_code == 422


def test_without_data_the_partial_explains_what_to_do(client: TestClient) -> None:
    assert "Brak danych do wyświetlenia" in client.get("/partials/mobile").text


def test_the_phone_script_remembers_the_last_figures_per_period() -> None:
    source = (STATIC / "js" / "mobile.js").read_text(encoding="utf-8")
    assert 'write("snap:" + choice, html)' in source
    assert "/partials/mobile?period=" in source
