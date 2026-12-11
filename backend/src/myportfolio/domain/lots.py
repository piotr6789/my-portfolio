"""Lots, FIFO consumption and the P/L split (docs/03-calculations.md section 3).

A buy opens a lot (quantity, price, commission, the FX rate at acquisition). A sell consumes the
oldest lots first (the rule Polish tax uses). Every result is split into an *instrument* effect
(price change at the acquisition FX rate), an *FX* effect, and *fees*, so that

    total P/L in PLN == instrument + fx - fees

Commissions that must be shared between lots are allocated pro rata at 10 decimal places (a
broker charges in cents), so every figure has a finite expansion and the identity and the
conservation of commissions hold exactly, not just approximately.

All amounts here are plain ``Decimal``: native-currency figures in the instrument's major unit,
PLN figures named ``*_pln``.
"""

from collections import deque
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from myportfolio.domain.fx import FxRates, rate_before
from myportfolio.domain.ledger import AnyEntry, Buy, FxConversion, Sell, StockSplit
from myportfolio.domain.money import Currency

COMMISSION_PRECISION = Decimal("1e-10")


def allocate_share(total: Decimal, part: Decimal | int, whole: Decimal | int) -> Decimal:
    """``total * part / whole`` at a fixed, finite precision (see the module docstring)."""
    return (total * part / whole).quantize(COMMISSION_PRECISION, rounding=ROUND_HALF_UP)


@dataclass
class Lot:
    symbol: str
    account_id: str
    acquired: date
    quantity: Decimal  # remaining
    price: Decimal  # per unit, native
    currency: Currency
    commission: Decimal  # remaining share of the buy commission, native
    fx_rate: Decimal  # PLN per native unit at acquisition

    @property
    def cost_native(self) -> Decimal:
        return self.quantity * self.price + self.commission

    @property
    def cost_pln(self) -> Decimal:
        return self.cost_native * self.fx_rate


@dataclass(frozen=True)
class RealizedPart:
    """The result of selling ``quantity`` units out of one lot."""

    symbol: str
    account_id: str
    currency: Currency
    acquired: date
    sold_on: date
    quantity: Decimal
    buy_price: Decimal
    sell_price: Decimal
    buy_fx: Decimal
    sell_fx: Decimal
    buy_commission: Decimal  # the share belonging to the units sold, native
    sell_commission: Decimal  # the share of the sell commission, native

    @property
    def holding_days(self) -> int:
        return (self.sold_on - self.acquired).days

    @property
    def cost_pln(self) -> Decimal:
        return (self.quantity * self.buy_price + self.buy_commission) * self.buy_fx

    @property
    def proceeds_pln(self) -> Decimal:
        return (self.quantity * self.sell_price - self.sell_commission) * self.sell_fx

    @property
    def instrument_pl_pln(self) -> Decimal:
        return (self.sell_price - self.buy_price) * self.quantity * self.buy_fx

    @property
    def fx_pl_pln(self) -> Decimal:
        return self.sell_price * self.quantity * (self.sell_fx - self.buy_fx)

    @property
    def fees_pln(self) -> Decimal:
        return self.buy_commission * self.buy_fx + self.sell_commission * self.sell_fx

    @property
    def total_pl_pln(self) -> Decimal:
        return self.proceeds_pln - self.cost_pln


@dataclass(frozen=True)
class Unrealized:
    value_native: Decimal
    value_pln: Decimal
    cost_pln: Decimal
    instrument_pl_pln: Decimal
    fx_pl_pln: Decimal
    fees_pln: Decimal

    @property
    def total_pl_pln(self) -> Decimal:
        return self.value_pln - self.cost_pln


def unrealized(lot: Lot, price_now: Decimal, fx_now: Decimal) -> Unrealized:
    """Value and P/L split of an open lot at ``price_now`` (native major unit) and ``fx_now``."""
    value_native = lot.quantity * price_now
    return Unrealized(
        value_native=value_native,
        value_pln=value_native * fx_now,
        cost_pln=lot.cost_pln,
        instrument_pl_pln=(price_now - lot.price) * lot.quantity * lot.fx_rate,
        fx_pl_pln=price_now * lot.quantity * (fx_now - lot.fx_rate),
        fees_pln=lot.commission * lot.fx_rate,
    )


class FifoBook:
    """The open lots of one instrument in one account."""

    def __init__(self, account_id: str, symbol: str, currency: Currency) -> None:
        self.account_id = account_id
        self.symbol = symbol
        self.currency = currency
        self._lots: deque[Lot] = deque()

    @property
    def open_lots(self) -> tuple[Lot, ...]:
        return tuple(self._lots)

    @property
    def quantity(self) -> Decimal:
        return sum((lot.quantity for lot in self._lots), Decimal(0))

    def split(self, factor: Decimal) -> None:
        """Scale every open lot: more (or fewer) units at a proportionally lower (higher) price."""
        for lot in self._lots:
            lot.quantity *= factor
            lot.price /= factor

    def buy(
        self, day: date, quantity: Decimal, price: Decimal, commission: Decimal, fx_rate: Decimal
    ) -> None:
        self._lots.append(
            Lot(
                self.symbol,
                self.account_id,
                day,
                quantity,
                price,
                self.currency,
                commission,
                fx_rate,
            )
        )

    def sell(
        self, day: date, quantity: Decimal, price: Decimal, commission: Decimal, fx_rate: Decimal
    ) -> list[RealizedPart]:
        if quantity > self.quantity:
            raise ValueError(
                f"{self.symbol}: selling more than held ({quantity} > {self.quantity})"
            )
        parts: list[RealizedPart] = []
        remaining = quantity
        commission_left = commission
        while remaining > 0:
            lot = self._lots[0]
            take = min(remaining, lot.quantity)
            whole = take == lot.quantity
            buy_share = (
                lot.commission if whole else allocate_share(lot.commission, take, lot.quantity)
            )
            last = take == remaining
            sell_share = commission_left if last else allocate_share(commission, take, quantity)
            parts.append(
                RealizedPart(
                    self.symbol,
                    self.account_id,
                    self.currency,
                    lot.acquired,
                    day,
                    take,
                    lot.price,
                    price,
                    lot.fx_rate,
                    fx_rate,
                    buy_share,
                    sell_share,
                )
            )
            lot.quantity -= take
            lot.commission -= buy_share
            commission_left -= sell_share
            remaining -= take
            if lot.quantity == 0:
                self._lots.popleft()
        return parts


@dataclass
class LotReplay:
    books: dict[tuple[str, str], FifoBook]
    realized: list[RealizedPart]


def paid_rate(trade: Buy | Sell, conversion: FxConversion | None) -> Decimal | None:
    """PLN per unit of the trade currency in the exchange the broker made for this very trade."""
    if conversion is None:
        return None
    pln, other = conversion.sold, conversion.bought
    if isinstance(trade, Sell):
        pln, other = other, pln
    if pln.currency is not Currency.PLN or other.currency is not trade.currency:
        return None
    return (pln.amount / (trade.quantity * trade.price)).quantize(
        COMMISSION_PRECISION, rounding=ROUND_HALF_UP
    )


def replay_lots(
    entries: Iterable[AnyEntry], fx: FxRates, paid_rate_accounts: Collection[str] = ()
) -> LotReplay:
    """Replay buys and sells in ledger order: open lots per (account, symbol) and realized parts.

    Both buys and sells use the last FX rate before the trade day (docs/03 section 1). On the
    accounts in ``paid_rate_accounts`` (IKE, IKZE) a trade with its own currency exchange uses the
    rate actually paid instead, so the cost is the PLN that left the account."""
    entries = list(entries)
    conversions = {
        e.key: e
        for e in entries
        if isinstance(e, FxConversion) and e.account_id in paid_rate_accounts
    }
    books: dict[tuple[str, str], FifoBook] = {}
    realized: list[RealizedPart] = []
    for entry in entries:
        if isinstance(entry, StockSplit):
            split_book = books.get((entry.account_id, entry.symbol))
            if split_book is not None:
                split_book.split(entry.factor)
            continue
        if not isinstance(entry, Buy | Sell):
            continue
        key = (entry.account_id, entry.symbol)
        book = books.setdefault(key, FifoBook(entry.account_id, entry.symbol, entry.currency))
        paid = paid_rate(entry, conversions.get(f"{entry.key}:fx"))
        if paid is None:
            rate = rate_before(fx, entry.currency, entry.on)
        else:
            rate = paid * rate_before(fx, Currency.PLN, entry.on)
        if isinstance(entry, Buy):
            book.buy(entry.on, entry.quantity, entry.price, entry.commission.amount, rate)
        else:
            realized += book.sell(
                entry.on, entry.quantity, entry.price, entry.commission.amount, rate
            )
    return LotReplay(books, realized)
