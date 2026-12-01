from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from myportfolio.config import Settings
from myportfolio.main import create_app


@pytest.fixture
def demo_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "data", version="test", demo_mode=True, demo_latency_ms=0
    )
    with TestClient(create_app(settings)) as client:
        return client


def test_demo_banner_is_shown_on_every_page_in_demo_mode(demo_client: TestClient) -> None:
    for path in ("/", "/sleeves", "/design"):
        html = demo_client.get(path).text
        assert 'class="demo-banner"' in html
        assert "Tryb demo" in html
        assert "ceny z 27.11.2026" in html


def test_no_banner_and_no_demo_api_outside_demo_mode(client: TestClient) -> None:
    assert "demo-banner" not in client.get("/").text.split("</style>")[-1].split("<main")[1]
    assert client.get("/api/demo/summary").status_code == 404


def test_demo_summary_endpoint_returns_the_ledger_overview(demo_client: TestClient) -> None:
    response = demo_client.get("/api/demo/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["as_of"] == "2026-11-27"
    assert body["instruments"] == 37
    assert [a["id"] for a in body["accounts"]] == ["ike", "pln", "eur", "usd", "futures"]
    assert body["accounts"][3]["cash"] == {"USD": body["accounts"][3]["cash"]["USD"]}


def test_banner_style_exists_and_is_in_the_design_tokens(demo_client: TestClient) -> None:
    css = demo_client.get("/static/css/layout.css").text
    assert ".demo-banner" in css
