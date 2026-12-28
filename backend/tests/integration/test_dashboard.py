import json
import re
import time
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myportfolio.config import Settings
from myportfolio.domain.money import Currency, Money
from myportfolio.main import create_app
from myportfolio.services.dashboard import build_dashboard_data, build_holdings_data
from myportfolio.web.dashboard_view import build_dashboard_view, build_holdings_view
from myportfolio.web.formatting import format_money, format_signed_money


def engine_total(client: TestClient, period: str = "1M") -> Decimal:
    """The total the page must show, computed straight from the engine."""
    return build_dashboard_data(client.app.state.portfolio, period).total_pln  # type: ignore[attr-defined, no-any-return]


def total_text(client: TestClient, period: str = "1M") -> str:
    return format_money(Money(engine_total(client, period), Currency.PLN))


def test_dashboard_renders_the_main_sections(demo_client: TestClient) -> None:
    html = demo_client.get("/").text
    assert html.count("<h1>") == 1
    for heading in ("Struktura portfela", "Pozycje", "Dywidendy, ostatnie 12 miesięcy", "Konta"):
        assert heading in html
    for sleeve in ("Core", "Satellite", "Kontrakty"):
        assert f"<h3>{sleeve}</h3>" in html


def test_the_headline_value_is_computed_by_the_engine(demo_client: TestClient) -> None:
    html = demo_client.get("/").text
    assert total_text(demo_client) in html
    assert "Stan na 27.11.2026" in html


def test_default_period_is_one_month_and_query_selects_another(demo_client: TestClient) -> None:
    default = demo_client.get("/").text
    year = demo_client.get("/", params={"period": "1Y"}).text
    assert re.search(r'aria-pressed="true"[^>]*>1M<', default)
    assert re.search(r'aria-pressed="true"[^>]*>1Y<', year)
    assert "ostatni rok" in year


def test_the_period_changes_the_change_but_not_the_total(demo_client: TestClient) -> None:
    week = demo_client.get("/", params={"period": "1W"}).text
    year = demo_client.get("/", params={"period": "1Y"}).text
    assert total_text(demo_client) in week
    assert total_text(demo_client) in year
    assert re.search(r"ostatni tydzień", week)
    assert week != year


@pytest.mark.parametrize(
    ("period", "button", "label"),
    [("YTD", "YTD", "od początku roku"), ("ALL", "Całość", "od pierwszego zakupu")],
)
def test_year_to_date_and_the_whole_period_can_be_chosen(
    demo_client: TestClient, period: str, button: str, label: str
) -> None:
    html = demo_client.get("/", params={"period": period}).text
    assert re.search(rf'aria-pressed="true"[^>]*>{button}<', html)
    assert label in html
    assert demo_client.get("/partials/dashboard", params={"period": period}).status_code == 200


def test_invalid_period_is_rejected(demo_client: TestClient) -> None:
    assert demo_client.get("/", params={"period": "5Y"}).status_code == 422
    assert demo_client.get("/partials/dashboard", params={"period": "x"}).status_code == 422


def test_partial_returns_only_the_dashboard_body(demo_client: TestClient) -> None:
    response = demo_client.get("/partials/dashboard", params={"period": "1W"})
    assert response.status_code == 200
    assert "<html" not in response.text
    assert total_text(demo_client, "1W") in response.text
    assert "ostatni tydzień" in response.text


def test_period_buttons_use_htmx_with_url_push_and_request_cancelling(
    demo_client: TestClient,
) -> None:
    html = demo_client.get("/").text
    assert 'hx-get="/partials/dashboard?period=3M"' in html
    assert 'data-address="/?period=3M"' in html
    assert 'hx-target="#hero-content"' in html
    assert 'hx-sync="#hero-content:replace"' in html
    assert 'hx-indicator="#hero"' in html


def test_a_period_switch_replaces_only_the_value_card(demo_client: TestClient) -> None:
    html = demo_client.get("/partials/dashboard", params={"period": "1W"}).text
    assert 'aria-label="Wartość portfela"' in html
    for elsewhere in ("Struktura portfela", "h-holdings", "h-accounts"):
        assert elsewhere not in html


def test_loading_state_shares_the_grid_cell_with_the_content(demo_client: TestClient) -> None:
    html = demo_client.get("/").text
    assert re.search(r'id="hero" class="stateful"', html)
    assert 'class="state-content"' in html
    assert 'class="state-skeleton" aria-hidden="true"' in html
    assert html.count('class="skeleton') > 10


def test_charts_describe_themselves_for_screen_readers(demo_client: TestClient) -> None:
    html = demo_client.get("/").text
    assert 'aria-label="Wartość portfela, ostatni miesiąc"' in html
    assert re.search(r'aria-label="Struktura portfela: \w+ \d+%', html)


def test_the_donut_shows_every_company_and_cash(demo_client: TestClient) -> None:
    html = demo_client.get("/").text
    data = build_dashboard_data(demo_client.app.state.portfolio, "1M")  # type: ignore[attr-defined]
    spot = [h for h in data.holdings if h.kind != "future" and h.value_pln > 0]
    assert html.count('class="donut-seg"') == len(spot) + 1
    assert "INNE" not in html
    assert ">GOT<" in html
    assert html.count('class="donut-chip"') == len(spot) + 1


def test_a_donut_slice_tells_the_full_name_and_the_result(demo_client: TestClient) -> None:
    html = demo_client.get("/").text
    data = build_dashboard_data(demo_client.app.state.portfolio, "1M")  # type: ignore[attr-defined]
    holding = next(h for h in data.holdings if h.kind != "future")
    view = build_dashboard_view(data)
    tip = view.donut_tips[0]
    assert tip.name == holding.name
    assert tip.result.endswith("%)")
    assert tip.sign == ("gain" if holding.pl_pln > 0 else "loss")
    # the segment and its badge both carry it
    assert html.count(f'data-result="{tip.result}"') == 2
    assert 'data-name="Gotówka"' in html


def test_an_instrument_held_in_two_accounts_is_one_holding(demo_client: TestClient) -> None:
    data = build_dashboard_data(demo_client.app.state.portfolio, "1M")  # type: ignore[attr-defined]
    symbols = [h.symbol for h in data.holdings]
    assert len(symbols) == len(set(symbols)) == len({p.symbol for p in data.positions})
    assert sum(h.value_pln for h in data.holdings) == sum(p.value_pln for p in data.positions)


def test_a_holding_shows_the_units_held_summed_over_accounts(demo_client: TestClient) -> None:
    data = build_dashboard_data(demo_client.app.state.portfolio, "1M")  # type: ignore[attr-defined]
    assert all(h.quantity is not None and h.quantity > 0 for h in data.holdings)
    assert " szt.</span>" in demo_client.get("/partials/holdings").text


def test_hover_series_is_valid_json_ending_at_the_total(demo_client: TestClient) -> None:
    raw = re.search(r"data-series='([^']+)'", demo_client.get("/").text)
    assert raw is not None
    series = json.loads(raw.group(1).replace("&#34;", '"'))
    assert len(series) == 31  # one month, daily
    assert series[-1]["value"] == total_text(demo_client)
    assert series[0]["label"] == "28.10.2026"


def test_headline_value_has_a_count_up_hook_with_the_exact_final_text(
    demo_client: TestClient,
) -> None:
    html = demo_client.get("/").text
    match = re.search(r'data-countup="([\d.]+)"', html)
    assert match is not None
    assert Decimal(match.group(1)) == engine_total(demo_client)
    assert 'data-suffix="zł"' in html


def test_dashboard_is_the_active_navigation_item(demo_client: TestClient) -> None:
    assert demo_client.get("/").text.count('aria-current="page"') == 2


@pytest.mark.parametrize("path", ["/", "/sleeves", "/accounts", "/settings", "/import"])
def test_every_page_can_be_swapped_in_without_a_reload(demo_client: TestClient, path: str) -> None:
    html = demo_client.get(path).text
    assert 'id="page"' in html
    assert "js/nav.js" in html
    # styles are all there already, and each kind of page has a skeleton to show at once
    assert "css/dashboard.css" in html
    assert "css/screens.css" in html
    for name in ("dashboard", "sleeves", "accounts", "positions", "default"):
        assert f'<template data-skeleton="{name}">' in html


def test_partial_honours_the_configured_simulated_latency(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "d", version="test", demo_mode=True, demo_latency_ms=120
    )
    with TestClient(create_app(settings)) as client:
        started = time.perf_counter()
        assert client.get("/partials/dashboard").status_code == 200
        assert time.perf_counter() - started >= 0.12


def test_latency_must_not_be_negative(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="demo_latency_ms"):
        Settings(data_dir=tmp_path, demo_latency_ms=-1)


class TestPositions:
    def test_every_position_and_future_is_listed_in_a_scrollable_region(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/").text
        pattern = r'<div class="rows rows--scroll"([^>]*)>(.*?)</div>\s*</div>\s*</section>'
        region = re.search(pattern, html, re.S)
        assert region is not None
        attributes, body = region.groups()
        assert 'tabindex="0"' in attributes
        assert 'role="region"' in attributes
        assert "aria-label=" in attributes
        tickers = re.findall(r'<div class="row-ticker">(\w+)</div>', body)
        assert len(tickers) == len(set(tickers)) == 45
        assert sum(t.startswith("F") and t.endswith("Z26") for t in tickers) == 8

    def test_heading_shows_the_count_and_the_card_fills_its_grid_row(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/").text
        assert re.search(r'Pozycje <span class="muted">45</span>', html)
        assert 'class="card card--fill"' in html
        assert 'class="rows-fill"' in html

    def test_the_first_row_is_the_largest_position_from_the_engine(
        self, demo_client: TestClient
    ) -> None:
        data = build_dashboard_data(demo_client.app.state.portfolio, "1M")  # type: ignore[attr-defined]
        html = demo_client.get("/").text
        first = re.search(r'<div class="row-ticker">(\w+)</div>', html)
        assert first is not None
        assert first.group(1) == data.positions[0].symbol

    def test_scroll_list_has_a_height_cap_and_contains_overscroll(
        self, demo_client: TestClient
    ) -> None:
        css = demo_client.get("/static/css/components.css").text
        block = css[css.index(".rows--scroll {") :]
        assert "max-height: 27rem" in block
        assert "overscroll-behavior: contain" in block


class TestSleevesAndSections:
    def test_sleeves_explain_what_their_figure_means(self, demo_client: TestClient) -> None:
        html = demo_client.get("/", params={"period": "ALL"}).text
        assert html.count("zysk od początku portfela") == 3  # Core, Satellite and Crypto
        assert html.count("ekspozycja") == 1  # futures show their notional instead

    def test_a_period_switch_updates_the_sleeve_cards_too(self, demo_client: TestClient) -> None:
        assert demo_client.get("/").text.count("zysk: ostatni miesiąc") == 3
        html = demo_client.get("/partials/dashboard", params={"period": "1W"}).text
        assert 'id="sleeve-cards" hx-swap-oob="true"' in html
        assert html.count("zysk: ostatni tydzień") == 3

    def test_futures_without_a_cost_basis_show_a_dash_instead_of_a_return(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/").text
        assert 'class="pill pill--flat" title="Brak danych za ten okres">—</span>' in html

    def test_dividends_card_totals_the_last_twelve_months(self, demo_client: TestClient) -> None:
        data = build_dashboard_data(demo_client.app.state.portfolio, "1M")  # type: ignore[attr-defined]
        html = demo_client.get("/").text
        assert format_money(Money(data.dividends_net_12m_pln, Currency.PLN)) in html
        assert html.count('class="bar') >= 6

    def test_each_dividend_bar_tells_its_month_and_amount(self, demo_client: TestClient) -> None:
        for path in ("/", "/accounts?view=dividends"):
            html = demo_client.get(path).text
            tips = re.findall(r'data-tip="([^"]+)"', html)
            assert len(tips) == 12
            assert all(re.match(r"\w{3} 20\d\d: .*zł$", tip) for tip in tips)

    def test_accounts_card_lists_every_account(self, demo_client: TestClient) -> None:
        html = demo_client.get("/").text
        for name in ("IKE", "Konto PLN", "Konto EUR", "Konto USD", "Konto kontraktów"):
            assert name in html


class TestCachingAndEmptyState:
    def test_each_period_is_computed_once(self, demo_client: TestClient) -> None:
        demo_client.get("/", params={"period": "3M"})
        cache = demo_client.app.state.dashboard_cache  # type: ignore[attr-defined]
        assert set(cache) == {("3M", "PLN"), ("holdings:ALL", "PLN"), ("performance:1Y", "PLN")}
        first = cache[("3M", "PLN")]
        demo_client.get("/partials/dashboard", params={"period": "3M"})
        assert cache[("3M", "PLN")] is first

    def test_without_data_the_page_explains_what_to_do(self, client: TestClient) -> None:
        html = client.get("/").text
        assert "Brak danych do wyświetlenia" in html
        assert 'id="dashboard"' not in html
        assert "hx-get" not in html

    def test_the_partial_without_data_is_the_same_message(self, client: TestClient) -> None:
        response = client.get("/partials/dashboard")
        assert response.status_code == 200
        assert "Brak danych do wyświetlenia" in response.text
        assert "<html" not in response.text

    def test_a_missing_value_renders_as_a_neutral_dash(self, client: TestClient) -> None:
        env = client.app.state.templates.env  # type: ignore[attr-defined]
        html = env.from_string(
            '{% from "components/ui.html" import pill %}{{ pill(none) }}'
        ).render()
        assert "pill--flat" in html
        assert "—" in html


class TestHoldingPeriods:
    def test_the_list_has_its_own_switch_starting_with_the_whole_period(
        self, demo_client: TestClient
    ) -> None:
        html = demo_client.get("/").text
        assert 'hx-get="/partials/holdings?period=1D"' in html
        assert 'hx-target="#holdings-content"' in html
        card = html[html.index('id="holdings-content"') :]
        assert re.search(r'aria-pressed="true"[^>]*>Całość<', card)
        assert "Zysk lub strata: od pierwszego zakupu" in card

    @pytest.mark.parametrize("period", ["1D", "1W", "1M", "3M", "1Y", "YTD", "ALL"])
    def test_each_row_shows_what_the_company_earned_in_the_period(
        self, demo_client: TestClient, period: str
    ) -> None:
        context = demo_client.app.state.portfolio  # type: ignore[attr-defined]
        data = build_holdings_data(context, period)
        html = demo_client.get("/partials/holdings", params={"period": period}).text
        assert "<html" not in html
        assert html.count('class="row-result"') == len(data.rows) == 45
        first = build_holdings_view(data).positions[0]
        assert format_signed_money(first.gain) in html

    def test_a_longer_period_gives_other_results(self, demo_client: TestClient) -> None:
        context = demo_client.app.state.portfolio  # type: ignore[attr-defined]
        week = build_holdings_data(context, "1W").rows
        year = build_holdings_data(context, "1Y").rows
        assert [r.gain_pln for r in week] != [r.gain_pln for r in year]

    def test_invalid_period_is_rejected(self, demo_client: TestClient) -> None:
        assert demo_client.get("/partials/holdings", params={"period": "5Y"}).status_code == 422

    def test_without_data_it_explains_what_to_do(self, client: TestClient) -> None:
        assert "Brak danych do wyświetlenia" in client.get("/partials/holdings").text


class TestPricePerShare:
    def test_each_stock_row_shows_its_current_price_next_to_the_ticker(
        self, demo_client: TestClient
    ) -> None:
        context = demo_client.app.state.portfolio  # type: ignore[attr-defined]
        data = build_holdings_data(context, "ALL")
        spot = next(r.holding for r in data.rows if r.holding.price is not None)
        assert spot.price is not None
        html = demo_client.get("/partials/holdings").text
        assert f'<span class="row-price num">{format_money(spot.price)}</span>' in html

    def test_futures_have_no_price_per_share(self, demo_client: TestClient) -> None:
        context = demo_client.app.state.portfolio  # type: ignore[attr-defined]
        futures = [
            r for r in build_holdings_data(context, "ALL").rows if r.holding.kind == "future"
        ]
        assert futures
        assert all(r.holding.price is None for r in futures)

    def test_the_phone_screen_shows_it_too(self, demo_client: TestClient) -> None:
        assert 'class="row-price num"' in demo_client.get("/partials/mobile").text
