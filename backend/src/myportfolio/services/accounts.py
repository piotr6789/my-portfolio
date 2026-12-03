"""Accounts, dividends and fees: the numbers behind the Konta screen and its tabs."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from myportfolio.domain.income import (
    IkeYear,
    dividend_summary,
    fee_summary,
    ike_contributions,
)
from myportfolio.domain.ledger import AccountKind
from myportfolio.domain.money import Currency
from myportfolio.domain.portfolio import value_portfolio
from myportfolio.domain.returns import compute_returns
from myportfolio.domain.tax import TaxYear, tax_estimate
from myportfolio.services.dashboard import PortfolioContext, _month_starts

ZERO = Decimal(0)


@dataclass(frozen=True)
class CashRow:
    currency: Currency
    amount: Decimal
    value_pln: Decimal


@dataclass(frozen=True)
class AccountOverview:
    account_id: str
    name: str
    kind: AccountKind
    currency: Currency
    total_value_pln: Decimal
    positions_value_pln: Decimal
    futures_pl_pln: Decimal
    cash: tuple[CashRow, ...]
    positions_count: int
    deposits_pln: Decimal
    withdrawals_pln: Decimal
    gain_pln: Decimal
    xirr: Decimal | None
    fees_pln: Decimal
    ike: tuple[IkeYear, ...]


@dataclass(frozen=True)
class AccountsData:
    as_of: date
    total_value_pln: Decimal
    deposits_pln: Decimal
    withdrawals_pln: Decimal
    gain_pln: Decimal
    xirr: Decimal | None
    fees_pln: Decimal
    accounts: tuple[AccountOverview, ...]


def build_accounts(ctx: PortfolioContext, ike_limits: Mapping[int, Decimal]) -> AccountsData:
    valuation = value_portfolio(
        ctx.entries, ctx.accounts, ctx.instruments, ctx.prices, ctx.fx, ctx.as_of
    )
    fees = fee_summary(ctx.entries, ctx.fx, ctx.as_of)
    fees_by_account = fees.by_account or {}
    overviews = []
    for account in ctx.accounts:
        account_fees = fees_by_account.get(account.id)
        summary = valuation.by_account[account.id]
        returns = compute_returns(
            ctx.entries, ctx.fx, ctx.as_of, summary.total_value_pln, account_id=account.id
        )
        overviews.append(
            AccountOverview(
                account_id=account.id,
                name=account.name,
                kind=account.kind,
                currency=account.currency,
                total_value_pln=summary.total_value_pln,
                positions_value_pln=summary.positions_value_pln,
                futures_pl_pln=summary.futures_pl_pln,
                cash=tuple(
                    CashRow(c.currency, c.amount, c.value_pln)
                    for c in valuation.cash
                    if c.account_id == account.id
                ),
                positions_count=sum(p.account_id == account.id for p in valuation.positions)
                + sum(f.account_id == account.id for f in valuation.futures),
                deposits_pln=returns.deposits_pln,
                withdrawals_pln=returns.withdrawals_pln,
                gain_pln=returns.gain_pln,
                xirr=returns.xirr,
                fees_pln=account_fees.total_pln if account_fees else ZERO,
                ike=tuple(
                    ike_contributions(ctx.entries, account.id, ike_limits, ctx.as_of).values()
                )
                if account.kind is AccountKind.IKE
                else (),
            )
        )
    overall = compute_returns(ctx.entries, ctx.fx, ctx.as_of, valuation.total_value_pln)
    return AccountsData(
        as_of=ctx.as_of,
        total_value_pln=valuation.total_value_pln,
        deposits_pln=overall.deposits_pln,
        withdrawals_pln=overall.withdrawals_pln,
        gain_pln=overall.gain_pln,
        xirr=overall.xirr,
        fees_pln=fees.total_pln,
        accounts=tuple(overviews),
    )


@dataclass(frozen=True)
class DividendRow:
    symbol: str
    name: str
    gross_pln: Decimal
    withholding_pln: Decimal
    net_pln: Decimal
    withholding_rate_pct: Decimal  # effective: tax withheld / gross


@dataclass(frozen=True)
class DividendsData:
    as_of: date
    count: int
    gross_pln: Decimal
    withholding_pln: Decimal
    net_pln: Decimal
    trailing_gross_pln: Decimal
    yield_on_cost: Decimal | None
    rows: tuple[DividendRow, ...]
    by_month: tuple[tuple[date, Decimal], ...]  # last 12 months, net, zeros included


def build_dividends(ctx: PortfolioContext) -> DividendsData:
    valuation = value_portfolio(
        ctx.entries, ctx.accounts, ctx.instruments, ctx.prices, ctx.fx, ctx.as_of
    )
    summary = dividend_summary(ctx.entries, ctx.fx, ctx.as_of, cost_basis_pln=valuation.cost_pln)
    rows = tuple(
        sorted(
            (
                DividendRow(
                    symbol,
                    ctx.instruments[symbol].name,
                    d.gross_pln,
                    d.withholding_pln,
                    d.net_pln,
                    d.withholding_pln / d.gross_pln * 100 if d.gross_pln else ZERO,
                )
                for symbol, d in summary.by_symbol.items()
            ),
            key=lambda r: -r.net_pln,
        )
    )
    return DividendsData(
        as_of=ctx.as_of,
        count=summary.count,
        gross_pln=summary.gross_pln,
        withholding_pln=summary.withholding_pln,
        net_pln=summary.net_pln,
        trailing_gross_pln=summary.trailing_gross_pln,
        yield_on_cost=summary.yield_on_cost,
        rows=rows,
        by_month=tuple(
            (month, summary.by_month.get((month.year, month.month), ZERO))
            for month in _month_starts(ctx.as_of)
        ),
    )


@dataclass(frozen=True)
class FeeRow:
    account_id: str
    name: str
    commissions_pln: Decimal
    fx_conversion_pln: Decimal
    other_pln: Decimal

    @property
    def total_pln(self) -> Decimal:
        return self.commissions_pln + self.fx_conversion_pln + self.other_pln


@dataclass(frozen=True)
class FeesData:
    as_of: date
    commissions_pln: Decimal
    fx_conversion_pln: Decimal
    other_pln: Decimal
    percent_of_invested: Decimal | None
    deposits_pln: Decimal
    rows: tuple[FeeRow, ...]

    @property
    def total_pln(self) -> Decimal:
        return self.commissions_pln + self.fx_conversion_pln + self.other_pln


def build_fees(ctx: PortfolioContext) -> FeesData:
    deposits = compute_returns(ctx.entries, ctx.fx, ctx.as_of, ZERO).deposits_pln
    summary = fee_summary(ctx.entries, ctx.fx, ctx.as_of, invested_pln=deposits)
    by_account = summary.by_account or {}
    rows = tuple(
        FeeRow(
            a.id,
            a.name,
            by_account[a.id].commissions_pln,
            by_account[a.id].fx_conversion_pln,
            by_account[a.id].other_pln,
        )
        for a in ctx.accounts
        if a.id in by_account
    )
    return FeesData(
        as_of=ctx.as_of,
        commissions_pln=summary.commissions_pln,
        fx_conversion_pln=summary.fx_conversion_pln,
        other_pln=summary.other_pln,
        percent_of_invested=summary.percent_of_invested,
        deposits_pln=deposits,
        rows=rows,
    )


@dataclass(frozen=True)
class TaxData:
    as_of: date
    years: tuple[TaxYear, ...]
    taxable_accounts: tuple[str, ...]


def build_tax(ctx: PortfolioContext) -> TaxData:
    valuation = value_portfolio(
        ctx.entries, ctx.accounts, ctx.instruments, ctx.prices, ctx.fx, ctx.as_of
    )
    taxable = tuple(a.name for a in ctx.accounts if a.kind is AccountKind.TAXABLE)
    ids = {a.id for a in ctx.accounts if a.kind is AccountKind.TAXABLE}
    years = tax_estimate(valuation.realized_parts, ctx.entries, ctx.fx, ids, ctx.as_of)
    return TaxData(ctx.as_of, years, taxable)
