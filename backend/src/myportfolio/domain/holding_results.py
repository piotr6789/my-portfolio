"""What each instrument earned over a period (docs/03-calculations.md).

Result = value at the end - value at the start - money paid for purchases (commissions included)
+ money received from sales (net of commissions) and net dividends. The percentage is that result
over the money put to work: the starting value plus the purchases, the same plain measure the
portfolio's headline uses. Futures have no cost basis, so they get an amount only.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from myportfolio.domain.futures import replay_futures
from myportfolio.domain.fx import FxRates, rate_before
from myportfolio.domain.ledger import AnyEntry, Buy, Dividend, FutureTrade, Receipt, Sell

ZERO = Decimal(0)


@dataclass(frozen=True)
class PeriodResult:
    gain: Decimal
    return_pct: Decimal | None
    at_work: Decimal = field(default=ZERO, compare=False)  # starting value plus purchases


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
        at_work = before + paid[symbol]
        percent = gain / at_work * 100 if at_work > 0 and symbol not in futures else None
        results[symbol] = PeriodResult(gain, percent, at_work)
    return results
