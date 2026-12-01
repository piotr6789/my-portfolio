import json
import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myportfolio.config import Settings
from myportfolio.main import create_app

NBSP = "\u00a0"


def test_dashboard_renders_the_main_sections(client: TestClient) -> None:
    html = client.get("/").text
    assert html.count("<h1>") == 1
    assert f"183{NBSP}000,00{NBSP}zł" in html
    for heading in ("Struktura portfela", "Największe pozycje", "Dywidendy w 2026", "Konta"):
        assert heading in html
    for sleeve in ("Core", "Satellite", "Kontrakty"):
        assert f"<h3>{sleeve}</h3>" in html
    assert "Dane przykładowe" in html


def test_default_period_is_one_month_and_query_selects_another(client: TestClient) -> None:
    default = client.get("/").text
    year = client.get("/", params={"period": "1Y"}).text
    assert re.search(r'aria-pressed="true"[^>]*>1M<', default)
    assert re.search(r'aria-pressed="true"[^>]*>1Y<', year)
    assert "ostatni rok" in year


def test_invalid_period_is_rejected(client: TestClient) -> None:
    assert client.get("/", params={"period": "5Y"}).status_code == 422
    assert client.get("/partials/dashboard", params={"period": "x"}).status_code == 422


def test_partial_returns_only_the_dashboard_body(client: TestClient) -> None:
    response = client.get("/partials/dashboard", params={"period": "1W"})
    assert response.status_code == 200
    assert "<html" not in response.text
    assert "Wartość portfela" in response.text
    assert "ostatni tydzień" in response.text


def test_period_buttons_use_htmx_with_url_push_and_request_cancelling(client: TestClient) -> None:
    html = client.get("/").text
    assert 'hx-get="/partials/dashboard?period=3M"' in html
    assert 'hx-push-url="/?period=3M"' in html
    assert 'hx-target="#dashboard-content"' in html
    assert 'hx-sync="#dashboard-content:replace"' in html
    assert 'hx-indicator="#dashboard"' in html


def test_loading_state_shares_the_grid_cell_with_the_content(client: TestClient) -> None:
    html = client.get("/").text
    assert re.search(r'id="dashboard" class="stateful"', html)
    assert 'class="state-content"' in html
    assert 'class="state-skeleton" aria-hidden="true"' in html
    assert html.count('class="skeleton') > 10


def test_charts_describe_themselves_for_screen_readers(client: TestClient) -> None:
    html = client.get("/").text
    assert 'aria-label="Wartość portfela, ostatni miesiąc"' in html
    assert re.search(r'aria-label="Struktura portfela: \w+ \d+%', html)


def test_hover_series_is_valid_json_with_formatted_values(client: TestClient) -> None:
    raw = re.search(r"data-series='([^']+)'", client.get("/").text)
    assert raw is not None
    series = json.loads(raw.group(1).replace("&#34;", '"'))
    assert len(series) == 30
    assert series[-1]["value"] == f"183{NBSP}000,00{NBSP}zł"


def test_headline_value_has_a_count_up_hook_with_the_exact_final_text(client: TestClient) -> None:
    html = client.get("/").text
    assert 'data-countup="183000.00"' in html
    assert 'data-suffix="z\u0142"' in html


def test_dashboard_is_the_active_navigation_item(client: TestClient) -> None:
    assert client.get("/").text.count('aria-current="page"') == 2


def test_dashboard_styles_are_loaded_only_on_the_dashboard(client: TestClient) -> None:
    assert "css/dashboard.css" in client.get("/").text
    assert "css/dashboard.css" not in client.get("/settings").text


def test_partial_honours_the_configured_simulated_latency(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "d", version="test", demo_latency_ms=120)
    with TestClient(create_app(settings)) as client:
        started = time.perf_counter()
        assert client.get("/partials/dashboard").status_code == 200
        assert time.perf_counter() - started >= 0.12


def test_latency_must_not_be_negative(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="demo_latency_ms"):
        Settings(data_dir=tmp_path, demo_latency_ms=-1)
