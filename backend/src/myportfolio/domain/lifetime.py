"""What each sleeve has earned since the portfolio began, including what was sold long ago.

Result = unrealized result of what is held + results of every sale (net of commissions) + net
dividends. The percentage is that result over the owner's money put into the sleeve: what is there
now less the result, so money from a sale that bought something again counts once. Account fees and
interest belong to no sleeve."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from myportfolio.domain.fx import FxRates
from myportfolio.domain.income import dividend_summary
from myportfolio.domain.ledger import AnyEntry
from myportfolio.domain.portfolio import InstrumentInfo, PortfolioValuation, Sleeve

ZERO = Decimal(0)


def return_on_money_put_in(result: Decimal, value: Decimal) -> Decimal | None:
    """``result`` as a percentage of ``value - result``: purchases less sales and dividends, plus
    the starting value for a period. ``None`` when as much or more has already been taken out."""
    put_in = value - result
    return result / put_in * 100 if put_in > 0 else None


@dataclass(frozen=True)
class LifetimeResult:
    result_pln: Decimal = ZERO
    value_pln: Decimal | None = ZERO  # held now; None: futures, no purchase money

    @property
    def return_pct(self) -> Decimal | None:
        if self.value_pln is None:
            return None
        return return_on_money_put_in(self.result_pln, self.value_pln)


def lifetime_by_sleeve(
    valuation: PortfolioValuation,
    entries: Iterable[AnyEntry],
    instruments: Mapping[str, InstrumentInfo],
    fx: FxRates,
) -> dict[Sleeve, LifetimeResult]:
    result: dict[Sleeve, Decimal] = dict.fromkeys(Sleeve, ZERO)
    for position in valuation.positions:
        result[position.sleeve] += position.unrealized_pl_pln
    for part in valuation.realized_parts:
        sleeve = instruments[part.symbol].sleeve
        result[sleeve] += part.total_pl_pln
    for symbol, paid in dividend_summary(entries, fx, valuation.as_of).by_symbol.items():
        result[instruments[symbol].sleeve] += paid.net_pln
    result[Sleeve.CONTRACTS] += valuation.futures_pl_pln + valuation.realized.futures_pl_pln
    return {
        s: LifetimeResult(
            result[s],
            # futures tie up no purchase money, so they get no percentage
            None if s is Sleeve.CONTRACTS else valuation.by_sleeve[s].value_pln,
        )
        for s in Sleeve
    }
