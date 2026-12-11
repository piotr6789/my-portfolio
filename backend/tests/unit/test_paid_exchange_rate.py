"""On IKE the broker exchanges PLN for every foreign trade, so the PLN actually paid is known and is
the cost. Taxable accounts keep the NBP rate, which is what the tax rules use."""

from datetime import date
from decimal import Decimal

from myportfolio.domain.fx import StaticFx
from myportfolio.domain.ledger import Account, AccountKind, AnyEntry, Buy, FxConversion, Sell
from myportfolio.domain.money import Currency, Money
from myportfolio.domain.portfolio import InstrumentInfo, PortfolioValuation, Sleeve, value_portfolio

D = Decimal
PLN, EUR = Currency.PLN, Currency.EUR
INSTRUMENTS = {"ZZZ": InstrumentInfo("ZZZ", "Foreign share", "stock", EUR, Sleeve.SATELLITE)}
FX = StaticFx({EUR: {date(2026, 1, 1): D("4.00")}})


class Prices:
    def price(self, symbol: str, day: date) -> Decimal:
        return D(100)


def bought(day: int, pln: str) -> list[AnyEntry]:
    """10 units at 100 EUR, paid for with ``pln`` zloty."""
    on = date(2026, 1, day)
    return [
        FxConversion("a", on, "a:1:fx", Money(D(pln), PLN), Money(D(1000), EUR), Money(D(0), PLN)),
        Buy("a", on, "a:1", "ZZZ", D(10), D(100), EUR, Money(D(0), EUR)),
    ]


def value(kind: AccountKind, entries: list[AnyEntry]) -> PortfolioValuation:
    account = Account("a", "A", "xtb", kind, PLN)
    return value_portfolio(entries, [account], INSTRUMENTS, Prices(), FX, date(2026, 2, 1))


def test_the_cost_on_ike_is_the_zloty_actually_paid() -> None:
    position = value(AccountKind.IKE, bought(5, "4030")).positions[0]
    assert position.cost_pln == D(4030)
    assert position.value_pln == D(4000)
    assert position.unrealized_pl_pln == D(-30)


def test_a_sale_on_ike_counts_the_zloty_actually_received() -> None:
    on = date(2026, 1, 9)
    sale: list[AnyEntry] = [
        Sell("a", on, "a:2", "ZZZ", D(10), D(110), EUR, Money(D(0), EUR)),
        FxConversion("a", on, "a:2:fx", Money(D(1100), EUR), Money(D(4378), PLN), Money(D(0), EUR)),
    ]
    part = value(AccountKind.IKE, bought(5, "4030") + sale).realized_parts[0]
    assert part.total_pl_pln == D(348)


def test_a_taxable_account_keeps_the_official_rate() -> None:
    assert value(AccountKind.TAXABLE, bought(5, "4030")).positions[0].cost_pln == D(4000)
