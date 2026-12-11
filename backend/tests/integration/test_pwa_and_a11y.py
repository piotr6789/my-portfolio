import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PAGES = ["/", "/sleeves", "/accounts", "/settings", "/import", "/instruments", "/design"]
STATIC = Path(__file__).parents[3] / "frontend" / "static"


class TestInstallableApp:
    def test_manifest_is_valid_and_points_to_existing_icons(self, demo_client: TestClient) -> None:
        response = demo_client.get("/manifest.webmanifest")
        assert response.headers["content-type"].startswith("application/manifest+json")
        manifest = response.json()
        assert manifest["display"] == "standalone"
        assert manifest["start_url"] == "/m"
        sizes = {icon["sizes"] for icon in manifest["icons"]}
        assert {"192x192", "512x512"} <= sizes
        assert any(icon.get("purpose") == "maskable" for icon in manifest["icons"])
        for icon in manifest["icons"]:
            assert demo_client.get(icon["src"]).status_code == 200

    def test_service_worker_has_root_scope_and_the_build_version(
        self, demo_client: TestClient
    ) -> None:
        response = demo_client.get("/sw.js")
        assert response.headers["service-worker-allowed"] == "/"
        assert response.headers["cache-control"] == "no-cache"
        assert "myportfolio-test" in response.text
        assert "__VERSION__" not in response.text

    def test_service_worker_never_stores_pages_with_financial_data(
        self, demo_client: TestClient
    ) -> None:
        source = demo_client.get("/sw.js").text
        assert "cache.addAll([OFFLINE, SHELL])" in source
        # only /static/ responses and the figure-free phone shell are put in the cache
        assert source.count("cache.put") == 2
        assert 'const SHELL = "/m"' in source
        assert 'url.pathname.startsWith("/static/")' in source

    def test_offline_page_is_self_contained(self, demo_client: TestClient) -> None:
        html = demo_client.get("/offline").text
        assert "Brak połączenia" in html
        assert "<link" not in html
        assert "<script" not in html

    @pytest.mark.parametrize("path", PAGES)
    def test_every_page_links_the_manifest_and_icons(
        self, demo_client: TestClient, path: str
    ) -> None:
        html = demo_client.get(path).text
        assert 'rel="manifest" href="/manifest.webmanifest"' in html
        assert 'rel="apple-touch-icon"' in html
        assert 'name="theme-color"' in html

    def test_the_service_worker_is_registered(self) -> None:
        assert 'register("/sw.js")' in (STATIC / "js" / "app.js").read_text(encoding="utf-8")


class TestAccessibility:
    @pytest.mark.parametrize("path", PAGES)
    def test_page_structure(self, demo_client: TestClient, path: str) -> None:
        html = demo_client.get(path).text
        assert '<html lang="pl"' in html
        assert 'class="skip-link" href="#main"' in html
        assert 'id="main"' in html
        assert html.count("<h1") == 1, "exactly one h1 per page"
        assert 'name="viewport"' in html
        assert "user-scalable=no" not in html
        assert re.search(r"<title>[^<]+</title>", html)

    @pytest.mark.parametrize("path", PAGES)
    def test_images_have_alternatives_and_buttons_have_names(
        self, demo_client: TestClient, path: str
    ) -> None:
        html = demo_client.get(path).text
        for tag in re.findall(r"<img\b[^>]*>", html):
            assert "alt=" in tag, tag
        for button in re.finditer(r"<button\b([^>]*)>(.*?)</button>", html, re.S):
            attrs, inner = button.groups()
            visible = re.sub(r"<[^>]+>", "", inner).strip()
            assert visible or "aria-label" in attrs, button.group(0)[:120]

    @pytest.mark.parametrize("path", PAGES)
    def test_exactly_one_navigation_item_is_current(
        self, demo_client: TestClient, path: str
    ) -> None:
        if path in ("/design", "/import", "/instruments"):
            return  # sub-pages of settings have no item of their own beyond it
        html = demo_client.get(path).text
        sidebar = html.split("<aside")[1].split("</aside>")[0]
        assert sidebar.count('aria-current="page"') == 1

    def test_focus_and_motion_rules_exist_in_the_css(self) -> None:
        base = (STATIC / "css" / "base.css").read_text(encoding="utf-8")
        assert ":focus-visible" in base
        assert "prefers-reduced-motion: reduce" in base
        assert ".skip-link" in base
