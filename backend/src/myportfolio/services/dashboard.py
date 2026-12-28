"""Dashboard data: everything the home screen shows, computed by the calculation engine.

The service takes an abstract ``PortfolioContext`` (ledger entries, instruments, prices, FX) so it
works the same on demo data and, later, on real data. It returns plain numbers; turning them into
charts and text is the web layer's job.

Semantics shown on screen:
* the headline change is the period's result without deposits and withdrawals, so adding money
  never looks like a gain; its percentage is simply that result over the money put to work (the
  starting value plus what was paid in, less what was taken out);
* the money-weighted return (the investor's) and the time-weighted one (the portfolio's), see
  ``domain/performance.py``, are shown only on request;
* a holding is one instrument across all accounts; its row shows what it earned in the period
  chosen on that card (``domain/holding_results.py``), its donut slice the result since it opened;
  both count from the last time the instrument was bought after being sold completely;
* a sleeve's result follows the period chosen on the value card, including what was sold in it;
  for the whole period it is the lifetime result. Its percentage is over the money put into the
  sleeve (``domain/lifetime.py``; none for futures).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal

from myportfolio.domain.futures import replay_futures
from myportfolio.domain.fx import FxRates, InCurrency, rate_before
from myportfolio.domain.holding_results import (
    PeriodResult,
    results_by_symbol,
    results_of_current_positions,
)
from myportfolio.domain.income import dividend_summary
from myportfolio.domain.ledger import (
    Account,
    AnyEntry,
    Buy,
    Deposit,
    FutureTrade,
    Withdrawal,
)
from myportfolio.domain.lifetime import lifetime_by_sleeve, return_on_money_put_in
from myportfolio.domain.lots import replay_lots
from myportfolio.domain.money import Currency, Money
from myportfolio.domain.performance import (
    Benchmark,
    Return,
    cut_days,
    money_weighted_return,
    time_weighted_return,
    time_weighted_series,
)
from myportfolio.domain.portfolio import (
    InstrumentInfo,
    PortfolioValuation,
    PriceSource,
    Sleeve,
    SleeveSummary,
    value_portfolio,
)
from myportfolio.domain.targets import TargetGap, target_gap

ZERO = Decimal(0)
PERIOD_KEYS = ("1D", "1W", "1M", "3M", "1Y", "YTD", "ALL")
DEFAULT_PERIOD = "1M"
DEFAULT_HOLDINGS_PERIOD = "ALL"
PERIOD_DAYS = {"1D": 1, "1W": 7, "1M": 30, "3M": 90, "1Y": 365}
_SAMPLE_STEP_DAYS = {"1D": 1, "1W": 1, "1M": 1, "3M": 2, "1Y": 7}
MIN_CHART_DAYS = 7
OPEN_PERIOD_POINTS = 60  # a chart of any length stays about this detailed
SLEEVE_META = {
    Sleeve.CORE: ("Core", "ETF", 1),
    Sleeve.SATELLITE: ("Satellite", "Akcje", 2),
    Sleeve.CRYPTO: ("Crypto", "Krypto", 3),
    Sleeve.CONTRACTS: ("Kontrakty", "Futures", 5),
}


@dataclass(frozen=True)
class PortfolioContext:
    entries: Sequence[AnyEntry]
    accounts: Sequence[Account]
    instruments: Mapping[str, InstrumentInfo]
    prices: PriceSource
    fx: FxRates
    as_of: date
    targets: Mapping[Sleeve, Decimal] = field(default_factory=dict)  # percent, may be empty
    approximate_history: tuple[str, ...] = ()  # instruments without full price history
    benchmarks: Mapping[str, Benchmark] = field(default_factory=dict)  # market indices


def in_currency(ctx: PortfolioContext, currency: Currency) -> PortfolioContext:
    """The same portfolio measured in ``currency``: every ``*_pln`` figure comes out in it."""
    if currency is Currency.PLN:
        return ctx
    return replace(ctx, fx=InCurrency(ctx.fx, currency))


@dataclass(frozen=True)
class PositionRow:
    account_id: str
    symbol: str
    name: str
    kind: str
    sleeve: Sleeve
    value_pln: Decimal  # futures: the unrealized result (their contribution to equity)
    weight: Decimal
    period_return_pct: Decimal | None  # price move in PLN over the period


@dataclass(frozen=True)
class HoldingRow:
    """One instrument, summed over every account that holds it."""

    symbol: str
    name: str
    kind: str
    account_id: str  # the account with the largest part: where its detail page opens
    value_pln: Decimal  # futures: the unrealized result
    weight: Decimal
    return_pct: Decimal | None  # since purchase
    pl_pln: Decimal  # since purchase
    price: Money | None = None  # per unit as quoted, in the instrument's own currency
    quantity: Decimal | None = None  # units held, summed over accounts (futures: contracts)


@dataclass(frozen=True)
class SleeveRow:
    sleeve: Sleeve
    name: str
    caption: str
    tone: int
    value_pln: Decimal
    weight: Decimal
    unrealized_pl_pln: Decimal
    return_on_cost_pct: Decimal | None
    exposure_pln: Decimal | None  # futures only: the notional
    gap: TargetGap | None = None  # versus the owner's target, when one is set
    lifetime_pl_pln: Decimal = ZERO
    lifetime_return_pct: Decimal | None = None
    period_pl_pln: Decimal = ZERO  # over the period chosen on the value card
    period_return_pct: Decimal | None = None


@dataclass(frozen=True)
class AccountRow:
    account_id: str
    name: str
    value_pln: Decimal
    weight: Decimal


@dataclass(frozen=True)
class DashboardData:
    period: str
    as_of: date
    start: date
    total_pln: Decimal
    change_pln: Decimal
    paid_in_return_pct: Decimal | None  # the result over the money put in
    investor_return: Return | None  # money-weighted
    portfolio_return: Return | None  # time-weighted
    series: tuple[tuple[date, Decimal], ...]
    cash_pln: Decimal
    sleeves: tuple[SleeveRow, ...]
    positions: tuple[PositionRow, ...]  # spot positions and futures, largest first
    accounts: tuple[AccountRow, ...]
    dividends_by_month: tuple[tuple[date, Decimal], ...]  # last 12 months, net, zeros included
    dividends_net_12m_pln: Decimal
    margin_pln: Decimal
    approximate_history: tuple[str, ...] = ()
    holdings: tuple[HoldingRow, ...] = ()  # largest first


def _holdings(now: PortfolioValuation) -> tuple[HoldingRow, ...]:
    rows = []
    for symbol in dict.fromkeys(p.symbol for p in now.positions):
        parts = [p for p in now.positions if p.symbol == symbol]  # largest first already
        value = sum((p.value_pln for p in parts), ZERO)
        cost = sum((p.cost_pln for p in parts), ZERO)
        rows.append(
            HoldingRow(
                symbol,
                parts[0].name,
                parts[0].kind,
                parts[0].account_id,
                value,
                sum((p.weight for p in parts), ZERO),
                (value - cost) / cost * 100 if cost else None,
                value - cost,
                Money(parts[0].price, parts[0].currency),
                sum((p.quantity for p in parts), ZERO),
            )
        )
    rows += [
        HoldingRow(
            f.symbol,
            f.name,
            "future",
            f.account_id,
            f.unrealized_pl_pln,
            f.weight,
            None,
            f.unrealized_pl_pln,
            None,
            Decimal(f.contracts),
        )
        for f in now.futures
    ]
    return tuple(sorted(rows, key=lambda r: (-r.value_pln, r.symbol)))


@dataclass(frozen=True)
class HoldingResultRow:
    holding: HoldingRow
    gain_pln: Decimal  # over the chosen period
    return_pct: Decimal | None


@dataclass(frozen=True)
class HoldingsData:
    period: str
    rows: tuple[HoldingResultRow, ...]  # largest first


def build_holdings_data(ctx: PortfolioContext, period: str) -> HoldingsData:
    if period not in PERIOD_KEYS:
        raise ValueError(f"unknown period {period!r}")

    def holdings(day: date) -> tuple[HoldingRow, ...]:
        return _holdings(
            value_portfolio(ctx.entries, ctx.accounts, ctx.instruments, ctx.prices, ctx.fx, day)
        )

    start = period_start(period, ctx.as_of, ctx.entries)
    now = holdings(ctx.as_of)
    results = _position_results(ctx, holdings(start), now, start)
    return HoldingsData(
        period,
        tuple(
            HoldingResultRow(h, results[h.symbol].gain, results[h.symbol].return_pct) for h in now
        ),
    )


def _sleeve_periods(
    ctx: PortfolioContext, start: date, opening: PortfolioValuation, closing: PortfolioValuation
) -> dict[Sleeve, tuple[Decimal, Decimal | None]]:
    """Each sleeve's result and return after ``start``, instruments sold meanwhile included."""
    before = {h.symbol: h.value_pln for h in _holdings(opening)}
    after = {h.symbol: h.value_pln for h in _holdings(closing)}
    named = {getattr(e, "symbol", None) for e in ctx.entries if e.on <= ctx.as_of}
    traded = [symbol for symbol in ctx.instruments if symbol in named]
    results = results_by_symbol(
        ctx.entries,
        ctx.fx,
        before,
        {symbol: after.get(symbol, ZERO) for symbol in traded},
        start,
        ctx.as_of,
    )
    periods = {}
    for sleeve in Sleeve:
        mine = [r for s, r in results.items() if ctx.instruments[s].sleeve is sleeve]
        gain = sum((r.gain for r in mine), ZERO)
        value = closing.by_sleeve[sleeve].value_pln
        percent = None if sleeve is Sleeve.CONTRACTS else return_on_money_put_in(gain, value)
        periods[sleeve] = (gain, percent)
    return periods


def _position_results(
    ctx: PortfolioContext,
    opening: tuple[HoldingRow, ...],
    closing: tuple[HoldingRow, ...],
    start: date,
) -> dict[str, PeriodResult]:
    return results_of_current_positions(
        ctx.entries,
        ctx.fx,
        {h.symbol: h.value_pln for h in opening},
        {h.symbol: h.value_pln for h in closing},
        start,
        ctx.as_of,
    )


def _since_opened(ctx: PortfolioContext, rows: tuple[HoldingRow, ...]) -> tuple[HoldingRow, ...]:
    """The rows with the result of each current position since it was opened."""
    results = _position_results(ctx, (), rows, period_start("ALL", ctx.as_of, ctx.entries))
    return tuple(
        replace(r, pl_pln=results[r.symbol].gain, return_pct=results[r.symbol].return_pct)
        for r in rows
    )


def sleeve_gap(
    targets: Mapping[Sleeve, Decimal],
    sleeve: Sleeve,
    by_sleeve: Mapping[Sleeve, SleeveSummary],
) -> TargetGap | None:
    """The gap of Core or Satellite to its target, as a share of the securities capital.

    Contracts have no target: their value is only the unrealized result, not committed capital,
    so a share of the portfolio would say nothing about how much is invested in them. Once any
    target is set, a sleeve without one counts as a 0% target."""
    if not targets or sleeve is Sleeve.CONTRACTS:
        return None
    base = sum((s.value_pln for k, s in by_sleeve.items() if k is not Sleeve.CONTRACTS), ZERO)
    if base <= 0:
        return None
    return target_gap(by_sleeve[sleeve].value_pln / base * 100, targets.get(sleeve, ZERO), base)


def period_start(period: str, as_of: date, entries: Sequence[AnyEntry]) -> date:
    """The day a period's result is measured from: its closing value is the starting point."""
    if period == "YTD":
        return date(as_of.year - 1, 12, 31)
    if period == "ALL":
        bought = (e.on for e in entries if isinstance(e, Buy | FutureTrade))
        return min(bought, default=as_of) - timedelta(days=1)
    return as_of - timedelta(days=PERIOD_DAYS[period])


def _sample_dates(period: str, as_of: date, start: date | None = None) -> list[date]:
    if start is None:
        start = as_of - timedelta(days=PERIOD_DAYS[period])
    window = max((as_of - start).days, MIN_CHART_DAYS)
    step = _SAMPLE_STEP_DAYS.get(period) or -(-window // OPEN_PERIOD_POINTS)  # rounded up
    first = as_of - timedelta(days=window)
    days = [first + timedelta(days=offset) for offset in range(0, window, step)]
    return [*days, as_of]


def _month_starts(as_of: date, count: int = 12) -> list[date]:
    year, month = as_of.year, as_of.month
    months = []
    for _ in range(count):
        months.append(date(year, month, 1))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(months))


def _pln_price(ctx: PortfolioContext, info: InstrumentInfo, day: date) -> Decimal:
    return ctx.prices.price(info.symbol, day) * ctx.fx.rate_on_or_before(info.currency, day)


def external_flows(ctx: PortfolioContext, start: date) -> list[tuple[date, Decimal]]:
    """Money moved in (positive) or out of the portfolio after ``start``, in the viewing currency.
    Moves between the owner's own accounts are neither."""
    return [
        (
            e.on,
            (e.amount.amount if isinstance(e, Deposit) else -e.amount.amount)
            * rate_before(ctx.fx, e.amount.currency, e.on),
        )
        for e in ctx.entries
        if isinstance(e, Deposit | Withdrawal) and not e.internal and start < e.on <= ctx.as_of
    ]


def build_dashboard_data(ctx: PortfolioContext, period: str) -> DashboardData:
    if period not in PERIOD_KEYS:
        raise ValueError(f"unknown period {period!r}")
    cache: dict[date, PortfolioValuation] = {}

    def valuation(day: date) -> PortfolioValuation:
        if day not in cache:
            cache[day] = value_portfolio(
                ctx.entries, ctx.accounts, ctx.instruments, ctx.prices, ctx.fx, day
            )
        return cache[day]

    now = valuation(ctx.as_of)
    start = period_start(period, ctx.as_of, ctx.entries)
    flows = external_flows(ctx, start)
    start_value = valuation(start).total_value_pln
    net_flows = sum((amount for _, amount in flows), ZERO)
    change = now.total_value_pln - start_value - net_flows
    chain = time_weighted_series(
        [(day, valuation(day).total_value_pln) for day in cut_days(start, ctx.as_of, flows)],
        flows,
    )
    paid_in = start_value + net_flows
    length = (ctx.as_of - start).days
    investor = money_weighted_return(start_value, now.total_value_pln, flows, start, ctx.as_of)
    # without any money at work there is nothing to measure
    invested = start_value > 0 or any(amount > 0 for _, amount in flows)
    portfolio = time_weighted_return(chain[-1].return_pct, length) if invested else None

    acquired = {
        key: book.open_lots[0].acquired
        for key, book in replay_lots(ctx.entries, ctx.fx).books.items()
        if book.open_lots
    }
    acquired |= {
        key: book.open_lots[0].opened
        for key, book in replay_futures(ctx.entries, ctx.fx).books.items()
        if book.open_lots
    }

    def move(account_id: str, symbol: str) -> Decimal | None:
        info = ctx.instruments[symbol]
        began = max(start, acquired[(account_id, symbol)])
        if began >= ctx.as_of:
            return None
        before = _pln_price(ctx, info, began)
        return (_pln_price(ctx, info, ctx.as_of) / before - 1) * 100 if before else None

    positions = [
        PositionRow(
            p.account_id,
            p.symbol,
            p.name,
            p.kind,
            p.sleeve,
            p.value_pln,
            p.weight,
            move(p.account_id, p.symbol),
        )
        for p in now.positions
    ] + [
        PositionRow(
            f.account_id,
            f.symbol,
            f.name,
            "future",
            f.sleeve,
            f.unrealized_pl_pln,
            f.weight,
            move(f.account_id, f.symbol),
        )
        for f in now.futures
    ]
    positions.sort(key=lambda r: (-r.value_pln, r.account_id, r.symbol))

    total = now.total_value_pln
    lifetime = lifetime_by_sleeve(now, ctx.entries, ctx.instruments, ctx.fx)
    if period == "ALL":  # the same figures as the Portfele screen
        periods = {s: (r.result_pln, r.return_pct) for s, r in lifetime.items()}
    else:
        periods = _sleeve_periods(ctx, start, valuation(start), now)
    sleeves = []
    for sleeve, (name, caption, tone) in SLEEVE_META.items():
        summary = now.by_sleeve[sleeve]
        has_cost = summary.cost_pln != 0
        sleeves.append(
            SleeveRow(
                sleeve,
                name,
                caption,
                tone,
                summary.value_pln,
                summary.weight,
                summary.unrealized_pl_pln if has_cost else summary.value_pln,
                summary.unrealized_pl_pln / summary.cost_pln * 100 if has_cost else None,
                now.futures_notional_pln if sleeve is Sleeve.CONTRACTS else None,
                sleeve_gap(ctx.targets, sleeve, now.by_sleeve),
                lifetime[sleeve].result_pln,
                lifetime[sleeve].return_pct,
                *periods[sleeve],
            )
        )
    names = {a.id: a.name for a in ctx.accounts}
    accounts = tuple(
        AccountRow(
            a.id,
            names[a.id],
            summary.total_value_pln,
            summary.total_value_pln / total if total else ZERO,
        )
        for a, summary in ((a, now.by_account[a.id]) for a in ctx.accounts)
    )

    income = dividend_summary(ctx.entries, ctx.fx, ctx.as_of)
    by_month = tuple(
        (month, income.by_month.get((month.year, month.month), ZERO))
        for month in _month_starts(ctx.as_of)
    )
    return DashboardData(
        period=period,
        as_of=ctx.as_of,
        start=start,
        total_pln=total,
        change_pln=change,
        paid_in_return_pct=change / paid_in * 100 if paid_in > 0 else None,
        investor_return=investor,
        portfolio_return=portfolio,
        series=tuple(
            (day, valuation(day).total_value_pln) for day in _sample_dates(period, ctx.as_of, start)
        ),
        cash_pln=now.cash_value_pln,
        sleeves=tuple(sleeves),
        positions=tuple(positions),
        accounts=accounts,
        dividends_by_month=by_month,
        dividends_net_12m_pln=sum((value for _, value in by_month), ZERO),
        margin_pln=now.margin_pln,
        approximate_history=ctx.approximate_history,
        holdings=_since_opened(ctx, _holdings(now)),
    )
