"""Application factory. Run with ``uvicorn --factory myportfolio.main:create_app``."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from starlette.middleware.gzip import GZipMiddleware

from myportfolio.api import demo as demo_api
from myportfolio.api import health
from myportfolio.config import Settings, get_settings
from myportfolio.db.bootstrap import (
    load_demo_ledger,
    load_instrument_sleeves,
    open_database,
    seed_demo,
)
from myportfolio.demo.engine import demo_context
from myportfolio.demo.ledger import IKE_YEARLY_LIMIT_PLN, build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot
from myportfolio.observability.logging import configure_logging
from myportfolio.observability.metrics import Metrics
from myportfolio.observability.middleware import ObservabilityMiddleware
from myportfolio.web import pwa
from myportfolio.web import routes as web_routes
from myportfolio.web.static_files import VersionedStaticFiles
from myportfolio.web.templating import build_templates


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    metrics = Metrics(version=settings.version)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_level, json_logs=settings.log_json)
        structlog.get_logger("myportfolio").info(
            "startup", env=settings.env, version=settings.version, demo_mode=settings.demo_mode
        )
        yield
        if hasattr(app.state, "db"):
            app.state.db.dispose()
        structlog.get_logger("myportfolio").info("shutdown")

    app = FastAPI(title="MyPortfolio", version=settings.version, lifespan=lifespan)
    app.state.settings = settings
    app.state.metrics = metrics
    app.state.templates = build_templates(settings.version)
    app.state.dashboard_cache = {}
    app.state.ike_limits = {}
    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.add_middleware(ObservabilityMiddleware, metrics=metrics)
    app.include_router(health.router)
    if settings.demo_mode:
        snapshot = load_snapshot()
        generated = build_demo_ledger(snapshot)
        app.state.db = open_database(settings)
        seed_demo(app.state.db, generated)
        app.state.demo = load_demo_ledger(app.state.db)
        app.state.portfolio = demo_context(
            app.state.demo, sleeves=load_instrument_sleeves(app.state.db)
        )
        app.state.ike_limits = IKE_YEARLY_LIMIT_PLN
        app.include_router(demo_api.router)
    app.include_router(pwa.router)
    app.include_router(web_routes.router)
    app.mount("/static", VersionedStaticFiles(directory=settings.static_dir), name="static")
    return app
