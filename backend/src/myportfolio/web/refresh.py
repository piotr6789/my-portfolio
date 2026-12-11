"""Build and rebuild everything derived from the stored ledger and the owner's settings."""

import threading
from dataclasses import replace
from typing import Any

from fastapi import FastAPI
from sqlalchemy import Engine

from myportfolio.db.benchmarks import load_benchmarks
from myportfolio.db.bootstrap import load_instrument_sleeves, load_real_ledger, load_sleeve_targets
from myportfolio.demo.engine import demo_context
from myportfolio.demo.ledger import DemoLedger
from myportfolio.services.dashboard import (
    PERIOD_KEYS,
    PortfolioContext,
    build_dashboard_data,
    build_holdings_data,
)
from myportfolio.services.performance import PERFORMANCE_PERIODS, build_performance
from myportfolio.services.real_context import real_context
from myportfolio.web.dashboard_view import build_dashboard_view, build_holdings_view
from myportfolio.web.performance_view import build_performance_view

PERFORMANCE_CACHE = "performance:"
HOLDINGS_CACHE = "holdings:"


def build_portfolio(demo: DemoLedger, engine: Engine, *, real: bool = False) -> PortfolioContext:
    build = real_context if real else demo_context
    context = build(
        demo, sleeves=load_instrument_sleeves(engine), targets=load_sleeve_targets(engine)
    )
    # the demo brings its own made-up indices
    return replace(context, benchmarks=load_benchmarks(engine)) if real else context


def refresh_portfolio(app: FastAPI) -> None:
    if not hasattr(app.state, "demo"):
        return  # real mode before the first import and price refresh
    real = not app.state.settings.demo_mode
    app.state.portfolio = build_portfolio(app.state.demo, app.state.db, real=real)
    app.state.dashboard_cache.clear()


def reload_real_data(app: FastAPI) -> bool:
    """Re-read the imported ledger and market data (after an import or a price refresh).
    Returns False while either is still missing."""
    ledger = load_real_ledger(app.state.db)
    app.state.dashboard_cache = {}  # a new one: a warm-up still running writes into the old
    if ledger is None:
        app.state.__dict__.pop("demo", None)
        app.state.__dict__.pop("portfolio", None)
        return False
    app.state.demo = ledger
    app.state.portfolio = build_portfolio(ledger, app.state.db, real=True)
    threading.Thread(
        target=warm_dashboard,
        args=(app.state.portfolio, app.state.dashboard_cache),
        daemon=True,
    ).start()
    return True


def warm_dashboard(context: PortfolioContext, cache: dict[tuple[str, str], Any]) -> None:
    """Compute every period in the default currency ahead of time: a year of daily valuations takes
    a second or two, which nobody should wait for."""
    for period in PERIOD_KEYS:
        cache.setdefault(
            (period, "PLN"), build_dashboard_view(build_dashboard_data(context, period))
        )
    for period in PERIOD_KEYS:
        cache.setdefault(
            (HOLDINGS_CACHE + period, "PLN"),
            build_holdings_view(build_holdings_data(context, period)),
        )
    for period in PERFORMANCE_PERIODS:
        cache.setdefault(
            (PERFORMANCE_CACHE + period, "PLN"),
            build_performance_view(build_performance(context, period)),
        )
