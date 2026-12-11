"""Ledger: the immutable, normalized source of truth (see docs/02-domain-model.md).

Positions, cost basis and returns are *derived* by replaying these entries. This module defines
the entry types, their invariants, and the two primitive replays everything else builds on: cash
balances and held quantities. Prices are in the instrument's major currency unit (GBP, not
pence): normalization happens at the provider/importer boundary.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from myportfolio.domain.money import Currency, Money


class AccountKind(StrEnum):
    IKE = "ike"
    IKZE = "ikze"
    TAXABLE = "taxable"
    FUTURES = "futures"


@dataclass(frozen=True)
class Account:
    id: str
    name: str
    broker: str
    kind: AccountKind
    currency: Currency  # the currency the account is funded in


@dataclass(frozen=True)
class Entry:
    account_id: str
    on: date
    key: str  # natural key: makes imports idempotent


def _need(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True)
class Deposit(Entry):
    amount: Money
    internal: bool = False  # moved from another of the owner's accounts, not paid in from outside

    def __post_init__(self) -> None:
        _need(self.amount.amount > 0, "a deposit must be positive")


@dataclass(frozen=True)
class Withdrawal(Entry):
    amount: Money
    internal: bool = False  # moved to another of the owner's accounts, not taken out

    def __post_init__(self) -> None:
        _need(self.amount.amount > 0, "a withdrawal must be positive")


@dataclass(frozen=True)
class FxConversion(Entry):
    """Account-internal currency exchange. ``sold`` is debited in full (it includes ``fee``);
    ``bought`` is what is credited."""

    sold: Money
    bought: Money
    fee: Money

    def __post_init__(self) -> None:
        _need(self.sold.currency != self.bought.currency, "a conversion needs two currencies")
        _need(self.fee.currency == self.sold.currency, "the fee is charged in the sold currency")
        _need(self.fee.amount >= 0, "the fee cannot be negative")
        _need(self.sold.amount > self.fee.amount, "the sold amount must exceed the fee")
        _need(self.bought.amount > 0, "the bought amount must be positive")


@dataclass(frozen=True)
class _Trade(Entry):
    symbol: str
    quantity: Decimal
    price: Decimal  # per unit, in ``currency`` (major unit)
    currency: Currency
    commission: Money

    def __post_init__(self) -> None:
        _need(self.quantity > 0, "quantity must be positive")
        _need(self.price > 0, "price must be positive")
        _need(self.commission.currency == self.currency, "commission is in the trade currency")
        _need(self.commission.amount >= 0, "commission cannot be negative")

    @property
    def gross(self) -> Money:
        return Money(self.quantity * self.price, self.currency)


@dataclass(frozen=True)
class Buy(_Trade):
    pass


@dataclass(frozen=True)
class Receipt(Buy):
    """Shares that arrived without a cash purchase (a spin-off, a free share). They form a lot at
    ``price`` like a purchase, but no cash moves."""


@dataclass(frozen=True)
class Sell(_Trade):
    pass


@dataclass(frozen=True)
class Dividend(Entry):
    symbol: str
    gross: Money
    withholding_tax: Money

    def __post_init__(self) -> None:
        _need(self.gross.amount > 0, "a dividend must be positive")
        _need(
            self.withholding_tax.currency == self.gross.currency, "tax is in the dividend currency"
        )
        _need(
            0 <= self.withholding_tax.amount <= self.gross.amount,
            "withholding tax must be between zero and the gross dividend",
        )

    @property
    def net(self) -> Money:
        return self.gross - self.withholding_tax


@dataclass(frozen=True)
class Fee(Entry):
    amount: Money
    description: str

    def __post_init__(self) -> None:
        _need(self.amount.amount > 0, "a fee must be positive")


@dataclass(frozen=True)
class Interest(Entry):
    """Interest paid on idle cash (its tax is booked as a :class:`Fee`)."""

    amount: Money

    def __post_init__(self) -> None:
        _need(self.amount.amount > 0, "interest must be positive")


@dataclass(frozen=True)
class StockSplit(Entry):
    """A split (``factor`` > 1) or reverse split (< 1): holdings are multiplied by ``factor`` and
    the price per unit divided by it, so cost and value stay the same."""

    symbol: str
    factor: Decimal

    def __post_init__(self) -> None:
        _need(self.factor > 0 and self.factor != 1, "a split factor must be positive and not 1")


@dataclass(frozen=True)
class FutureTrade(Entry):
    """Opening or closing futures contracts. Margin and daily settlement are the engine's job;
    the only direct cash effect here is the commission."""

    symbol: str
    side: str  # "open" | "close"
    contracts: int
    price: Decimal
    multiplier: Decimal
    currency: Currency
    commission: Money

    def __post_init__(self) -> None:
        _need(self.side in ("open", "close"), "side must be 'open' or 'close'")
        _need(self.contracts > 0, "contracts must be positive")
        _need(self.price > 0 and self.multiplier > 0, "price and multiplier must be positive")
        _need(self.commission.currency == self.currency, "commission is in the contract currency")
        _need(self.commission.amount >= 0, "commission cannot be negative")

    @property
    def notional(self) -> Money:
        return Money(self.price * self.multiplier * self.contracts, self.currency)


AnyEntry = (
    Deposit
    | Withdrawal
    | FxConversion
    | Buy
    | Receipt
    | Sell
    | Dividend
    | Fee
    | Interest
    | StockSplit
    | FutureTrade
)


def cash_effects(entry: AnyEntry) -> tuple[Money, ...]:
    """Signed cash movements of one entry, one ``Money`` per affected currency."""
    match entry:
        case Deposit():
            return (entry.amount,)
        case Withdrawal():
            return (-entry.amount,)
        case FxConversion():
            return (-entry.sold, entry.bought)
        case Receipt():
            return ()
        case Buy():
            return (-(entry.gross + entry.commission),)
        case Sell():
            return (entry.gross - entry.commission,)
        case Dividend():
            return (entry.net,)
        case Fee():
            return (-entry.amount,)
        case Interest():
            return (entry.amount,)
        case StockSplit():
            return ()
        case FutureTrade():
            return (-entry.commission,)


def cash_balances(entries: Iterable[AnyEntry]) -> dict[tuple[str, Currency], Decimal]:
    """Cash per (account, currency) after replaying the entries in the given order."""
    balances: dict[tuple[str, Currency], Decimal] = defaultdict(Decimal)
    for entry in entries:
        for effect in cash_effects(entry):
            balances[(entry.account_id, effect.currency)] += effect.amount
    return dict(balances)


def first_negative_balance(
    entries: Iterable[AnyEntry],
) -> tuple[AnyEntry, Currency, Decimal] | None:
    """The first entry after which some cash balance is negative (None when the ledger is sound)."""
    balances: dict[tuple[str, Currency], Decimal] = defaultdict(Decimal)
    for entry in entries:
        for effect in cash_effects(entry):
            key = (entry.account_id, effect.currency)
            balances[key] += effect.amount
            if balances[key] < 0:
                return entry, effect.currency, balances[key]
    return None


def positions(entries: Iterable[AnyEntry]) -> dict[tuple[str, str], Decimal]:
    """Held quantity per (account, symbol): shares for Buy/Sell, contracts for FutureTrade.
    Closed positions (zero) are omitted; a negative quantity is a ledger error."""
    held: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    for entry in entries:
        match entry:
            case Buy():
                held[(entry.account_id, entry.symbol)] += entry.quantity
            case Sell():
                held[(entry.account_id, entry.symbol)] -= entry.quantity
            case StockSplit():
                key = (entry.account_id, entry.symbol)
                if key in held:
                    held[key] *= entry.factor
            case FutureTrade():
                sign = 1 if entry.side == "open" else -1
                held[(entry.account_id, entry.symbol)] += sign * entry.contracts
            case _:
                continue
    negative = {key: qty for key, qty in held.items() if qty < 0}
    if negative:
        raise ValueError(f"negative position(s): {sorted(negative)}")
    return {key: qty for key, qty in held.items() if qty != 0}
