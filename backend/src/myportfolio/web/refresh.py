"""Build and rebuild everything derived from the stored ledger and the owner's settings."""

from fastapi import FastAPI
from sqlalchemy import Engine

from myportfolio.db.bootstrap import load_instrument_sleeves, load_sleeve_targets
from myportfolio.demo.engine import demo_context
from myportfolio.demo.ledger import DemoLedger
from myportfolio.services.dashboard import PortfolioContext


def build_portfolio(demo: DemoLedger, engine: Engine) -> PortfolioContext:
    return demo_context(
        demo, sleeves=load_instrument_sleeves(engine), targets=load_sleeve_targets(engine)
    )


def refresh_portfolio(app: FastAPI) -> None:
    app.state.portfolio = build_portfolio(app.state.demo, app.state.db)
    app.state.dashboard_cache.clear()
