"""Viewing in another currency converts every day at that day's rate, so the result itself differs:
in zloty it includes the exchange rate's move, in the currency the share trades in it does not."""

from datetime import date
from decimal import Decimal

from myportfolio.domain.fx import InCurrency, StaticFx, rate_before
from myportfolio.domain.ledger import Account, AccountKind, AnyEntry, Buy, FxConversion
from myportfolio.domain.money import Currency, Money
from myportfolio.domain.portfolio import InstrumentInfo, PortfolioValuation, Sleeve, value_portfolio

D = Decimal
PLN, USD = Currency.PLN, Currency.USD
INSTRUMENTS = {"ZZZ": InstrumentInfo("ZZZ", "Foreign share", "stock", USD, Sleeve.SATELLITE)}
RATES = StaticFx({USD: {date(2026, 1, 1): D(4), date(2026, 1, 20): D("3.6")}})
BUY = Buy("a", date(2026, 1, 5), "a:1", "ZZZ", D(10), D(100), USD, Money(D(0), USD))


class Prices:
    def price(self, symbol: str, day: date) -> Decimal:
        return D(110)


def value(
    currency: Currency, entries: list[AnyEntry], kind: AccountKind = AccountKind.TAXABLE
) -> PortfolioValuation:
    account = Account("a", "A", "xtb", kind, PLN)
    fx = InCurrency(RATES, currency)
    return value_portfolio(entries, [account], INSTRUMENTS, Prices(), fx, date(2026, 2, 1))


def test_in_zloty_the_result_includes_the_weaker_dollar() -> None:
    position = value(PLN, [BUY]).positions[0]
    assert position.cost_pln == D(4000)
    assert position.value_pln == D(3960)  # 1100 USD at 3.6


def test_in_dollars_only_the_share_price_counts() -> None:
    position = value(USD, [BUY]).positions[0]
    assert position.cost_pln == D(1000)  # the figures are in the viewing currency
    assert position.value_pln == D(1100)
    assert position.fx_pl_pln == 0


def test_zloty_amounts_are_converted_at_the_rate_of_their_own_day() -> None:
    fx = InCurrency(RATES, USD)
    assert rate_before(fx, PLN, date(2026, 1, 5)) == D("0.25")
    assert fx.rate_on_or_before(PLN, date(2026, 2, 1)) == D(1) / D("3.6")
    assert fx.rate_on_or_before(USD, date(2026, 2, 1)) == 1


def test_the_zloty_paid_on_ike_is_turned_into_dollars_of_that_day() -> None:
    paid = FxConversion(
        "a", BUY.on, "a:1:fx", Money(D(4040), PLN), Money(D(1000), USD), Money(D(0), PLN)
    )
    position = value(USD, [paid, BUY], AccountKind.IKE).positions[0]
    assert position.cost_pln == D(1010)  # 4040 zl at 4.00
