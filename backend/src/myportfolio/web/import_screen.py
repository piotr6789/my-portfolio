"""The Import screen: read the statements in ``data/imports`` and refresh prices (real mode)."""

from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from myportfolio.providers.yahoo import YahooClient
from myportfolio.services.importing import import_directory, load_report
from myportfolio.services.listing_currency import confirm_listings
from myportfolio.services.market_refresh import MarketReport, refresh_market
from myportfolio.services.market_sources import build_fx_source, build_sources
from myportfolio.web.refresh import reload_real_data

router = APIRouter()
IMPORT_DIR = "imports"
CACHE_DIR = "cache/providers"


def import_directory_path(request: Request) -> Path:
    return Path(request.app.state.settings.data_dir) / IMPORT_DIR


def _real_engine(request: Request) -> object:
    if request.app.state.settings.demo_mode:
        raise HTTPException(status_code=404)
    return request.app.state.db


def _same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == request.headers.get("host")


def _describe_market(report: MarketReport | None) -> dict[str, object] | None:
    if report is None:
        return None
    return {
        "priced": report.priced,
        "failed": report.failed,
        "as_of": report.as_of,
        "live": report.live,
        "fx_error": report.fx_error,
    }


@router.get("/import", response_class=HTMLResponse)
async def import_page(request: Request, done: str = "") -> HTMLResponse:
    state = request.app.state
    real = not state.settings.demo_mode
    report = load_report(state.db) if real else None
    response: HTMLResponse = state.templates.TemplateResponse(
        request,
        "pages/import.html",
        {
            "active": "settings",
            "page_title": "Import",
            "real": real,
            "report": report,
            "directory": f"{state.settings.data_dir}/{IMPORT_DIR}",
            "loaded": hasattr(state, "demo"),
            "market": getattr(state, "last_market_report", None),
            "done": done,
            "has_keys": state.settings.twelve_data_api_key is not None,
            "auto": state.settings.auto_refresh,
            "minutes": state.settings.refresh_minutes,
            "now": datetime.now(UTC),
        },
    )
    return response


@router.post("/import/run")
def run_import(request: Request) -> Response:
    if not _same_origin(request):
        raise HTTPException(status_code=403, detail="cross-site request")
    engine = _real_engine(request)
    directory = import_directory_path(request)
    directory.mkdir(parents=True, exist_ok=True)
    import_directory(engine, directory)  # type: ignore[arg-type]
    if request.app.state.settings.yahoo_history:
        with httpx.Client(timeout=30.0) as http:
            confirm_listings(
                engine,  # type: ignore[arg-type]
                YahooClient(http),
                build_fx_source(http),
                directory,
                datetime.now(UTC).date(),
            )
    reload_real_data(request.app)
    return RedirectResponse("/import?done=import", status_code=303)


@router.post("/import/prices")
def refresh_prices(request: Request) -> Response:
    if not _same_origin(request):
        raise HTTPException(status_code=403, detail="cross-site request")
    engine = _real_engine(request)
    settings = request.app.state.settings
    with httpx.Client(timeout=30.0) as http:
        report = refresh_market(
            engine,  # type: ignore[arg-type]
            build_sources(settings, http),
            build_fx_source(http),
            datetime.now(UTC).date(),
            Path(settings.data_dir) / CACHE_DIR,
        )
    request.app.state.last_market_report = _describe_market(report)
    health = request.app.state.refresh_health
    if report.priced:
        health.ok(datetime.now(UTC))
    if report.error_kind is not None:
        health.failed(report.error_kind, datetime.now(UTC))
    request.app.state.metrics.refresh_runs.labels(
        kind="manual", outcome="error" if report.error_kind is not None else "ok"
    ).inc()
    reload_real_data(request.app)
    return RedirectResponse("/import?done=prices", status_code=303)
