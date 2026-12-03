"""Polish PIT-38 estimate for taxable accounts (docs/03 section 8).

An estimate for the owner's own control, never filing advice. Per calendar year:

* capital gains: proceeds minus cost (commissions included) of FIFO lots sold on taxable accounts,
  each converted with the NBP rate of the last day before its purchase or sale, gains and losses
  netted within the year, 19% on a positive result (losses are not carried over here);
* foreign dividends: 19% of the gross dividend in PLN, reduced by the tax withheld at source up to
  that 19% (the treaty rate cap is not modelled: the amount actually withheld is credited, limited
  to 19%). Dividends already taxed in Poland are covered by the 19% withheld, so nothing is due.

IKE and IKZE are outside this estimate. Rates and rules are marked unverified in the docs."""

from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from myportfolio.domain.fx import FxRates, rate_before
from myportfolio.domain.ledger import AnyEntry, Dividend
from myportfolio.domain.lots import RealizedPart

ZERO = Decimal(0)
TAX_RATE = Decimal("0.19")


@dataclass(frozen=True)
class TaxYear:
    year: int
    revenue_pln: Decimal
    cost_pln: Decimal
    dividends_gross_pln: Decimal
    dividends_withheld_pln: Decimal

    @property
    def gain_pln(self) -> Decimal:
        return self.revenue_pln - self.cost_pln

    @property
    def capital_tax_pln(self) -> Decimal:
        return max(self.gain_pln, ZERO) * TAX_RATE

    @property
    def dividend_tax_due_pln(self) -> Decimal:
        full = self.dividends_gross_pln * TAX_RATE
        return full - min(self.dividends_withheld_pln, full)

    @property
    def total_pln(self) -> Decimal:
        return self.capital_tax_pln + self.dividend_tax_due_pln


def tax_estimate(
    parts: Iterable[RealizedPart],
    entries: Iterable[AnyEntry],
    fx: FxRates,
    taxable_accounts: Collection[str],
    as_of: date,
) -> tuple[TaxYear, ...]:
    revenue: dict[int, Decimal] = defaultdict(Decimal)
    cost: dict[int, Decimal] = defaultdict(Decimal)
    gross: dict[int, Decimal] = defaultdict(Decimal)
    withheld: dict[int, Decimal] = defaultdict(Decimal)
    for part in parts:
        if part.account_id in taxable_accounts and part.sold_on <= as_of:
            revenue[part.sold_on.year] += part.proceeds_pln
            cost[part.sold_on.year] += part.cost_pln
    for entry in entries:
        if (
            isinstance(entry, Dividend)
            and entry.account_id in taxable_accounts
            and entry.on <= as_of
        ):
            rate = rate_before(fx, entry.gross.currency, entry.on)
            gross[entry.on.year] += entry.gross.amount * rate
            withheld[entry.on.year] += entry.withholding_tax.amount * rate
    years = sorted(set(revenue) | set(gross))
    return tuple(TaxYear(y, revenue[y], cost[y], gross[y], withheld[y]) for y in years)
