from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from httpx import Response

from myportfolio.config import Settings
from myportfolio.main import create_app
from myportfolio.services.dashboard import build_dashboard_data


def make(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path, version="test", demo_mode=True, demo_latency_ms=0)
    return TestClient(create_app(settings), follow_redirects=False)


def save(client: TestClient, body: str, origin: str | None = None) -> Response:
    headers = {"content-type": "application/x-www-form-urlencoded"}
    if origin:
        headers["origin"] = origin
    return client.post("/settings/targets", content=body, headers=headers)


GOOD = "core=60&satellite=30&crypto=10"


def test_contracts_never_show_a_target(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        save(client, GOOD)
        html = client.get("/").text
        assert html.count('class="target-line muted"') == 3  # core, satellite, crypto
        assert 'name="contracts"' not in client.get("/settings").text


def test_without_targets_no_gap_is_shown(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        assert "target-line" not in client.get("/").text.replace(".target-line", "")
        assert "Docelowy podział portfela" in client.get("/settings").text


def test_saving_targets_shows_the_gap_on_every_screen(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        response = save(client, GOOD)
        assert response.status_code == 303
        assert response.headers["location"] == "/settings?saved=true#h-targets"
        assert "Zapisano cele" in client.get("/settings?saved=true").text
        for path in ("/", "/sleeves?sleeve=core", "/sleeves?sleeve=satellite"):
            html = client.get(path).text
            assert 'class="target-line muted"' in html, path
            assert "pp</span>" in html
        assert "Cel 60,0%" in client.get("/").text


def test_the_gap_matches_the_engine(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        save(client, "core=50&satellite=30&crypto=20")
        context = client.app.state.portfolio  # type: ignore[attr-defined]
        data = build_dashboard_data(context, "1M")
        core, satellite, crypto, contracts = data.sleeves
        securities = core.value_pln + satellite.value_pln + crypto.value_pln
        assert contracts.gap is None  # exposure, not capital
        for row, target in ((core, 50), (satellite, 30), (crypto, 20)):
            assert row.gap is not None
            assert row.gap.deviation_pp == row.value_pln / securities * 100 - target
            assert row.gap.rebalance_pln == -row.gap.deviation_pp / 100 * securities
        assert core.gap
        assert satellite.gap
        assert crypto.gap
        total = core.gap.rebalance_pln + satellite.gap.rebalance_pln + crypto.gap.rebalance_pln
        assert abs(total) < Decimal("1e-9")


def test_targets_survive_a_restart(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        save(client, "core=55,5&satellite=34,5&crypto=10")
    with make(tmp_path) as client:
        html = client.get("/settings").text
        assert 'value="55.5"' in html
        assert 'value="34.5"' in html


def test_bad_input_is_refused_and_the_typed_values_stay(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        wrong_sum = save(client, "core=60&satellite=30&crypto=20")
        assert wrong_sum.status_code == 422
        assert "sumować się do 100%" in wrong_sum.text
        assert 'value="20"' in wrong_sum.text
        assert save(client, "core=abc&satellite=40&crypto=0").status_code == 422
        assert save(client, "core=-10&satellite=110&crypto=0").status_code == 422
        assert save(client, "core=&satellite=&crypto=").status_code == 422
        assert client.app.state.portfolio.targets == {}  # type: ignore[attr-defined]


def test_targets_can_be_removed(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        save(client, GOOD)
        assert save(client, "clear=1").status_code == 303
        assert client.app.state.portfolio.targets == {}  # type: ignore[attr-defined]
        assert 'class="target-line muted"' not in client.get("/").text


def test_cross_site_posts_are_refused(tmp_path: Path) -> None:
    with make(tmp_path) as client:
        assert save(client, GOOD, origin="http://evil.example").status_code == 403
        assert client.app.state.portfolio.targets == {}  # type: ignore[attr-defined]
        assert save(client, GOOD, origin="http://testserver").status_code == 303


def test_without_demo_data_there_is_nothing_to_save(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, version="test", demo_mode=False)
    with TestClient(create_app(settings), follow_redirects=False) as client:
        assert save(client, GOOD).status_code == 404
        assert "Docelowy podział portfela" not in client.get("/settings").text
