"""HTML pages. Thin: they pick a template and pass presentation data."""

import asyncio
from decimal import Decimal
from typing import Annotated
from urllib.parse import parse_qs, quote, urlsplit

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from myportfolio.db.market import update_instrument
from myportfolio.db.repository import clear_targets, save_targets
from myportfolio.db.session import session_scope
from myportfolio.domain.ledger import positions
from myportfolio.domain.portfolio import Sleeve
from myportfolio.services.accounts import (
    build_accounts,
    build_dividends,
    build_fees,
    build_tax,
)
from myportfolio.services.dashboard import (
    DEFAULT_HOLDINGS_PERIOD,
    DEFAULT_PERIOD,
    SLEEVE_META,
    PortfolioContext,
    build_dashboard_data,
    build_holdings_data,
    in_currency,
)
from myportfolio.services.holdings import build_sleeve_page
from myportfolio.services.performance import DEFAULT_PERFORMANCE_PERIOD, build_performance
from myportfolio.services.position import build_position_detail
from myportfolio.web.accounts_view import KIND_LABELS, VIEWS, dividend_chart, parse_view
from myportfolio.web.charts import area_chart, area_series, bar_chart, donut
from myportfolio.web.dashboard_view import PERIODS as PERIODS_OPTIONS
from myportfolio.web.dashboard_view import (
    DashboardView,
    HoldingsView,
    build_dashboard_view,
    build_holdings_view,
)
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
from myportfolio.web.display import (
    COOKIE,
    MAX_AGE,
    current,
    parse_currency,
    safe_next,
)
from myportfolio.web.instruments_view import instrument_rows
from myportfolio.web.performance_view import PERIOD_OPTIONS as PERFORMANCE_OPTIONS
from myportfolio.web.performance_view import PerformanceView, build_performance_view
from myportfolio.web.position_view import build_position_screen
from myportfolio.web.refresh import HOLDINGS_CACHE, PERFORMANCE_CACHE, refresh_portfolio
from myportfolio.web.settings_view import (
    TARGET_SLEEVES,
    assumptions,
    data_sources,
    parse_percent,
    target_fields,
)
from myportfolio.web.sleeves_view import SleeveScreen, build_sleeve_screen, parse_sleeve

router = APIRouter(include_in_schema=False)


def _render(request: Request, template: str, **context: object) -> HTMLResponse:
    response: HTMLResponse = request.app.state.templates.TemplateResponse(
        request, template, context
    )
    return response


def _portfolio(request: Request) -> PortfolioContext | None:
    """The portfolio measured in the currency this request views it in."""
    context = getattr(request.app.state, "portfolio", None)
    return None if context is None else in_currency(context, current())


PeriodQuery = Annotated[str, Query(pattern="^(1D|1W|1M|3M|1Y|YTD|ALL)$")]


def _dashboard_view(request: Request, period: str) -> DashboardView | None:
    """The dashboard from the engine, or ``None`` when there is no data to show yet.

    The demo ledger never changes while the app runs, so each period is computed once."""
    context = _portfolio(request)
    if context is None:
        return None
    cache: dict[tuple[str, str], DashboardView] = request.app.state.dashboard_cache
    key = (period, current().value)  # the view holds already formatted amounts
    if key not in cache:
        cache[key] = build_dashboard_view(build_dashboard_data(context, period))
    return cache[key]


def _holdings_view(request: Request, period: str) -> HoldingsView | None:
    context = _portfolio(request)
    if context is None:
        return None
    cache = request.app.state.dashboard_cache
    key = (HOLDINGS_CACHE + period, current().value)
    if key not in cache:
        cache[key] = build_holdings_view(build_holdings_data(context, period))
    view: HoldingsView = cache[key]
    return view


UNIT_COOKIE = "compare_unit"  # the comparison chart: percentages or money
UnitQuery = Annotated[str | None, Query(pattern="^(pct|money)$")]


def _unit(request: Request) -> str:
    return "money" if request.cookies.get(UNIT_COOKIE) == "money" else "pct"


PerformanceQuery = Annotated[str, Query(pattern="^(1M|3M|6M|1Y|YTD|ALL)$")]


def _performance_view(request: Request, period: str) -> PerformanceView | None:
    context = _portfolio(request)
    if context is None:
        return None
    cache = request.app.state.dashboard_cache
    key = (PERFORMANCE_CACHE + period, current().value)
    if key not in cache:
        cache[key] = build_performance_view(build_performance(context, period))
    view: PerformanceView = cache[key]
    return view


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, period: PeriodQuery = DEFAULT_PERIOD) -> HTMLResponse:
    return _render(
        request,
        "pages/dashboard.html",
        active="dashboard",
        page_title="Pulpit",
        view=_dashboard_view(request, period),
        periods=PERIODS_OPTIONS,
        holdings=_holdings_view(request, DEFAULT_HOLDINGS_PERIOD),
        performance=_performance_view(request, DEFAULT_PERFORMANCE_PERIOD),
        performance_periods=PERFORMANCE_OPTIONS,
        unit=_unit(request),
    )


@router.get("/partials/dashboard", response_class=HTMLResponse)
async def dashboard_partial(request: Request, period: PeriodQuery = DEFAULT_PERIOD) -> HTMLResponse:
    """The value and sleeve cards for htmx period switches (simulated latency in demo mode)."""
    settings = request.app.state.settings
    if settings.demo_mode:
        await asyncio.sleep(settings.demo_latency_ms / 1000)
    view = _dashboard_view(request, period)
    template = "partials/hero_update.html" if view else "partials/dashboard_empty.html"
    return _render(request, template, view=view, periods=PERIODS_OPTIONS)


@router.get("/m", response_class=HTMLResponse)
async def mobile(request: Request) -> HTMLResponse:
    """The phone screen's shell: no figures in it, so the service worker may keep it."""
    return _render(request, "pages/mobile.html")


@router.get("/partials/mobile", response_class=HTMLResponse)
async def mobile_partial(request: Request, period: PeriodQuery = DEFAULT_PERIOD) -> HTMLResponse:
    """What the phone screen shows: value, sleeves and holdings for one period."""
    view = _dashboard_view(request, period)
    holdings = _holdings_view(request, period)
    if view is None or holdings is None:
        return _render(request, "partials/dashboard_empty.html")
    return _render(
        request, "partials/mobile.html", view=view, holdings=holdings, periods=PERIODS_OPTIONS
    )


@router.get("/partials/holdings", response_class=HTMLResponse)
async def holdings_partial(
    request: Request, period: PeriodQuery = DEFAULT_HOLDINGS_PERIOD
) -> HTMLResponse:
    """The list of holdings for its own period switch."""
    view = _holdings_view(request, period)
    if view is None:
        return _render(request, "partials/dashboard_empty.html")
    return _render(request, "partials/holdings.html", holdings=view, periods=PERIODS_OPTIONS)


@router.get("/partials/performance", response_class=HTMLResponse)
async def performance_partial(
    request: Request,
    period: PerformanceQuery = DEFAULT_PERFORMANCE_PERIOD,
    unit: UnitQuery = None,
) -> HTMLResponse:
    """The result-over-time card for its own period and unit switches."""
    view = _performance_view(request, period)
    if view is None:
        return _render(request, "partials/dashboard_empty.html")
    response = _render(
        request,
        "partials/performance.html",
        performance=view,
        performance_periods=PERFORMANCE_OPTIONS,
        unit=unit or _unit(request),
    )
    if unit:
        response.set_cookie(UNIT_COOKIE, unit, max_age=MAX_AGE, samesite="lax")
    return response


@router.get("/sleeves", response_class=HTMLResponse)
async def sleeves(request: Request, sleeve: str = "core") -> HTMLResponse:
    try:
        selected = parse_sleeve(sleeve)
    except KeyError:
        raise HTTPException(status_code=404, detail="Nie ma takiego portfela") from None
    context = _portfolio(request)
    screen: SleeveScreen | None = None
    if context is not None:
        screen = build_sleeve_screen(build_sleeve_page(context, selected))
    return _render(
        request, "pages/sleeves.html", active="sleeves", page_title="Portfele", screen=screen
    )


@router.get("/positions/{account_id}/{symbol}", response_class=HTMLResponse)
async def position(request: Request, account_id: str, symbol: str) -> HTMLResponse:
    context = _portfolio(request)
    detail = build_position_detail(context, account_id, symbol) if context else None
    if context is None or detail is None:
        raise HTTPException(status_code=404, detail="Nie ma takiej pozycji")
    held = {a for (a, s) in positions(context.entries) if s == symbol}
    also_in = [(a.id, a.name) for a in context.accounts if a.id in held]
    return _render(
        request,
        "pages/position.html",
        also_in=also_in,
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
    context = _portfolio(request)
    data: dict[str, object] = {}
    if context is not None:
        if selected == "overview":
            data["accounts"] = build_accounts(context, request.app.state.ike_limits)
        elif selected == "dividends":
            dividends = build_dividends(context)
            data["dividends"] = dividends
            data["chart"] = dividend_chart(dividends)
        elif selected == "fees":
            data["fees"] = build_fees(context)
        else:
            data["tax"] = build_tax(request.app.state.portfolio)  # tax is always in PLN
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


def _settings_page(
    request: Request,
    *,
    typed: dict[str, str] | None = None,
    saved: bool = False,
    error: str | None = None,
    status: int = 200,
) -> HTMLResponse:
    settings = request.app.state.settings
    demo = getattr(request.app.state, "demo", None)
    context = getattr(request.app.state, "portfolio", None)
    view = _dashboard_view(request, DEFAULT_PERIOD)
    values = (
        {s: row.value.amount for s, row in zip(SLEEVE_META, view.sleeves, strict=True)}
        if view
        else {}
    )
    base = sum((v for s, v in values.items() if s is not Sleeve.CONTRACTS), Decimal(0))
    current: dict[Sleeve, Decimal] = {
        s: v / base * 100 for s, v in values.items() if s is not Sleeve.CONTRACTS and base
    }
    response = _render(
        request,
        "pages/settings.html",
        active="settings",
        page_title="Ustawienia",
        sources=data_sources(settings),
        assumptions=assumptions(),
        demo=demo,
        settings=settings,
        target_fields=target_fields(context.targets if context else {}, current, typed)
        if context
        else (),
        targets_saved=saved,
        targets_error=error,
    )
    response.status_code = status
    return response


@router.get("/display")
async def choose_display_currency(
    currency: str = "PLN", back: Annotated[str, Query(alias="next")] = "/"
) -> Response:
    """Remember the currency results are shown in (a preference cookie, nothing sensitive)."""
    response = RedirectResponse(safe_next(back), status_code=303)
    response.set_cookie(COOKIE, parse_currency(currency).value, max_age=MAX_AGE, samesite="lax")
    return response


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request, saved: bool = False) -> HTMLResponse:
    return _settings_page(request, saved=saved)


@router.post("/settings/targets")
async def update_targets_route(request: Request) -> Response:
    if not _same_origin(request):
        raise HTTPException(status_code=403, detail="cross-site request")
    engine = getattr(request.app.state, "db", None)
    if engine is None or not hasattr(request.app.state, "portfolio"):
        raise HTTPException(status_code=404)
    form = parse_qs((await request.body()).decode("utf-8", "replace"))
    typed = {s.value: form.get(s.value, [""])[0] for s in TARGET_SLEEVES}
    try:
        with session_scope(engine) as session:
            if "clear" in form:
                clear_targets(session)
            else:
                save_targets(session, {key: parse_percent(text) for key, text in typed.items()})
    except ValueError as error:
        return _settings_page(request, typed=typed, error=str(error), status=422)
    refresh_portfolio(request.app)
    return RedirectResponse("/settings?saved=true#h-targets", status_code=303)


def _instruments_page(
    request: Request, *, saved: str | None = None, error: str | None = None, status: int = 200
) -> HTMLResponse:
    demo = getattr(request.app.state, "demo", None)
    rows = (
        instrument_rows(
            demo.snapshot, {s: i.sleeve for s, i in request.app.state.portfolio.instruments.items()}
        )
        if demo
        else ()
    )
    response = _render(
        request,
        "pages/instruments.html",
        active="settings",
        page_title="Instrumenty",
        rows=rows,
        saved=saved,
        error=error,
    )
    response.status_code = status
    return response


@router.get("/instruments", response_class=HTMLResponse)
async def instruments(request: Request, saved: str | None = None) -> HTMLResponse:
    return _instruments_page(request, saved=saved)


def _same_origin(request: Request) -> bool:
    """Reject cross-site form posts: the app has no login, so the Origin check is the guard."""
    origin = request.headers.get("origin")
    return origin is None or urlsplit(origin).netloc == request.headers.get("host")


@router.post("/instruments/{symbol}")
async def update_instrument_route(request: Request, symbol: str) -> Response:
    if not _same_origin(request):
        raise HTTPException(status_code=403, detail="cross-site request")
    engine = getattr(request.app.state, "db", None)
    if engine is None:
        raise HTTPException(status_code=404)
    form = parse_qs((await request.body()).decode("utf-8", "replace"))
    try:
        # the Crypto tick wins over the select; unticking falls back to the select (Core/Satellite)
        sleeve = Sleeve.CRYPTO if "crypto" in form else Sleeve(form.get("sleeve", [""])[0])
    except ValueError:
        return _instruments_page(request, error="Nieznany portfel.", status=422)
    try:
        with session_scope(engine) as session:
            update_instrument(session, symbol, sleeve, form.get("provider_symbol", [""])[0])
    except KeyError:
        raise HTTPException(status_code=404) from None
    except ValueError as error:
        return _instruments_page(request, error=str(error), status=422)
    refresh_portfolio(request.app)
    return RedirectResponse(f"/instruments?saved={quote(symbol)}", status_code=303)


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
