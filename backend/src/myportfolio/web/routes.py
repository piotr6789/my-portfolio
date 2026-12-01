"""HTML pages. Thin: they pick a template and pass presentation data."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse

from myportfolio.web.charts import area_chart, area_series, bar_chart, donut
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
from myportfolio.web.prototype_data import DEFAULT_PERIOD, build_dashboard
from myportfolio.web.prototype_data import PERIODS as PERIODS_OPTIONS

router = APIRouter(include_in_schema=False)


def _render(request: Request, template: str, **context: object) -> HTMLResponse:
    response: HTMLResponse = request.app.state.templates.TemplateResponse(
        request, template, context
    )
    return response


def _placeholder(request: Request, key: str, title: str) -> HTMLResponse:
    return _render(request, "pages/placeholder.html", active=key, page_title=title)


PeriodQuery = Annotated[str, Query(pattern="^(1D|1W|1M|3M|1Y)$")]


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, period: PeriodQuery = DEFAULT_PERIOD) -> HTMLResponse:
    return _render(
        request,
        "pages/dashboard.html",
        active="dashboard",
        page_title="Pulpit",
        view=build_dashboard(period),
        periods=PERIODS_OPTIONS,
    )


@router.get("/partials/dashboard", response_class=HTMLResponse)
async def dashboard_partial(request: Request, period: PeriodQuery = DEFAULT_PERIOD) -> HTMLResponse:
    """Dashboard body for htmx period switches (simulated latency in the prototype)."""
    await asyncio.sleep(request.app.state.settings.demo_latency_ms / 1000)
    return _render(
        request,
        "partials/dashboard_content.html",
        view=build_dashboard(period),
        periods=PERIODS_OPTIONS,
    )


@router.get("/sleeves", response_class=HTMLResponse)
async def sleeves(request: Request) -> HTMLResponse:
    return _placeholder(request, "sleeves", "Portfele")


@router.get("/accounts", response_class=HTMLResponse)
async def accounts(request: Request) -> HTMLResponse:
    return _placeholder(request, "accounts", "Konta")


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request) -> HTMLResponse:
    return _placeholder(request, "settings", "Ustawienia")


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
