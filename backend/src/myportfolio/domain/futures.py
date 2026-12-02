"""Futures: FIFO contract lots, realized results and mark-to-market (docs/03-calculations.md).

A futures position is not an asset with a cost basis. Its contribution to equity is the unrealized
result, ``(price - entry) * contracts * multiplier``, while the notional and the margin it ties up
are exposure figures reported separately. Contracts open and close first-in-first-out; the
commission of an opening is shared pro rata when a lot is only partly closed (same fixed-precision
allocation as the equity lots, so conservation is exact).

Daily settlement entries are not modelled yet: the demo ledger only opens contracts. When real
variation-margin entries exist, realized-to-date moves into the ledger and the lots restart from
the settlement price (see docs/02-domain-model.md).
"""

from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from myportfolio.domain.fx import FxRates, rate_before
from myportfolio.domain.ledger import AnyEntry, FutureTrade
from myportfolio.domain.lots import allocate_share
from myportfolio.domain.money import Currency

ZERO = Decimal(0)


@dataclass
class FutureLot:
    account_id: str
    symbol: str
    opened: date
    contracts: int  # remaining
    price: Decimal
    multiplier: Decimal
    currency: Currency
    commission: Decimal  # remaining share of the opening commission, native
    fx_rate: Decimal  # PLN per native unit when opened


@dataclass(frozen=True)
class RealizedFuture:
    account_id: str
    symbol: str
    currency: Currency
    opened: date
    closed_on: date
    contracts: int
    entry_price: Decimal
    exit_price: Decimal
    multiplier: Decimal
    open_fx: Decimal
    close_fx: Decimal
    open_commission: Decimal
    close_commission: Decimal

    @property
    def holding_days(self) -> int:
        return (self.closed_on - self.opened).days

    @property
    def gross_pl_pln(self) -> Decimal:
        return (
            (self.exit_price - self.entry_price) * self.contracts * self.multiplier * self.close_fx
        )

    @property
    def fees_pln(self) -> Decimal:
        return self.open_commission * self.open_fx + self.close_commission * self.close_fx

    @property
    def total_pl_pln(self) -> Decimal:
        return self.gross_pl_pln - self.fees_pln


@dataclass(frozen=True)
class FutureUnrealized:
    contracts: int
    avg_entry_price: Decimal
    price: Decimal
    multiplier: Decimal
    notional_pln: Decimal  # exposure, not a value
    unrealized_pl_pln: Decimal  # the position's contribution to equity
    margin_pln: Decimal  # estimated margin requirement
    fees_pln: Decimal  # commissions paid on the open contracts


def unrealized_future(
    lots: Sequence[FutureLot], price_now: Decimal, fx_now: Decimal, margin_rate: Decimal
) -> FutureUnrealized:
    """Mark the open lots of one contract to ``price_now``; ``margin_rate`` is an assumption."""
    if not lots:
        raise ValueError("no open lots to value")
    contracts = sum(lot.contracts for lot in lots)
    multiplier = lots[0].multiplier
    notional_native = price_now * contracts * multiplier
    return FutureUnrealized(
        contracts=contracts,
        avg_entry_price=sum((lot.price * lot.contracts for lot in lots), ZERO) / contracts,
        price=price_now,
        multiplier=multiplier,
        notional_pln=notional_native * fx_now,
        unrealized_pl_pln=sum(
            ((price_now - lot.price) * lot.contracts * lot.multiplier for lot in lots), ZERO
        )
        * fx_now,
        margin_pln=notional_native * fx_now * margin_rate,
        fees_pln=sum((lot.commission * lot.fx_rate for lot in lots), ZERO),
    )


class FutureBook:
    """The open lots of one contract in one account."""

    def __init__(
        self, account_id: str, symbol: str, currency: Currency, multiplier: Decimal
    ) -> None:
        self.account_id = account_id
        self.symbol = symbol
        self.currency = currency
        self.multiplier = multiplier
        self._lots: deque[FutureLot] = deque()

    @property
    def open_lots(self) -> tuple[FutureLot, ...]:
        return tuple(self._lots)

    @property
    def contracts(self) -> int:
        return sum(lot.contracts for lot in self._lots)

    def open(
        self, day: date, contracts: int, price: Decimal, commission: Decimal, fx_rate: Decimal
    ) -> None:
        self._lots.append(
            FutureLot(
                self.account_id,
                self.symbol,
                day,
                contracts,
                price,
                self.multiplier,
                self.currency,
                commission,
                fx_rate,
            )
        )

    def close(
        self, day: date, contracts: int, price: Decimal, commission: Decimal, fx_rate: Decimal
    ) -> list[RealizedFuture]:
        if contracts > self.contracts:
            raise ValueError(
                f"{self.symbol}: closing more than is open ({contracts} > {self.contracts})"
            )
        parts: list[RealizedFuture] = []
        remaining = contracts
        commission_left = commission
        while remaining > 0:
            lot = self._lots[0]
            take = min(remaining, lot.contracts)
            whole = take == lot.contracts
            open_share = (
                lot.commission if whole else allocate_share(lot.commission, take, lot.contracts)
            )
            close_share = (
                commission_left
                if take == remaining
                else allocate_share(commission, take, contracts)
            )
            parts.append(
                RealizedFuture(
                    self.account_id,
                    self.symbol,
                    self.currency,
                    lot.opened,
                    day,
                    take,
                    lot.price,
                    price,
                    self.multiplier,
                    lot.fx_rate,
                    fx_rate,
                    open_share,
                    close_share,
                )
            )
            lot.contracts -= take
            lot.commission -= open_share
            commission_left -= close_share
            remaining -= take
            if lot.contracts == 0:
                self._lots.popleft()
        return parts


@dataclass
class FutureReplay:
    books: dict[tuple[str, str], FutureBook]
    realized: list[RealizedFuture]


def replay_futures(entries: Iterable[AnyEntry], fx: FxRates) -> FutureReplay:
    """Replay futures trades in ledger order (other entries are ignored)."""
    books: dict[tuple[str, str], FutureBook] = {}
    realized: list[RealizedFuture] = []
    for entry in entries:
        if not isinstance(entry, FutureTrade):
            continue
        key = (entry.account_id, entry.symbol)
        book = books.setdefault(
            key, FutureBook(entry.account_id, entry.symbol, entry.currency, entry.multiplier)
        )
        rate = rate_before(fx, entry.currency, entry.on)
        if entry.side == "open":
            book.open(entry.on, entry.contracts, entry.price, entry.commission.amount, rate)
        else:
            realized += book.close(
                entry.on, entry.contracts, entry.price, entry.commission.amount, rate
            )
    return FutureReplay(books, realized)
