"""Build and rebuild everything derived from the stored ledger and the owner's settings."""

from fastapi import FastAPI
from sqlalchemy import Engine

from myportfolio.db.bootstrap import load_instrument_sleeves, load_real_ledger, load_sleeve_targets
from myportfolio.demo.engine import demo_context
from myportfolio.demo.ledger import DemoLedger
from myportfolio.services.dashboard import PortfolioContext
from myportfolio.services.real_context import real_context


def build_portfolio(demo: DemoLedger, engine: Engine, *, real: bool = False) -> PortfolioContext:
    build = real_context if real else demo_context
    return build(demo, sleeves=load_instrument_sleeves(engine), targets=load_sleeve_targets(engine))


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
    app.state.dashboard_cache.clear()
    if ledger is None:
        app.state.__dict__.pop("demo", None)
        app.state.__dict__.pop("portfolio", None)
        return False
    app.state.demo = ledger
    app.state.portfolio = build_portfolio(ledger, app.state.db, real=True)
    return True
