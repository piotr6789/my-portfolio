"""Portfolio valuation: positions, cash, sleeves and accounts as of a day.

Everything is derived by replaying the ledger (docs/02-domain-model.md): FIFO lots give cost basis
and the instrument/FX/fee split, cash comes from the cash replay, and prices and FX rates are
looked up through small protocols so the same code runs on demo data and, later, on real data.
Prices are in the instrument's major currency unit (GBP, not pence). All results are in PLN.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Protocol

from myportfolio.domain.futures import (
    FutureUnrealized,
    RealizedFuture,
    replay_futures,
    unrealized_future,
)
from myportfolio.domain.fx import FxRates
from myportfolio.domain.ledger import Account, AccountKind, AnyEntry, cash_balances
from myportfolio.domain.lots import RealizedPart, replay_lots, unrealized
from myportfolio.domain.money import Currency

ZERO = Decimal(0)
DEFAULT_MARGIN_RATE = Decimal("0.10")  # assumption for the margin estimate (unverified)


class Sleeve(StrEnum):
    CORE = "core"
    SATELLITE = "satellite"
    CRYPTO = "crypto"
    CONTRACTS = "contracts"


def default_sleeve(kind: str) -> Sleeve:
    """ETFs are Core, single stocks Satellite, futures Contracts. Crypto is never a default: the
    owner marks an instrument as crypto (a snapshot hint, then the Instrumenty screen)."""
    mapping = {"etf": Sleeve.CORE, "stock": Sleeve.SATELLITE, "future": Sleeve.CONTRACTS}
    if kind not in mapping:
        raise ValueError(f"unknown instrument kind {kind!r}")
    return mapping[kind]


@dataclass(frozen=True)
class InstrumentInfo:
    symbol: str
    name: str
    kind: str  # "stock" | "etf" | "future"
    currency: Currency
    sleeve: Sleeve
    multiplier: Decimal = Decimal(1)  # futures: units per contract


class PriceSource(Protocol):
    def price(self, symbol: str, day: date) -> Decimal:
        """The last close on or before ``day``, in the instrument's major currency unit."""
        ...


@dataclass(frozen=True)
class PositionValuation:
    account_id: str
    symbol: str
    name: str
    kind: str
    sleeve: Sleeve
    currency: Currency
    quantity: Decimal
    avg_cost_native: Decimal  # cost including commission, per unit
    price: Decimal
    value_native: Decimal
    value_pln: Decimal
    cost_pln: Decimal
    instrument_pl_pln: Decimal
    fx_pl_pln: Decimal
    fees_pln: Decimal
    weight: Decimal  # share of the total portfolio value (positions + cash)

    @property
    def unrealized_pl_pln(self) -> Decimal:
        return self.value_pln - self.cost_pln

    @property
    def return_pct(self) -> Decimal | None:
        """Unrealized result as a percentage of cost (None without cost)."""
        return self.unrealized_pl_pln / self.cost_pln * 100 if self.cost_pln else None


@dataclass(frozen=True)
class FuturePositionValuation:
    """An open futures position. Its contribution to equity is the unrealized result
    (``unrealized_pl_pln``); the notional and the margin are exposure figures, not value."""

    account_id: str
    symbol: str
    name: str
    sleeve: Sleeve
    currency: Currency
    contracts: int
    avg_entry_price: Decimal
    price: Decimal
    multiplier: Decimal
    notional_pln: Decimal
    unrealized_pl_pln: Decimal
    margin_pln: Decimal
    fees_pln: Decimal
    weight: Decimal  # unrealized result as a share of the total portfolio value


@dataclass(frozen=True)
class CashValuation:
    account_id: str
    currency: Currency
    amount: Decimal
    value_pln: Decimal


@dataclass(frozen=True)
class RealizedSummary:
    count: int = 0
    instrument_pl_pln: Decimal = ZERO
    fx_pl_pln: Decimal = ZERO
    fees_pln: Decimal = ZERO
    total_pl_pln: Decimal = ZERO
    futures_count: int = 0
    futures_pl_pln: Decimal = ZERO  # closed contracts, net of fees


@dataclass(frozen=True)
class SleeveSummary:
    value_pln: Decimal
    cost_pln: Decimal
    weight: Decimal  # share of the total portfolio value

    @property
    def unrealized_pl_pln(self) -> Decimal:
        return self.value_pln - self.cost_pln


@dataclass(frozen=True)
class AccountSummary:
    positions_value_pln: Decimal
    cash_value_pln: Decimal
    cost_pln: Decimal
    futures_pl_pln: Decimal = ZERO

    @property
    def total_value_pln(self) -> Decimal:
        return self.positions_value_pln + self.futures_pl_pln + self.cash_value_pln


@dataclass(frozen=True)
class PortfolioValuation:
    as_of: date
    positions: tuple[PositionValuation, ...]
    cash: tuple[CashValuation, ...]
    realized: RealizedSummary
    by_sleeve: dict[Sleeve, SleeveSummary]
    by_account: dict[str, AccountSummary]
    realized_parts: tuple[RealizedPart, ...] = field(default=())
    futures: tuple[FuturePositionValuation, ...] = field(default=())

    @property
    def positions_value_pln(self) -> Decimal:
        return sum((p.value_pln for p in self.positions), ZERO)

    @property
    def cash_value_pln(self) -> Decimal:
        return sum((c.value_pln for c in self.cash), ZERO)

    @property
    def futures_pl_pln(self) -> Decimal:
        return sum((f.unrealized_pl_pln for f in self.futures), ZERO)

    @property
    def margin_pln(self) -> Decimal:
        return sum((f.margin_pln for f in self.futures), ZERO)

    @property
    def futures_notional_pln(self) -> Decimal:
        return sum((f.notional_pln for f in self.futures), ZERO)

    @property
    def total_value_pln(self) -> Decimal:
        return self.positions_value_pln + self.futures_pl_pln + self.cash_value_pln

    @property
    def cost_pln(self) -> Decimal:
        return sum((p.cost_pln for p in self.positions), ZERO)

    @property
    def unrealized_pl_pln(self) -> Decimal:
        return self.positions_value_pln - self.cost_pln


def _summarize_realized(
    parts: Sequence[RealizedPart], futures: Sequence[RealizedFuture]
) -> RealizedSummary:
    return RealizedSummary(
        futures_count=len(futures),
        futures_pl_pln=sum((f.total_pl_pln for f in futures), ZERO),
        count=len(parts),
        instrument_pl_pln=sum((p.instrument_pl_pln for p in parts), ZERO),
        fx_pl_pln=sum((p.fx_pl_pln for p in parts), ZERO),
        fees_pln=sum((p.fees_pln for p in parts), ZERO),
        total_pl_pln=sum((p.total_pl_pln for p in parts), ZERO),
    )


@dataclass
class _Held:
    """One open position, summed over its lots (internal)."""

    account_id: str
    info: InstrumentInfo
    quantity: Decimal
    price: Decimal
    native_cost: Decimal
    value_native: Decimal
    value_pln: Decimal
    cost_pln: Decimal
    instrument_pl_pln: Decimal
    fx_pl_pln: Decimal
    fees_pln: Decimal


def tax_free(accounts: Iterable[Account]) -> frozenset[str]:
    """Accounts outside capital gains tax, where cost can follow the money rather than tax rules."""
    return frozenset(a.id for a in accounts if a.kind in (AccountKind.IKE, AccountKind.IKZE))


def value_portfolio(
    entries: Iterable[AnyEntry],
    accounts: Sequence[Account],
    instruments: Mapping[str, InstrumentInfo],
    prices: PriceSource,
    fx: FxRates,
    as_of: date,
    margin_rate: Decimal = DEFAULT_MARGIN_RATE,
) -> PortfolioValuation:
    """Value everything the ledger holds on ``as_of`` (later entries are ignored)."""
    ledger = [e for e in entries if e.on <= as_of]
    replay = replay_lots(ledger, fx, tax_free(accounts))

    held: list[_Held] = []
    for (account_id, symbol), book in replay.books.items():
        if book.quantity == 0:
            continue
        info = instruments[symbol]
        price = prices.price(symbol, as_of)
        fx_now = fx.rate_on_or_before(info.currency, as_of)
        lots = [unrealized(lot, price, fx_now) for lot in book.open_lots]
        held.append(
            _Held(
                account_id=account_id,
                info=info,
                quantity=book.quantity,
                price=price,
                native_cost=sum((lot.cost_native for lot in book.open_lots), ZERO),
                value_native=sum((u.value_native for u in lots), ZERO),
                value_pln=sum((u.value_pln for u in lots), ZERO),
                cost_pln=sum((u.cost_pln for u in lots), ZERO),
                instrument_pl_pln=sum((u.instrument_pl_pln for u in lots), ZERO),
                fx_pl_pln=sum((u.fx_pl_pln for u in lots), ZERO),
                fees_pln=sum((u.fees_pln for u in lots), ZERO),
            )
        )
    future_replay = replay_futures(ledger, fx)
    contracts: list[tuple[str, InstrumentInfo, FutureUnrealized, Decimal]] = []
    for (account_id, symbol), future_book in future_replay.books.items():
        if future_book.contracts == 0:
            continue
        info = instruments[symbol]
        price = prices.price(symbol, as_of)
        fx_now = fx.rate_on_or_before(info.currency, as_of)
        result = unrealized_future(future_book.open_lots, price, fx_now, margin_rate)
        contracts.append((account_id, info, result, price))
    return _assemble(
        held, contracts, future_replay.realized, ledger, accounts, replay.realized, fx, as_of
    )


def _cash(ledger: Sequence[AnyEntry], fx: FxRates, as_of: date) -> list[CashValuation]:
    result = []
    for (account_id, currency), amount in sorted(
        cash_balances(ledger).items(), key=lambda item: (item[0][0], item[0][1].value)
    ):
        if amount != 0:
            rate = fx.rate_on_or_before(currency, as_of)
            result.append(CashValuation(account_id, currency, amount, amount * rate))
    return result


def _assemble(
    held: Sequence[_Held],
    contracts: Sequence[tuple[str, InstrumentInfo, FutureUnrealized, Decimal]],
    future_realized: Sequence[RealizedFuture],
    ledger: Sequence[AnyEntry],
    accounts: Sequence[Account],
    realized: Sequence[RealizedPart],
    fx: FxRates,
    as_of: date,
) -> PortfolioValuation:
    cash = _cash(ledger, fx, as_of)
    total = (
        sum((h.value_pln for h in held), ZERO)
        + sum((c[2].unrealized_pl_pln for c in contracts), ZERO)
        + sum((c.value_pln for c in cash), ZERO)
    )

    def weight(value: Decimal) -> Decimal:
        return value / total if total else ZERO

    positions = tuple(
        PositionValuation(
            account_id=h.account_id,
            symbol=h.info.symbol,
            name=h.info.name,
            kind=h.info.kind,
            sleeve=h.info.sleeve,
            currency=h.info.currency,
            quantity=h.quantity,
            avg_cost_native=h.native_cost / h.quantity,
            price=h.price,
            value_native=h.value_native,
            value_pln=h.value_pln,
            cost_pln=h.cost_pln,
            instrument_pl_pln=h.instrument_pl_pln,
            fx_pl_pln=h.fx_pl_pln,
            fees_pln=h.fees_pln,
            weight=weight(h.value_pln),
        )
        for h in sorted(held, key=lambda x: (-x.value_pln, x.account_id, x.info.symbol))
    )

    futures = tuple(
        FuturePositionValuation(
            account_id=account_id,
            symbol=info.symbol,
            name=info.name,
            sleeve=info.sleeve,
            currency=info.currency,
            contracts=result.contracts,
            avg_entry_price=result.avg_entry_price,
            price=price,
            multiplier=result.multiplier,
            notional_pln=result.notional_pln,
            unrealized_pl_pln=result.unrealized_pl_pln,
            margin_pln=result.margin_pln,
            fees_pln=result.fees_pln,
            weight=weight(result.unrealized_pl_pln),
        )
        for account_id, info, result, price in sorted(contracts, key=lambda c: (c[0], c[1].symbol))
    )

    sleeve_value: dict[Sleeve, Decimal] = defaultdict(Decimal)
    sleeve_cost: dict[Sleeve, Decimal] = defaultdict(Decimal)
    for p in positions:
        sleeve_value[p.sleeve] += p.value_pln
        sleeve_cost[p.sleeve] += p.cost_pln
    for f in futures:
        sleeve_value[f.sleeve] += f.unrealized_pl_pln  # equity contribution, no cost basis
    by_sleeve = {
        sleeve: SleeveSummary(
            sleeve_value[sleeve], sleeve_cost[sleeve], weight(sleeve_value[sleeve])
        )
        for sleeve in Sleeve
    }

    by_account: dict[str, AccountSummary] = {}
    for account in accounts:
        mine = [p for p in positions if p.account_id == account.id]
        by_account[account.id] = AccountSummary(
            sum((p.value_pln for p in mine), ZERO),
            sum((c.value_pln for c in cash if c.account_id == account.id), ZERO),
            sum((p.cost_pln for p in mine), ZERO),
            sum((f.unrealized_pl_pln for f in futures if f.account_id == account.id), ZERO),
        )

    return PortfolioValuation(
        as_of=as_of,
        positions=positions,
        cash=tuple(cash),
        realized=_summarize_realized(realized, future_realized),
        by_sleeve=by_sleeve,
        by_account=by_account,
        realized_parts=tuple(realized),
        futures=futures,
    )
