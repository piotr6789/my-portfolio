"""Income and costs: dividends with withholding tax, the fee report and IKE contributions.

Amounts are converted to PLN at the last rate *before* the payment or trade day (docs/03 section 1).
Statutory tax rates are not applied here: the amounts come from the ledger, which comes from the
broker. Entries after the valuation day are ignored.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from myportfolio.domain.fx import FxRates, rate_before
from myportfolio.domain.ledger import (
    AnyEntry,
    Buy,
    Deposit,
    Dividend,
    Fee,
    FutureTrade,
    FxConversion,
    Sell,
)

ZERO = Decimal(0)
TRAILING_DAYS = 365


# ---- Dividends -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class SymbolDividends:
    gross_pln: Decimal
    withholding_pln: Decimal

    @property
    def net_pln(self) -> Decimal:
        return self.gross_pln - self.withholding_pln


@dataclass(frozen=True)
class DividendSummary:
    count: int
    gross_pln: Decimal
    withholding_pln: Decimal
    trailing_gross_pln: Decimal  # the last 12 months
    yield_on_cost: Decimal | None  # trailing gross dividends / cost basis
    by_symbol: dict[str, SymbolDividends]
    by_month: dict[tuple[int, int], Decimal]  # (year, month) -> net dividends

    @property
    def net_pln(self) -> Decimal:
        return self.gross_pln - self.withholding_pln


def dividend_summary(
    entries: Iterable[AnyEntry],
    fx: FxRates,
    as_of: date,
    cost_basis_pln: Decimal | None = None,
) -> DividendSummary:
    window_start = as_of - timedelta(days=TRAILING_DAYS)
    gross = tax = trailing = ZERO
    count = 0
    symbol_gross: dict[str, Decimal] = defaultdict(Decimal)
    symbol_tax: dict[str, Decimal] = defaultdict(Decimal)
    months: dict[tuple[int, int], Decimal] = defaultdict(Decimal)
    for entry in entries:
        if not isinstance(entry, Dividend) or entry.on > as_of:
            continue
        rate = rate_before(fx, entry.gross.currency, entry.on)
        gross_pln = entry.gross.amount * rate
        tax_pln = entry.withholding_tax.amount * rate
        count += 1
        gross += gross_pln
        tax += tax_pln
        symbol_gross[entry.symbol] += gross_pln
        symbol_tax[entry.symbol] += tax_pln
        months[(entry.on.year, entry.on.month)] += gross_pln - tax_pln
        if entry.on > window_start:
            trailing += gross_pln
    yield_on_cost = trailing / cost_basis_pln if cost_basis_pln else None
    return DividendSummary(
        count=count,
        gross_pln=gross,
        withholding_pln=tax,
        trailing_gross_pln=trailing,
        yield_on_cost=yield_on_cost,
        by_symbol={
            s: SymbolDividends(symbol_gross[s], symbol_tax[s]) for s in sorted(symbol_gross)
        },
        by_month=dict(sorted(months.items())),
    )


# ---- Fees ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FeeBreakdown:
    commissions_pln: Decimal = ZERO
    fx_conversion_pln: Decimal = ZERO
    other_pln: Decimal = ZERO

    @property
    def total_pln(self) -> Decimal:
        return self.commissions_pln + self.fx_conversion_pln + self.other_pln


@dataclass(frozen=True)
class FeeSummary(FeeBreakdown):
    by_account: dict[str, FeeBreakdown] | None = None
    percent_of_invested: Decimal | None = None


def fee_summary(
    entries: Iterable[AnyEntry],
    fx: FxRates,
    as_of: date,
    invested_pln: Decimal | None = None,
) -> FeeSummary:
    """What the broker took: trade commissions, FX conversion fees and other fees."""
    parts: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for entry in entries:
        if entry.on > as_of:
            continue
        match entry:
            case Buy() | Sell() | FutureTrade():
                rate = rate_before(fx, entry.commission.currency, entry.on)
                parts[entry.account_id]["commissions"] += entry.commission.amount * rate
            case FxConversion():
                rate = rate_before(fx, entry.fee.currency, entry.on)
                parts[entry.account_id]["fx"] += entry.fee.amount * rate
            case Fee():
                rate = rate_before(fx, entry.amount.currency, entry.on)
                parts[entry.account_id]["other"] += entry.amount.amount * rate
            case _:
                continue
    by_account = {
        account: FeeBreakdown(p["commissions"], p["fx"], p["other"])
        for account, p in sorted(parts.items())
    }
    total = FeeBreakdown(
        sum((b.commissions_pln for b in by_account.values()), ZERO),
        sum((b.fx_conversion_pln for b in by_account.values()), ZERO),
        sum((b.other_pln for b in by_account.values()), ZERO),
    )
    percent = total.total_pln / invested_pln * 100 if invested_pln else None
    return FeeSummary(
        commissions_pln=total.commissions_pln,
        fx_conversion_pln=total.fx_conversion_pln,
        other_pln=total.other_pln,
        by_account=by_account,
        percent_of_invested=percent,
    )


# ---- IKE -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class IkeYear:
    year: int
    contributed: Decimal
    limit: Decimal | None  # yearly limit, when known

    @property
    def remaining(self) -> Decimal | None:
        return self.limit - self.contributed if self.limit is not None else None

    @property
    def exceeded(self) -> bool:
        return self.limit is not None and self.contributed > self.limit


def ike_contributions(
    entries: Iterable[AnyEntry],
    account_id: str,
    limits: Mapping[int, Decimal],
    as_of: date,
) -> dict[int, IkeYear]:
    """Deposits into one account per calendar year against the (configured) yearly limits."""
    totals: dict[int, Decimal] = defaultdict(Decimal)
    for entry in entries:
        if isinstance(entry, Deposit) and entry.account_id == account_id and entry.on <= as_of:
            totals[entry.on.year] += entry.amount.amount
    return {
        year: IkeYear(year, contributed, limits.get(year))
        for year, contributed in sorted(totals.items())
    }
