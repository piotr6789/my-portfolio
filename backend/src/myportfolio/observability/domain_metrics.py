"""Gauges that describe the app's own state, read when Prometheus scrapes.

Counts, states and timestamps only: never a ticker, amount, account or file name, because metrics
end up in a time-series database with its own retention."""

from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI
from prometheus_client.core import GaugeMetricFamily

from myportfolio.db.market import market_updated_at
from myportfolio.db.repository import load_entries
from myportfolio.db.session import session_scope
from myportfolio.providers.base import DailyBudget
from myportfolio.providers.eodhd import FREE_PLAN_DAILY_CALLS
from myportfolio.services.freshness import Level, assess
from myportfolio.services.importing import load_report

EODHD_BUDGET_FILE = "cache/eodhd_budget.json"


def _gauge(name: str, doc: str, value: float) -> GaugeMetricFamily:
    return GaugeMetricFamily(name, doc, value=value)


def _budget_used(data_dir: Path) -> float | None:
    """Calls spent today on the daily-limited provider, or ``None`` before the first call."""
    path = data_dir / EODHD_BUDGET_FILE
    if not path.exists():
        return None
    return float(DailyBudget(path, FREE_PLAN_DAILY_CALLS - 1).calls_today)


def collect(app: FastAPI) -> list[GaugeMetricFamily]:
    state = app.state
    demo = state.settings.demo_mode
    families = [
        _gauge(
            "myportfolio_demo_mode", "1 when the app shows the generated demo data", float(demo)
        ),
        _gauge(
            "myportfolio_data_loaded",
            "1 when a portfolio is loaded and the screens have data",
            float(hasattr(state, "portfolio")),
        ),
    ]
    if not hasattr(state, "db"):
        return families
    with session_scope(state.db) as session:
        families.append(
            _gauge(
                "myportfolio_ledger_entries", "Entries in the ledger", len(load_entries(session))
            )
        )
        stored = market_updated_at(session)
    if demo:
        return families

    health = state.refresh_health
    now = datetime.now(UTC)
    freshness = assess(stored, health, now)
    if freshness.updated_at is not None:
        families.append(
            _gauge(
                "myportfolio_prices_last_update_timestamp_seconds",
                "When the stored prices were last refreshed",
                freshness.updated_at.timestamp(),
            )
        )
    families.append(
        _gauge(
            "myportfolio_price_refresh_failing",
            "1 when the latest price refresh failed and nothing newer succeeded",
            float(freshness.level is Level.PROBLEM),
        )
    )
    if health.last_error_kind is not None:
        reason = GaugeMetricFamily(
            "myportfolio_price_refresh_last_error",
            "Reason of the latest price refresh failure (value is 1)",
            labels=["reason"],
        )
        reason.add_metric([health.last_error_kind.value], 1.0)
        families.append(reason)
    report = load_report(state.db)
    if report is not None:
        families.append(
            _gauge(
                "myportfolio_import_files",
                "Statement files seen by the last import",
                len(report.files),
            )
        )
        families.append(
            _gauge(
                "myportfolio_import_issues",
                "Rows or files from the last import that need the owner's attention",
                report.issue_count,
            )
        )
    backup_status = state.backup_status
    if backup_status.last_ok is not None:
        families.append(
            _gauge(
                "myportfolio_last_backup_timestamp_seconds",
                "When the latest verified backup was written",
                backup_status.last_ok.timestamp(),
            )
        )
    families.append(
        _gauge(
            "myportfolio_backup_failing",
            "1 when the latest backup attempt failed its write or restore test",
            float(backup_status.failing),
        )
    )
    used = _budget_used(Path(state.settings.data_dir))
    if used is not None:
        families.append(
            _gauge(
                "myportfolio_provider_daily_calls_used",
                "Calls spent today on the provider with a small daily limit",
                used,
            )
        )
    return families
