"""HTML pages. Thin: they pick a template and pass presentation data."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from myportfolio.web.design_gallery import PERIODS, SAMPLE_POSITIONS, color_token_names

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
    return _render(
        request,
        "pages/design.html",
        active="design",
        page_title="Biblioteka komponentów",
        tokens=color_token_names(settings.static_dir / "css" / "tokens.css"),
        periods=PERIODS,
        positions=SAMPLE_POSITIONS,
    )
