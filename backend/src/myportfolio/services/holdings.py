"""Holdings per sleeve: the detail behind the Core / Satellite / Contracts cards.

Pure numbers from the calculation engine. Spot positions carry the instrument / FX / fee split of
their result; futures carry exposure, estimated margin and their unrealized result.
"""

from dataclasses import dataclass
from decimal import Decimal

from myportfolio.domain.lifetime import lifetime_by_sleeve
from myportfolio.domain.money import Currency
from myportfolio.domain.portfolio import Sleeve, value_portfolio
from myportfolio.domain.targets import TargetGap
from myportfolio.services.dashboard import SLEEVE_META, PortfolioContext, sleeve_gap

ZERO = Decimal(0)


@dataclass(frozen=True)
class HoldingRow:
    account_id: str
    account_name: str
    symbol: str
    name: str
    kind: str
    currency: Currency
    quantity: Decimal
    avg_cost: Decimal  # per unit, native currency, commission included
    price: Decimal  # native currency
    value_pln: Decimal
    cost_pln: Decimal
    instrument_pl_pln: Decimal
    fx_pl_pln: Decimal
    fees_pln: Decimal
    weight_in_sleeve: Decimal

    @property
    def unrealized_pl_pln(self) -> Decimal:
        return self.value_pln - self.cost_pln

    @property
    def return_pct(self) -> Decimal | None:
        return self.unrealized_pl_pln / self.cost_pln * 100 if self.cost_pln else None


@dataclass(frozen=True)
class FutureRow:
    account_id: str
    account_name: str
    symbol: str
    name: str
    currency: Currency
    contracts: int
    avg_entry_price: Decimal
    price: Decimal
    multiplier: Decimal
    notional_pln: Decimal
    margin_pln: Decimal
    unrealized_pl_pln: Decimal
    fees_pln: Decimal


@dataclass(frozen=True)
class SleevePage:
    sleeve: Sleeve
    name: str
    caption: str
    weight: Decimal  # share of the total portfolio value
    value_pln: Decimal
    cost_pln: Decimal
    instrument_pl_pln: Decimal
    fx_pl_pln: Decimal
    fees_pln: Decimal
    holdings: tuple[HoldingRow, ...]
    futures: tuple[FutureRow, ...]
    gap: TargetGap | None = None
    lifetime_pl_pln: Decimal = ZERO  # since the start, sales and dividends included
    lifetime_return_pct: Decimal | None = None

    @property
    def unrealized_pl_pln(self) -> Decimal:
        return self.value_pln - self.cost_pln if self.holdings else self.value_pln

    @property
    def return_pct(self) -> Decimal | None:
        return self.unrealized_pl_pln / self.cost_pln * 100 if self.cost_pln else None

    @property
    def exposure_pln(self) -> Decimal:
        return sum((f.notional_pln for f in self.futures), ZERO)

    @property
    def margin_pln(self) -> Decimal:
        return sum((f.margin_pln for f in self.futures), ZERO)


def build_sleeve_page(ctx: PortfolioContext, sleeve: Sleeve) -> SleevePage:
    valuation = value_portfolio(
        ctx.entries, ctx.accounts, ctx.instruments, ctx.prices, ctx.fx, ctx.as_of
    )
    names = {a.id: a.name for a in ctx.accounts}
    mine = [p for p in valuation.positions if p.sleeve is sleeve]
    sleeve_value = sum((p.value_pln for p in mine), ZERO)
    holdings = tuple(
        HoldingRow(
            p.account_id,
            names[p.account_id],
            p.symbol,
            p.name,
            p.kind,
            p.currency,
            p.quantity,
            p.avg_cost_native,
            p.price,
            p.value_pln,
            p.cost_pln,
            p.instrument_pl_pln,
            p.fx_pl_pln,
            p.fees_pln,
            p.value_pln / sleeve_value if sleeve_value else ZERO,
        )
        for p in mine  # already largest first
    )
    futures = tuple(
        FutureRow(
            f.account_id,
            names[f.account_id],
            f.symbol,
            f.name,
            f.currency,
            f.contracts,
            f.avg_entry_price,
            f.price,
            f.multiplier,
            f.notional_pln,
            f.margin_pln,
            f.unrealized_pl_pln,
            f.fees_pln,
        )
        for f in valuation.futures
        if f.sleeve is sleeve
    )
    name, caption, _ = SLEEVE_META[sleeve]
    lifetime = lifetime_by_sleeve(valuation, ctx.entries, ctx.instruments, ctx.fx)[sleeve]
    summary = valuation.by_sleeve[sleeve]
    return SleevePage(
        sleeve=sleeve,
        name=name,
        caption=caption,
        weight=summary.weight,
        value_pln=summary.value_pln,
        cost_pln=summary.cost_pln,
        instrument_pl_pln=sum((h.instrument_pl_pln for h in holdings), ZERO),
        fx_pl_pln=sum((h.fx_pl_pln for h in holdings), ZERO),
        fees_pln=sum((h.fees_pln for h in holdings), ZERO),
        gap=sleeve_gap(ctx.targets, sleeve, valuation.by_sleeve),
        holdings=holdings,
        futures=futures,
        lifetime_pl_pln=lifetime.result_pln,
        lifetime_return_pct=lifetime.return_pct,
    )
