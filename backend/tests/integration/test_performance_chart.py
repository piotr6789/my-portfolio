"""The "result over time" block on the dashboard."""

import re
from dataclasses import replace
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from myportfolio.services.dashboard import build_dashboard_data
from myportfolio.services.performance import PERFORMANCE_PERIODS, build_performance


def test_the_dashboard_compares_the_portfolio_with_both_indices(demo_client: TestClient) -> None:
    html = demo_client.get("/").text
    assert "Zysk i strata w czasie" in html
    for line in ("portfolio", "sp500", "wig"):
        assert f"compare-line--{line}" in html
    assert re.search(r'aria-label="Wynik w czasie: Portfel [^"]*S&amp;P 500 [^"]*WIG ', html)
    assert "Brak notowań" not in html


def test_the_chart_sits_below_the_sleeve_cards(demo_client: TestClient) -> None:
    html = demo_client.get("/").text
    assert html.index('class="sleeves"') < html.index('id="performance"')
    assert html.index('id="performance"') < html.index('class="dashboard-bottom"')


@pytest.mark.parametrize("period", PERFORMANCE_PERIODS)
def test_every_period_can_be_chosen(demo_client: TestClient, period: str) -> None:
    response = demo_client.get("/partials/performance", params={"period": period})
    assert response.status_code == 200
    button = "Całość" if period == "ALL" else period
    assert re.search(rf'aria-pressed="true"[^>]*>{button}<', response.text)


def test_an_unknown_period_is_rejected(demo_client: TestClient) -> None:
    assert demo_client.get("/partials/performance", params={"period": "5Y"}).status_code == 422


def test_without_data_the_partial_says_so(client: TestClient) -> None:
    response = client.get("/partials/performance")
    assert response.status_code == 200
    assert "compare-line" not in response.text


def test_the_period_sets_the_length_of_the_lines(demo_client: TestClient) -> None:
    context = demo_client.app.state.portfolio  # type: ignore[attr-defined]
    month = build_performance(context, "1M")
    assert (month.points[-1].day - month.points[0].day).days == 30
    assert month.points[-1].day == context.as_of
    for line in month.benchmarks:
        assert line.returns is not None
        assert len(line.returns) == len(month.points)
        assert line.returns[0] == 0
    with pytest.raises(ValueError, match="unknown period"):
        build_performance(context, "1D")


def test_a_missing_index_is_named_instead_of_drawn(demo_client: TestClient) -> None:
    state = demo_client.app.state  # type: ignore[attr-defined]
    only = {"sp500": state.portfolio.benchmarks["sp500"]}
    state.portfolio = replace(state.portfolio, benchmarks=only)
    state.dashboard_cache.clear()
    html = demo_client.get("/partials/performance").text
    assert "compare-line--sp500" in html
    assert "compare-line--wig" not in html
    assert "Brak notowań dla tego okresu: WIG." in html


@pytest.mark.parametrize("period", ["1M", "3M", "1Y", "YTD", "ALL"])
def test_the_chart_ends_at_the_portfolio_result_on_the_value_card(
    demo_client: TestClient, period: str
) -> None:
    context = demo_client.app.state.portfolio  # type: ignore[attr-defined]
    card = build_dashboard_data(context, period)
    last = build_performance(context, period).points[-1]
    assert card.portfolio_return is not None
    # the chart values more days in between, which cancel out up to rounding
    assert abs(last.return_pct - card.portfolio_return.period_pct) < Decimal("0.000001")
    assert abs(last.gain - card.change_pln) < Decimal("0.000001")


def test_the_value_card_offers_both_returns_behind_switches(demo_client: TestClient) -> None:
    html = demo_client.get("/", params={"period": "ALL"}).text
    for key in ("twr", "mwr"):
        assert re.search(rf'<input type="checkbox" role="switch" data-show="{key}">', html)  # off
        assert f"return-value--{key}" in html
    assert "rocznie" in html
    quarter = demo_client.get("/partials/dashboard", params={"period": "3M"}).text
    assert 'data-show="twr"' in quarter
    assert "rocznie" not in quarter  # less than a year is not annualized


@pytest.mark.parametrize("period", ["1D", "1W", "1M"])
def test_short_periods_offer_no_switches(demo_client: TestClient, period: str) -> None:
    html = demo_client.get("/partials/dashboard", params={"period": period}).text
    assert "data-show=" not in html


def test_in_money_the_chart_adds_the_net_capital(demo_client: TestClient) -> None:
    assert "compare-line--capital" not in demo_client.get("/").text
    chosen = demo_client.get("/partials/performance", params={"period": "ALL", "unit": "money"})
    assert "compare-line--capital" in chosen.text
    assert "Kapitał netto" in chosen.text
    assert " tys.</span>" in chosen.text
    # the choice is remembered, for another period and for the whole page
    assert "compare-line--capital" in demo_client.get("/partials/performance").text
    assert "compare-line--capital" in demo_client.get("/").text
    back = demo_client.get("/partials/performance", params={"unit": "pct"}).text
    assert "compare-line--capital" not in back


@pytest.mark.parametrize("period", PERFORMANCE_PERIODS)
def test_value_less_capital_is_the_gain(demo_client: TestClient, period: str) -> None:
    data = build_performance(demo_client.app.state.portfolio, period)  # type: ignore[attr-defined]
    for point, value, capital in zip(data.points, data.values, data.capital, strict=True):
        assert abs(value - capital - point.gain) < Decimal("0.000001")
    for line in data.benchmarks:
        assert line.worth is not None
        assert abs(line.worth[0] - data.values[0]) < Decimal("0.000001")
