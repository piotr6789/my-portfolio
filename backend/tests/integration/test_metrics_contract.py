"""The metric names the monitoring hub's dashboards and alert rules depend on.

Renaming one of these breaks my-monitoring silently, so the names are pinned here."""

from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from myportfolio.config import Settings
from myportfolio.main import create_app
from myportfolio.providers.base import DailyBudget
from myportfolio.services.freshness import ErrorKind

ALWAYS = (
    "myportfolio_build_info",
    "myportfolio_domain_metrics_up 1.0",
    "myportfolio_demo_mode",
    "myportfolio_data_loaded",
    "myportfolio_ledger_entries",
    "http_requests_total",
    "http_request_duration_seconds_bucket",
)


def test_demo_app_exposes_the_contract(demo_client: TestClient) -> None:
    demo_client.get("/")
    text = demo_client.get("/metrics").text
    for name in ALWAYS:
        assert name in text, name
    assert "myportfolio_demo_mode 1.0" in text


def test_real_mode_exposes_freshness_and_refresh_state(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(data_dir=tmp_path, version="t", demo_mode=False)))
    health = client.app.state.refresh_health  # type: ignore[attr-defined]
    health.failed(ErrorKind.QUOTA, datetime.now(UTC))
    client.app.state.metrics.refresh_runs.labels(kind="full", outcome="error").inc()  # type: ignore[attr-defined]
    text = client.get("/metrics").text
    assert "myportfolio_demo_mode 0.0" in text
    assert "myportfolio_data_loaded 0.0" in text
    assert "myportfolio_price_refresh_failing 1.0" in text
    assert 'myportfolio_price_refresh_last_error{reason="quota"} 1.0' in text
    assert 'myportfolio_price_refresh_runs_total{kind="full",outcome="error"} 1.0' in text


def test_metrics_never_carry_holdings_or_amounts(demo_client: TestClient) -> None:
    text = demo_client.get("/metrics").text.lower()
    for forbidden in ("symbol=", "account=", "amount", "ticker", "pln"):
        assert forbidden not in text


def test_a_broken_database_degrades_to_domain_metrics_down(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(data_dir=tmp_path, version="t", demo_mode=False)))
    client.app.state.db.dispose()  # type: ignore[attr-defined]
    client.app.state.db = None  # type: ignore[attr-defined]
    text = client.get("/metrics").text
    assert "myportfolio_domain_metrics_up 0.0" in text
    assert "myportfolio_build_info" in text


def test_vitals_beacon_is_recorded_per_known_page(client: TestClient) -> None:
    ok = client.post("/api/telemetry/vitals", json={"name": "lcp", "value": 1.2, "path": "/"})
    assert ok.status_code == 204
    client.post("/api/telemetry/vitals", json={"name": "cls", "value": 0.02, "path": "/x/secret"})
    text = client.get("/metrics").text
    assert 'myportfolio_web_vital_lcp_count{page="dashboard"} 1.0' in text
    assert 'myportfolio_web_vital_cls_count{page="other"} 1.0' in text
    assert "secret" not in text


def test_vitals_beacon_rejects_bad_samples(client: TestClient) -> None:
    url = "/api/telemetry/vitals"
    assert client.post(url, json={"name": "nope", "value": 1, "path": "/"}).status_code == 400
    assert client.post(url, json={"name": "lcp", "value": -1, "path": "/"}).status_code == 400
    assert client.post(url, json={"name": "lcp", "value": 1e9, "path": "/"}).status_code == 400
    assert client.post(url, content=b"not json").status_code == 400
    assert client.post(url, json={"name": "lcp"}).status_code == 400
    assert client.post(url, content=b"x" * 600).status_code == 413


def test_provider_budget_is_exposed_once_calls_were_spent(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(data_dir=tmp_path, version="t", demo_mode=False)))
    assert "myportfolio_provider_daily_calls_used" not in client.get("/metrics").text
    DailyBudget(tmp_path / "cache" / "eodhd_budget.json", 19).spend()
    assert "myportfolio_provider_daily_calls_used 1.0" in client.get("/metrics").text
