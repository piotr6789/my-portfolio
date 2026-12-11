"""Installable-app plumbing: web manifest, service worker (served from the root so its scope
covers the whole app) and the offline page."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

router = APIRouter()

MANIFEST = {
    "name": "MyPortfolio",
    "short_name": "Portfolio",
    "description": "Prywatny podgląd portfela inwestycyjnego",
    "lang": "pl",
    "start_url": "/m",
    "scope": "/",
    "display": "standalone",
    "background_color": "#0D0E1A",
    "theme_color": "#0D0E1A",
    "shortcuts": [{"name": "Pulpit", "url": "/"}],
    "icons": [
        {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
        {
            "src": "/static/icons/maskable-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "maskable",
        },
    ],
}


@router.get("/manifest.webmanifest", include_in_schema=False)
async def manifest() -> JSONResponse:
    return JSONResponse(
        MANIFEST,
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/sw.js", include_in_schema=False)
async def service_worker(request: Request) -> Response:
    settings = request.app.state.settings
    source = (settings.static_dir / "js" / "sw.js").read_text(encoding="utf-8")
    return Response(
        source.replace("__VERSION__", settings.version),
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


@router.get("/offline", response_class=HTMLResponse, include_in_schema=False)
async def offline(request: Request) -> HTMLResponse:
    templates = request.app.state.templates
    response: HTMLResponse = templates.TemplateResponse(
        request, "pages/offline.html", {"page_title": "Brak połączenia"}
    )
    return response
