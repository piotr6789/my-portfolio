"""HTML pages. Thin: they pick a template and pass presentation data."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from myportfolio.services.accounts import build_accounts, build_dividends, build_fees
from myportfolio.services.dashboard import DEFAULT_PERIOD, build_dashboard_data
from myportfolio.services.holdings import build_sleeve_page
from myportfolio.services.position import build_position_detail
from myportfolio.web.accounts_view import KIND_LABELS, VIEWS, dividend_chart, parse_view
from myportfolio.web.charts import area_chart, area_series, bar_chart, donut
from myportfolio.web.dashboard_view import PERIODS as PERIODS_OPTIONS
from myportfolio.web.dashboard_view import DashboardView, build_dashboard_view
from myportfolio.web.design_gallery import (
    DIVIDENDS,
    DONUT_LABELS,
    DONUT_TONES,
    DONUT_VALUES,
    MONTHS,
    PERIODS,
    SAMPLE_POSITIONS,
    color_token_names,
    sample_value_series,
)
from myportfolio.web.instruments_view import instrument_rows
from myportfolio.web.position_view import build_position_screen
from myportfolio.web.settings_view import assumptions, data_sources
from myportfolio.web.sleeves_view import SleeveScreen, build_sleeve_screen, parse_sleeve

router = APIRouter(include_in_schema=False)


def _render(request: Request, template: str, **context: object) -> HTMLResponse:
    response: HTMLResponse = request.app.state.templates.TemplateResponse(
        request, template, context
    )
    return response


PeriodQuery = Annotated[str, Query(pattern="^(1D|1W|1M|3M|1Y)$")]


def _dashboard_view(request: Request, period: str) -> DashboardView | None:
    """The dashboard from the engine, or ``None`` when there is no data to show yet.

    The demo ledger never changes while the app runs, so each period is computed once."""
    context = getattr(request.app.state, "portfolio", None)
    if context is None:
        return None
    cache: dict[str, DashboardView] = request.app.state.dashboard_cache
    if period not in cache:
        cache[period] = build_dashboard_view(build_dashboard_data(context, period))
    return cache[period]


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, period: PeriodQuery = DEFAULT_PERIOD) -> HTMLResponse:
    return _render(
        request,
        "pages/dashboard.html",
        active="dashboard",
        page_title="Pulpit",
        view=_dashboard_view(request, period),
        periods=PERIODS_OPTIONS,
    )


@router.get("/partials/dashboard", response_class=HTMLResponse)
async def dashboard_partial(request: Request, period: PeriodQuery = DEFAULT_PERIOD) -> HTMLResponse:
    """Dashboard body for htmx period switches (with a simulated latency in demo mode)."""
    await asyncio.sleep(request.app.state.settings.demo_latency_ms / 1000)
    view = _dashboard_view(request, period)
    template = "partials/dashboard_content.html" if view else "partials/dashboard_empty.html"
    return _render(request, template, view=view, periods=PERIODS_OPTIONS)


@router.get("/sleeves", response_class=HTMLResponse)
async def sleeves(request: Request, sleeve: str = "core") -> HTMLResponse:
    try:
        selected = parse_sleeve(sleeve)
    except KeyError:
        raise HTTPException(status_code=404, detail="Nie ma takiego portfela") from None
    context = getattr(request.app.state, "portfolio", None)
    screen: SleeveScreen | None = None
    if context is not None:
        screen = build_sleeve_screen(build_sleeve_page(context, selected))
    return _render(
        request, "pages/sleeves.html", active="sleeves", page_title="Portfele", screen=screen
    )


@router.get("/positions/{account_id}/{symbol}", response_class=HTMLResponse)
async def position(request: Request, account_id: str, symbol: str) -> HTMLResponse:
    context = getattr(request.app.state, "portfolio", None)
    detail = build_position_detail(context, account_id, symbol) if context else None
    if detail is None:
        raise HTTPException(status_code=404, detail="Nie ma takiej pozycji")
    return _render(
        request,
        "pages/position.html",
        active="sleeves",
        page_title=f"{symbol} · {detail.name}",
        screen=build_position_screen(detail),
    )


@router.get("/accounts", response_class=HTMLResponse)
async def accounts(request: Request, view: str = "overview") -> HTMLResponse:
    try:
        selected = parse_view(view)
    except KeyError:
        raise HTTPException(status_code=404, detail="Nie ma takiego widoku") from None
    context = getattr(request.app.state, "portfolio", None)
    data: dict[str, object] = {}
    if context is not None:
        if selected == "overview":
            data["accounts"] = build_accounts(context, request.app.state.ike_limits)
        elif selected == "dividends":
            dividends = build_dividends(context)
            data["dividends"] = dividends
            data["chart"] = dividend_chart(dividends)
        else:
            data["fees"] = build_fees(context)
    return _render(
        request,
        "pages/accounts.html",
        active="accounts",
        page_title="Konta",
        views=VIEWS,
        selected=selected,
        kind_labels=KIND_LABELS,
        has_data=context is not None,
        **data,
    )


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request) -> HTMLResponse:
    settings = request.app.state.settings
    demo = getattr(request.app.state, "demo", None)
    return _render(
        request,
        "pages/settings.html",
        active="settings",
        page_title="Ustawienia",
        sources=data_sources(settings),
        assumptions=assumptions(),
        demo=demo,
        settings=settings,
    )


@router.get("/import", response_class=HTMLResponse)
async def import_page(request: Request) -> HTMLResponse:
    return _render(request, "pages/import.html", active="settings", page_title="Import")


@router.get("/instruments", response_class=HTMLResponse)
async def instruments(request: Request) -> HTMLResponse:
    demo = getattr(request.app.state, "demo", None)
    rows = (
        instrument_rows(
            demo.snapshot, {s: i.sleeve for s, i in request.app.state.portfolio.instruments.items()}
        )
        if demo
        else ()
    )
    return _render(
        request,
        "pages/instruments.html",
        active="settings",
        page_title="Instrumenty",
        rows=rows,
    )


@router.get("/design", response_class=HTMLResponse)
async def design_gallery(request: Request) -> HTMLResponse:
    settings = request.app.state.settings
    labels, values, texts = sample_value_series()
    area = area_chart(values)
    return _render(
        request,
        "pages/design.html",
        active="design",
        page_title="Biblioteka komponentów",
        tokens=color_token_names(settings.static_dir / "css" / "tokens.css"),
        periods=PERIODS,
        positions=SAMPLE_POSITIONS,
        donut_geo=donut(DONUT_VALUES, tones=DONUT_TONES),
        donut_labels=DONUT_LABELS,
        area_geo=area,
        area_series=area_series(area, labels, texts),
        bars=bar_chart(DIVIDENDS),
        months=MONTHS,
    )
