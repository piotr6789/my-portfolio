"""Rebuild everything derived from stored data after the owner changes it."""

from fastapi import FastAPI

from myportfolio.db.bootstrap import load_instrument_sleeves
from myportfolio.demo.engine import demo_context


def refresh_portfolio(app: FastAPI) -> None:
    app.state.portfolio = demo_context(
        app.state.demo, sleeves=load_instrument_sleeves(app.state.db)
    )
    app.state.dashboard_cache.clear()
