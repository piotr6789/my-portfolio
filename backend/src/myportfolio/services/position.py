"""Everything about one position in one account: lots, trades, dividends, realized results and
the price history. Pure numbers from the engine; ``None`` when nothing is held."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from myportfolio.domain.futures import replay_futures, unrealized_future
from myportfolio.domain.fx import rate_before
from myportfolio.domain.ledger import AnyEntry, Buy, Dividend, FutureTrade, Sell
from myportfolio.domain.lots import replay_lots, unrealized
from myportfolio.domain.money import Currency
from myportfolio.domain.portfolio import DEFAULT_MARGIN_RATE, Sleeve, tax_free, value_portfolio
from myportfolio.services.dashboard import PortfolioContext

ZERO = Decimal(0)
HISTORY_DAYS = 180
HISTORY_STEP_DAYS = 3


@dataclass(frozen=True)
class LotRow:
    opened: date
    quantity: Decimal
    price: Decimal  # native currency
    commission: Decimal  # native currency
    fx_rate: Decimal  # PLN per unit when opened
    cost_pln: Decimal
    value_pln: Decimal
    instrument_pl_pln: Decimal
    fx_pl_pln: Decimal
    fees_pln: Decimal
    holding_days: int

    @property
    def unrealized_pl_pln(self) -> Decimal:
        return self.value_pln - self.cost_pln


@dataclass(frozen=True)
class TradeRow:
    day: date
    side: str  # "buy" | "sell" | "open" | "close"
    quantity: Decimal
    price: Decimal
    commission: Decimal


@dataclass(frozen=True)
class DividendRow:
    day: date
    gross: Decimal
    withholding: Decimal
    gross_pln: Decimal
    net_pln: Decimal


@dataclass(frozen=True)
class RealizedRow:
    acquired: date
    sold_on: date
    quantity: Decimal
    buy_price: Decimal
    sell_price: Decimal
    instrument_pl_pln: Decimal
    fx_pl_pln: Decimal
    fees_pln: Decimal
    total_pl_pln: Decimal


@dataclass(frozen=True)
class PositionDetail:
    account_id: str
    account_name: str
    symbol: str
    name: str
    kind: str
    sleeve: Sleeve
    currency: Currency
    quantity: Decimal  # contracts for futures
    price: Decimal
    avg_cost: Decimal  # per unit, native; futures: the average entry price
    value_pln: Decimal  # futures: the unrealized result
    cost_pln: Decimal
    instrument_pl_pln: Decimal
    fx_pl_pln: Decimal
    fees_pln: Decimal
    notional_pln: Decimal | None  # futures only
    margin_pln: Decimal | None  # futures only
    lots: tuple[LotRow, ...]
    trades: tuple[TradeRow, ...]
    dividends: tuple[DividendRow, ...]
    realized: tuple[RealizedRow, ...]
    price_history: tuple[tuple[date, Decimal], ...]  # native currency

    @property
    def unrealized_pl_pln(self) -> Decimal:
        return self.value_pln - self.cost_pln

    @property
    def return_pct(self) -> Decimal | None:
        return self.unrealized_pl_pln / self.cost_pln * 100 if self.cost_pln else None


@dataclass(frozen=True)
class _Core:
    """What differs between a spot position and a futures position."""

    quantity: Decimal
    avg_cost: Decimal
    value_pln: Decimal
    cost_pln: Decimal
    instrument_pl_pln: Decimal
    fx_pl_pln: Decimal
    fees_pln: Decimal
    lots: tuple[LotRow, ...]
    realized: tuple[RealizedRow, ...]
    notional_pln: Decimal | None = None
    margin_pln: Decimal | None = None


def _history(
    ctx: PortfolioContext, symbol: str, first_trade: date
) -> tuple[tuple[date, Decimal], ...]:
    start = max(first_trade, ctx.as_of - timedelta(days=HISTORY_DAYS))
    days: list[date] = []
    day = start
    while day < ctx.as_of:
        days.append(day)
        day += timedelta(days=HISTORY_STEP_DAYS)
    days.append(ctx.as_of)
    return tuple((d, ctx.prices.price(symbol, d)) for d in days)


def _spot_core(
    ctx: PortfolioContext,
    entries: Sequence[AnyEntry],
    account_id: str,
    symbol: str,
    price: Decimal,
    fx_now: Decimal,
) -> _Core | None:
    replay = replay_lots(entries, ctx.fx, tax_free(ctx.accounts))
    book = replay.books.get((account_id, symbol))
    if book is None or not book.open_lots:
        return None
    valuation = value_portfolio(
        entries, ctx.accounts, ctx.instruments, ctx.prices, ctx.fx, ctx.as_of
    )
    position = next(
        p for p in valuation.positions if p.account_id == account_id and p.symbol == symbol
    )
    lots = []
    for lot in book.open_lots:
        u = unrealized(lot, price, fx_now)
        lots.append(
            LotRow(
                lot.acquired,
                lot.quantity,
                lot.price,
                lot.commission,
                lot.fx_rate,
                u.cost_pln,
                u.value_pln,
                u.instrument_pl_pln,
                u.fx_pl_pln,
                u.fees_pln,
                (ctx.as_of - lot.acquired).days,
            )
        )
    realized = tuple(
        RealizedRow(
            p.acquired,
            p.sold_on,
            p.quantity,
            p.buy_price,
            p.sell_price,
            p.instrument_pl_pln,
            p.fx_pl_pln,
            p.fees_pln,
            p.total_pl_pln,
        )
        for p in replay.realized
        if p.account_id == account_id and p.symbol == symbol
    )
    return _Core(
        position.quantity,
        position.avg_cost_native,
        position.value_pln,
        position.cost_pln,
        position.instrument_pl_pln,
        position.fx_pl_pln,
        position.fees_pln,
        tuple(lots),
        realized,
    )


def _future_core(
    ctx: PortfolioContext,
    entries: Sequence[AnyEntry],
    account_id: str,
    symbol: str,
    price: Decimal,
    fx_now: Decimal,
) -> _Core | None:
    replay = replay_futures(entries, ctx.fx)
    book = replay.books.get((account_id, symbol))
    if book is None or not book.open_lots:
        return None
    result = unrealized_future(book.open_lots, price, fx_now, DEFAULT_MARGIN_RATE)
    lots = []
    for lot in book.open_lots:
        lot_pl = (price - lot.price) * lot.contracts * lot.multiplier * fx_now
        lots.append(
            LotRow(
                lot.opened,
                Decimal(lot.contracts),
                lot.price,
                lot.commission,
                lot.fx_rate,
                ZERO,
                lot_pl,
                lot_pl,
                ZERO,
                lot.commission * lot.fx_rate,
                (ctx.as_of - lot.opened).days,
            )
        )
    realized = tuple(
        RealizedRow(
            p.opened,
            p.closed_on,
            Decimal(p.contracts),
            p.entry_price,
            p.exit_price,
            p.gross_pl_pln,
            ZERO,
            p.fees_pln,
            p.total_pl_pln,
        )
        for p in replay.realized
        if p.account_id == account_id and p.symbol == symbol
    )
    return _Core(
        Decimal(result.contracts),
        result.avg_entry_price,
        result.unrealized_pl_pln,
        ZERO,
        result.unrealized_pl_pln,
        ZERO,
        result.fees_pln,
        tuple(lots),
        realized,
        notional_pln=result.notional_pln,
        margin_pln=result.margin_pln,
    )


def _trades(mine: Sequence[AnyEntry]) -> tuple[TradeRow, ...]:
    rows: list[TradeRow] = []
    for e in mine:
        if isinstance(e, Buy):
            rows.append(TradeRow(e.on, "buy", e.quantity, e.price, e.commission.amount))
        elif isinstance(e, Sell):
            rows.append(TradeRow(e.on, "sell", e.quantity, e.price, e.commission.amount))
        elif isinstance(e, FutureTrade):
            rows.append(TradeRow(e.on, e.side, Decimal(e.contracts), e.price, e.commission.amount))
    return tuple(rows)


def _dividends(ctx: PortfolioContext, mine: Sequence[AnyEntry]) -> tuple[DividendRow, ...]:
    rows: list[DividendRow] = []
    for e in mine:
        if isinstance(e, Dividend):
            rate = rate_before(ctx.fx, e.gross.currency, e.on)
            rows.append(
                DividendRow(
                    e.on,
                    e.gross.amount,
                    e.withholding_tax.amount,
                    e.gross.amount * rate,
                    e.net.amount * rate,
                )
            )
    return tuple(rows)


def build_position_detail(
    ctx: PortfolioContext, account_id: str, symbol: str
) -> PositionDetail | None:
    """The detail of one position, or ``None`` when the account or instrument is unknown or the
    position is not held (any more) on the valuation day."""
    info = ctx.instruments.get(symbol)
    names = {a.id: a.name for a in ctx.accounts}
    if info is None or account_id not in names:
        return None
    entries = [e for e in ctx.entries if e.on <= ctx.as_of]
    price = ctx.prices.price(symbol, ctx.as_of)
    fx_now = ctx.fx.rate_on_or_before(info.currency, ctx.as_of)
    build = _future_core if info.kind == "future" else _spot_core
    core = build(ctx, entries, account_id, symbol, price, fx_now)
    if core is None:
        return None

    mine = [
        e
        for e in entries
        if isinstance(e, Buy | Sell | FutureTrade | Dividend)
        and e.account_id == account_id
        and e.symbol == symbol
    ]
    first_trade = min(e.on for e in mine if isinstance(e, Buy | FutureTrade))
    return PositionDetail(
        account_id=account_id,
        account_name=names[account_id],
        symbol=symbol,
        name=info.name,
        kind=info.kind,
        sleeve=info.sleeve,
        currency=info.currency,
        quantity=core.quantity,
        price=price,
        avg_cost=core.avg_cost,
        value_pln=core.value_pln,
        cost_pln=core.cost_pln,
        instrument_pl_pln=core.instrument_pl_pln,
        fx_pl_pln=core.fx_pl_pln,
        fees_pln=core.fees_pln,
        notional_pln=core.notional_pln,
        margin_pln=core.margin_pln,
        lots=core.lots,
        trades=_trades(mine),
        dividends=_dividends(ctx, mine),
        realized=core.realized,
        price_history=_history(ctx, symbol, first_trade),
    )
