"""HTML pages. Thin: they pick a template and pass presentation data."""

from fastapi import APIRouter, Request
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

router = APIRouter(include_in_schema=False)


def _render(request: Request, template: str, **context: object) -> HTMLResponse:
    response: HTMLResponse = request.app.state.templates.TemplateResponse(
        request, template, context
    )
    return response


def _placeholder(request: Request, key: str, title: str) -> HTMLResponse:
    return _render(request, "pages/placeholder.html", active=key, page_title=title)


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    return _placeholder(request, "dashboard", "Pulpit")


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
