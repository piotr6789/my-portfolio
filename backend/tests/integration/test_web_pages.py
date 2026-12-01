import gzip
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PAGES = {
    "/": "Pulpit",
    "/sleeves": "Portfele",
    "/accounts": "Konta",
    "/settings": "Ustawienia",
}
STATIC_ROOT = Path(__file__).resolve().parents[3] / "frontend" / "static"


@pytest.mark.parametrize(("path", "title"), PAGES.items())
def test_pages_render_with_shell_and_correct_active_nav(
    client: TestClient, path: str, title: str
) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    html = response.text
    assert '<html lang="pl"' in html
    assert f"<title>{title} · MyPortfolio</title>" in html
    assert html.count('aria-current="page"') == 2  # sidebar + mobile tab bar
    assert "Przejdź do treści" in html


def test_navigation_links_to_all_screens(client: TestClient) -> None:
    html = client.get("/").text
    for href in ("/", "/sleeves", "/accounts", "/settings"):
        assert f'href="{href}"' in html


def test_pages_do_not_load_anything_from_external_hosts(client: TestClient) -> None:
    for path in PAGES:
        urls = re.findall(r'(?:href|src)="(https?://[^"]+)"', client.get(path).text)
        assert urls == []


def test_every_referenced_asset_exists_and_is_served(client: TestClient) -> None:
    html = client.get("/").text
    assets = set(re.findall(r'(?:href|src)="(/static/[^"?]+)', html))
    assert len(assets) >= 6
    for asset in assets:
        assert (STATIC_ROOT / asset.removeprefix("/static/")).is_file(), asset
        assert client.get(asset).status_code == 200, asset


def test_versioned_assets_are_cached_for_a_year_and_unversioned_revalidate(
    client: TestClient,
) -> None:
    versioned = client.get("/static/css/tokens.css?v=abc")
    plain = client.get("/static/css/tokens.css")
    assert "immutable" in versioned.headers["cache-control"]
    assert plain.headers["cache-control"] == "no-cache"


def test_page_html_uses_the_build_version_as_cache_buster(client: TestClient) -> None:
    assert "/static/css/tokens.css?v=test" in client.get("/").text


def test_missing_static_file_is_404_without_cache_header(client: TestClient) -> None:
    response = client.get("/static/nope.css?v=test")
    assert response.status_code == 404
    assert "cache-control" not in response.headers


def test_text_assets_are_gzipped_and_fonts_have_the_right_type(client: TestClient) -> None:
    css = client.get("/static/css/base.css", headers={"Accept-Encoding": "gzip"})
    assert css.headers.get("content-encoding") == "gzip"
    font = client.get("/static/fonts/plus-jakarta-sans-latin-wght-normal.woff2")
    assert font.headers["content-type"] == "font/woff2"
    assert gzip.compress(b"x")  # sanity: gzip available


def test_theme_script_runs_before_styles_to_avoid_a_flash(client: TestClient) -> None:
    html = client.get("/").text
    assert html.index("localStorage") < html.index("tokens.css")


def test_static_requests_are_not_logged_at_info(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    client.get("/static/css/base.css?v=test")
    assert "/static/css/base.css" not in capsys.readouterr().out


def test_theme_can_be_previewed_with_a_query_parameter(client: TestClient) -> None:
    assert 'get("theme")' in client.get("/").text


def test_motion_can_be_switched_off_with_a_query_parameter(client: TestClient) -> None:
    html = client.get("/").text
    assert 'get("motion") === "off"' in html
    css = client.get("/static/css/base.css").text
    assert ':root[data-motion="off"]' in css
