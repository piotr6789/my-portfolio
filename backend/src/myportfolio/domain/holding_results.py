"""What each instrument earned over a period (docs/03-calculations.md).

Result = value at the end - value at the start - money paid for purchases (commissions included)
+ money received from sales (net of commissions) and net dividends. The percentage is that result
over the owner's money put in (``return_on_money_put_in``). Futures have no cost basis, so they get
an amount only.

In the list of holdings only the current position counts (``results_of_current_positions``): once an
instrument has been sold completely, buying it again starts from nothing.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from myportfolio.domain.futures import replay_futures
from myportfolio.domain.fx import FxRates, rate_before
from myportfolio.domain.ledger import (
    AnyEntry,
    Buy,
    Dividend,
    FutureTrade,
    Receipt,
    Sell,
    StockSplit,
)
from myportfolio.domain.lifetime import return_on_money_put_in

ZERO = Decimal(0)


@dataclass(frozen=True)
class PeriodResult:
    gain: Decimal
    return_pct: Decimal | None


def results_by_symbol(
    entries: Iterable[AnyEntry],
    fx: FxRates,
    opening: Mapping[str, Decimal],
    closing: Mapping[str, Decimal],
    start: date,
    end: date,
) -> dict[str, PeriodResult]:
    """One result per symbol in ``closing``, for the days after ``start`` up to ``end``.

    ``opening`` and ``closing`` are the values of each symbol across all accounts at the close of
    those days (for futures: the unrealized result)."""
    ledger = [e for e in entries if e.on <= end]
    paid: dict[str, Decimal] = defaultdict(Decimal)
    received: dict[str, Decimal] = defaultdict(Decimal)
    futures: set[str] = set()
    for entry in ledger:
        if isinstance(entry, FutureTrade):
            futures.add(entry.symbol)
        if entry.on <= start:
            continue
        match entry:
            case Receipt():  # shares that cost nothing: all of their value is gain
                continue
            case Buy():
                total = (entry.gross + entry.commission).amount
                paid[entry.symbol] += total * rate_before(fx, entry.currency, entry.on)
            case Sell():
                total = (entry.gross - entry.commission).amount
                received[entry.symbol] += total * rate_before(fx, entry.currency, entry.on)
            case Dividend():
                net = entry.net
                received[entry.symbol] += net.amount * rate_before(fx, net.currency, entry.on)
            case FutureTrade():
                rate = rate_before(fx, entry.currency, entry.on)
                paid[entry.symbol] += entry.commission.amount * rate
            case _:
                continue
    # a closed contract's price difference leaves the unrealized result and must be added back
    for part in replay_futures(ledger, fx).realized:
        if part.closed_on > start:
            received[part.symbol] += part.gross_pl_pln

    results = {}
    for symbol, value in closing.items():
        before = opening.get(symbol, ZERO)
        gain = value - before - paid[symbol] + received[symbol]
        percent = None if symbol in futures else return_on_money_put_in(gain, value)
        results[symbol] = PeriodResult(gain, percent)
    return results


def results_of_current_positions(
    entries: Iterable[AnyEntry],
    fx: FxRates,
    opening: Mapping[str, Decimal],
    closing: Mapping[str, Decimal],
    start: date,
    end: date,
) -> dict[str, PeriodResult]:
    """``results_by_symbol`` without what happened before an instrument was last sold completely."""
    ledger = sorted((e for e in entries if e.on <= end), key=lambda e: e.on)  # stable within a day
    restarted = _restarts(ledger)
    current = [
        e for index, e in enumerate(ledger) if index >= restarted.get(getattr(e, "symbol", ""), 0)
    ]
    # bought back after the start: what was held at the start belongs to the earlier position
    opening = {
        symbol: value
        for symbol, value in opening.items()
        if symbol not in restarted or ledger[restarted[symbol]].on <= start
    }
    return results_by_symbol(current, fx, opening, closing, start, end)


def _restarts(ledger: list[AnyEntry]) -> dict[str, int]:
    """Where each instrument bought again after a complete sale starts over (index in ``ledger``).
    Quantities are summed over accounts."""
    held: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    closed: set[str] = set()
    restarts: dict[str, int] = {}
    for index, entry in enumerate(ledger):
        match entry:
            case Buy():  # receipts too
                symbol, change = entry.symbol, entry.quantity
            case Sell():
                symbol, change = entry.symbol, -entry.quantity
            case FutureTrade():
                symbol = entry.symbol
                change = Decimal(entry.contracts if entry.side == "open" else -entry.contracts)
            case StockSplit():
                held[entry.symbol][entry.account_id] *= entry.factor
                continue
            case _:
                continue
        if symbol in closed and change > 0:
            restarts[symbol] = index
            closed.discard(symbol)
        held[symbol][entry.account_id] += change
        if not any(held[symbol].values()):
            closed.add(symbol)
    return restarts
