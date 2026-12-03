"""Friendly error pages for the browser; the JSON API and probes keep their JSON errors."""

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

JSON_PREFIXES = ("/api", "/health", "/ready", "/metrics")
GENERIC_TITLES = {
    400: "Nieprawidłowe zapytanie",
    403: "Brak dostępu",
    404: "Nie znaleziono strony",
    405: "Ta akcja nie jest dozwolona",
    422: "Nieprawidłowe zapytanie",
}
SERVER_TITLE = "Coś poszło nie tak"
SERVER_TEXT = "Aplikacja nie mogła tego wyświetlić. Dane są bezpieczne, spróbuj ponownie za chwilę."


def wants_html(request: Request) -> bool:
    if request.url.path.startswith(JSON_PREFIXES):
        return False
    return "text/html" in request.headers.get("accept", "") or "HX-Request" in request.headers


def error_page(request: Request, status: int, title: str, text: str) -> Response:
    response: Response = request.app.state.templates.TemplateResponse(
        request,
        "pages/error.html",
        {"active": "", "page_title": title, "status": status, "title": title, "text": text},
        status_code=status,
    )
    return response


def install(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
        if not wants_html(request):
            return await http_exception_handler(request, exc)
        title = GENERIC_TITLES.get(exc.status_code, SERVER_TITLE)
        detail = exc.detail if isinstance(exc.detail, str) and exc.status_code == 404 else ""
        generic = detail in ("", "Not Found")
        text = SERVER_TEXT if exc.status_code >= 500 else "" if generic else detail
        return error_page(
            request, exc.status_code, title, text or "Wróć na pulpit i spróbuj ponownie."
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> Response:
        if not wants_html(request):
            return await request_validation_exception_handler(request, exc)
        return error_page(request, 422, GENERIC_TITLES[422], "Wróć na pulpit i spróbuj ponownie.")

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> Response:
        structlog.get_logger("myportfolio").error("unhandled_error", error=type(exc).__name__)
        if not wants_html(request):
            return Response("Internal Server Error", status_code=500, media_type="text/plain")
        return error_page(request, 500, SERVER_TITLE, SERVER_TEXT)
