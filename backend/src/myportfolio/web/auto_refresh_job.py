"""Glue between the app and the auto-refresh scheduler: builds the provider clients from the
settings and reloads the screens' data after a refresh."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path

import httpx
import structlog
from fastapi import FastAPI

from myportfolio.providers.bankier import BankierClient
from myportfolio.providers.base import RateLimiter
from myportfolio.providers.yahoo import INTERVAL_SECONDS, YahooClient
from myportfolio.services import auto_refresh
from myportfolio.services.benchmarks import (
    PROVIDER_BANKIER,
    PROVIDER_YAHOO,
    refresh_benchmarks,
)
from myportfolio.services.freshness import ErrorKind, RefreshHealth
from myportfolio.services.full_history import fill_history
from myportfolio.services.history_backfill import backfill_history
from myportfolio.services.listing_currency import confirm_listings
from myportfolio.services.market_refresh import refresh_market, refresh_quotes
from myportfolio.services.market_sources import build_fx_source, build_sources
from myportfolio.web.refresh import reload_real_data

CACHE_DIR = "cache/providers"
IMPORT_DIR = "imports"


def start(app: FastAPI) -> "asyncio.Task[None] | None":
    """Start the background loop, or ``None`` when it is switched off or there is no key."""
    settings = app.state.settings
    if settings.demo_mode or not settings.auto_refresh or not hasattr(app.state, "db"):
        return None
    log = structlog.get_logger("myportfolio.refresh")

    def _record(kind: str, priced: object, error: ErrorKind | None) -> None:
        health: RefreshHealth = app.state.refresh_health
        now = datetime.now(UTC)
        if priced:
            health.ok(now)
        if error is not None:
            health.failed(error, now)
        app.state.metrics.refresh_runs.labels(
            kind=kind, outcome="error" if error is not None else "ok"
        ).inc()

    def providers() -> frozenset[str]:
        with httpx.Client() as http:
            return frozenset(build_sources(settings, http))

    def full() -> bool:
        with httpx.Client(timeout=30.0) as http:
            report = refresh_market(
                app.state.db,
                build_sources(settings, http),
                build_fx_source(http),
                datetime.now(UTC).date(),
                Path(settings.data_dir) / CACHE_DIR,
            )
        _record("full", report.priced, report.error_kind)
        reload_real_data(app)
        return bool(report.priced)

    def quotes(which: frozenset[str]) -> None:
        with httpx.Client(timeout=30.0) as http:
            errors: list[ErrorKind] = []
            stored = refresh_quotes(
                app.state.db, build_sources(settings, http), which, datetime.now(UTC).date(), errors
            )
        _record("quotes", stored, errors[0] if errors else None)
        reload_real_data(app)

    def backfill(now: datetime) -> None:
        with httpx.Client(timeout=30.0) as http:
            index_sources = build_sources(settings, http)
            if settings.yahoo_history:
                index_sources[PROVIDER_YAHOO] = YahooClient(http, RateLimiter(INTERVAL_SECONDS))
                index_sources[PROVIDER_BANKIER] = BankierClient(http)
            # before the history backfill, which uses up whatever calls are left
            indices = refresh_benchmarks(app.state.db, index_sources, now)
            reports = []
            relisted: tuple[str, ...] = ()
            if settings.yahoo_history:  # units first: history is checked against them
                relisted = confirm_listings(
                    app.state.db,
                    YahooClient(http, RateLimiter(INTERVAL_SECONDS)),
                    build_fx_source(http),
                    Path(settings.data_dir) / IMPORT_DIR,
                    now.date(),
                )
            if settings.yahoo_history:  # first: it saves the other providers' daily calls
                yahoo = YahooClient(http, RateLimiter(INTERVAL_SECONDS))
                reports.append(("yahoo", fill_history(app.state.db, yahoo, now.date())))
            reports.append(
                (
                    "providers",
                    backfill_history(
                        app.state.db,
                        build_sources(settings, http),
                        now.date(),
                        auto_refresh.history_reserve(now),
                    ),
                )
            )
        for source, report in reports:
            if report.stored or report.unavailable:
                log.info(
                    "history_backfill",
                    source=source,
                    stored=len(report.stored),
                    unavailable=len(report.unavailable),
                )
        if relisted or indices or any(report.stored for _, report in reports):
            reload_real_data(app)

    return asyncio.create_task(
        auto_refresh.run(
            app.state.db,
            providers,
            full,
            quotes,
            settings.refresh_minutes,
            log=lambda event, **kw: log.info(event, **kw),
            backfill=backfill,
        )
    )
