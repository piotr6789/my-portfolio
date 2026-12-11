"""Payload budgets (docs/design/README.md, docs/11-monitoring.md): the app must stay light enough
to feel instant on a phone over the local network. Sizes are gzip-compressed, as served."""

import gzip
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

STATIC = Path(__file__).parents[3] / "frontend" / "static"
KB = 1024
PAGE_BUDGET_KB = {
    "/": 18,  # includes the comparison chart and its hover texts
    "/sleeves": 10,
    "/accounts": 10,
    "/positions/usd/AAPL": 12,
    "/settings": 8,
}


def gzipped(data: bytes) -> int:
    return len(gzip.compress(data))


@pytest.mark.parametrize(("path", "budget"), PAGE_BUDGET_KB.items())
def test_html_budget(demo_client: TestClient, path: str, budget: int) -> None:
    body = demo_client.get(path).content
    assert gzipped(body) <= budget * KB, f"{path}: {gzipped(body)} bytes gzipped"


def test_css_budget() -> None:
    total = sum(gzipped(f.read_bytes()) for f in (STATIC / "css").glob("*.css"))
    assert total <= 15 * KB, f"{total} bytes of CSS"


def test_javascript_budget() -> None:
    files = [STATIC / "vendor" / "htmx.min.js", *(STATIC / "js").glob("*.js")]
    total = sum(gzipped(f.read_bytes()) for f in files)
    assert total <= 25 * KB, f"{total} bytes of JavaScript"


def test_only_one_font_file_is_preloaded(demo_client: TestClient) -> None:
    assert demo_client.get("/").text.count('rel="preload"') == 1


def test_versioned_assets_are_cached_for_a_year(demo_client: TestClient) -> None:
    html = demo_client.get("/").text
    href = next(
        part.split('"')[0]
        for part in html.split('href="')[1:]
        if part.startswith("/static/css/") and "?v=" in part.split('"')[0]
    )
    assert "immutable" in demo_client.get(href).headers["cache-control"]
