"""Application factory. Run with ``uvicorn --factory myportfolio.main:create_app``."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from decimal import Decimal

import structlog
from fastapi import FastAPI, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.gzip import GZipMiddleware

from myportfolio.api import demo as demo_api
from myportfolio.api import health
from myportfolio.config import Settings, get_settings
from myportfolio.db.bootstrap import (
    load_demo_ledger,
    open_database,
    seed_demo,
)
from myportfolio.demo.ledger import build_demo_ledger
from myportfolio.demo.snapshot import load_snapshot
from myportfolio.domain.limits import IKE_YEARLY_LIMIT_PLN
from myportfolio.domain.money import Currency
from myportfolio.observability import domain_metrics
from myportfolio.observability.logging import configure_logging
from myportfolio.observability.metrics import Metrics
from myportfolio.observability.middleware import ObservabilityMiddleware
from myportfolio.services.freshness import RefreshHealth
from myportfolio.web import auto_refresh_job, backup_job, errors, import_screen, pwa
from myportfolio.web import routes as web_routes
from myportfolio.web.display import COOKIE, Display, parse_currency, set_display
from myportfolio.web.refresh import build_portfolio, reload_real_data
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
        refresher = auto_refresh_job.start(app)
        backer = backup_job.start(app)
        yield
        if backer is not None:
            backer.cancel()
            with suppress(asyncio.CancelledError):
                await backer
        if refresher is not None:
            refresher.cancel()
            with suppress(asyncio.CancelledError):
                await refresher
        if hasattr(app.state, "db"):
            app.state.db.dispose()
        structlog.get_logger("myportfolio").info("shutdown")

    app = FastAPI(title="MyPortfolio", version=settings.version, lifespan=lifespan)
    app.state.settings = settings
    app.state.metrics = metrics
    app.state.templates = build_templates(settings.version)
    app.state.dashboard_cache = {}
    app.state.ike_limits = {}
    app.state.refresh_health = RefreshHealth()
    app.state.backup_status = backup_job.BackupStatus()
    metrics.set_domain_source(lambda: domain_metrics.collect(app))
    app.add_middleware(GZipMiddleware, minimum_size=500)

    @app.middleware("http")
    async def display_currency(request: Request, call_next: RequestResponseEndpoint) -> Response:
        """The viewing currency of this request, from the cookie and the current NBP rate."""
        display = Display(Currency.PLN, Decimal(1))
        chosen = parse_currency(request.cookies.get(COOKIE))
        context = getattr(request.app.state, "portfolio", None)
        if chosen is not Currency.PLN and context is not None:
            with suppress(KeyError):
                display = Display(chosen, context.fx.rate_on_or_before(chosen, context.as_of))
        set_display(display)
        return await call_next(request)

    app.add_middleware(ObservabilityMiddleware, metrics=metrics)
    app.include_router(health.router)
    if settings.demo_mode:
        snapshot = load_snapshot()
        generated = build_demo_ledger(snapshot)
        app.state.db = open_database(settings)
        seed_demo(app.state.db, generated)
        app.state.demo = load_demo_ledger(app.state.db)
        app.state.portfolio = build_portfolio(app.state.demo, app.state.db)
        app.state.ike_limits = IKE_YEARLY_LIMIT_PLN
        app.include_router(demo_api.router)
    else:
        try:
            app.state.db = open_database(settings)
        except (OSError, SQLAlchemyError):
            # an unusable data directory must not stop the app: /ready reports it
            structlog.get_logger("myportfolio").error("database_unavailable")
        else:
            app.state.ike_limits = IKE_YEARLY_LIMIT_PLN
            reload_real_data(app)
    errors.install(app)
    app.include_router(pwa.router)
    app.include_router(import_screen.router)
    app.include_router(web_routes.router)
    app.mount("/static", VersionedStaticFiles(directory=settings.static_dir), name="static")
    return app
