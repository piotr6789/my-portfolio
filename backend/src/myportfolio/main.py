"""Application factory. Run with ``uvicorn --factory myportfolio.main:create_app``."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI

from myportfolio.api import health
from myportfolio.config import Settings, get_settings
from myportfolio.observability.logging import configure_logging
from myportfolio.observability.metrics import Metrics
from myportfolio.observability.middleware import ObservabilityMiddleware


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    metrics = Metrics(version=settings.version)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        configure_logging(settings.log_level, json_logs=settings.log_json)
        structlog.get_logger("myportfolio").info(
            "startup", env=settings.env, version=settings.version, demo_mode=settings.demo_mode
        )
        yield
        structlog.get_logger("myportfolio").info("shutdown")

    app = FastAPI(title="MyPortfolio", version=settings.version, lifespan=lifespan)
    app.state.settings = settings
    app.state.metrics = metrics
    app.add_middleware(ObservabilityMiddleware, metrics=metrics)
    app.include_router(health.router)
    return app
