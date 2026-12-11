"""What each sleeve has earned since the portfolio began, including what was sold long ago.

Result = unrealized result of what is held + results of every sale (net of commissions) + net
dividends. The percentage is that result over everything ever invested in the sleeve (the cost of
what is held plus the cost of what was sold). Account fees and interest belong to no sleeve."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from myportfolio.domain.fx import FxRates
from myportfolio.domain.income import dividend_summary
from myportfolio.domain.ledger import AnyEntry
from myportfolio.domain.portfolio import InstrumentInfo, PortfolioValuation, Sleeve

ZERO = Decimal(0)


@dataclass(frozen=True)
class LifetimeResult:
    result_pln: Decimal = ZERO
    invested_pln: Decimal = ZERO

    @property
    def return_pct(self) -> Decimal | None:
        return self.result_pln / self.invested_pln * 100 if self.invested_pln else None


def lifetime_by_sleeve(
    valuation: PortfolioValuation,
    entries: Iterable[AnyEntry],
    instruments: Mapping[str, InstrumentInfo],
    fx: FxRates,
) -> dict[Sleeve, LifetimeResult]:
    result: dict[Sleeve, Decimal] = dict.fromkeys(Sleeve, ZERO)
    invested: dict[Sleeve, Decimal] = dict.fromkeys(Sleeve, ZERO)
    for position in valuation.positions:
        result[position.sleeve] += position.unrealized_pl_pln
        invested[position.sleeve] += position.cost_pln
    for part in valuation.realized_parts:
        sleeve = instruments[part.symbol].sleeve
        result[sleeve] += part.total_pl_pln
        invested[sleeve] += part.cost_pln
    for symbol, paid in dividend_summary(entries, fx, valuation.as_of).by_symbol.items():
        result[instruments[symbol].sleeve] += paid.net_pln
    result[Sleeve.CONTRACTS] += valuation.futures_pl_pln + valuation.realized.futures_pl_pln
    return {s: LifetimeResult(result[s], invested[s]) for s in Sleeve}
