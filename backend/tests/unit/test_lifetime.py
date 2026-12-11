"""A sleeve's result since the start counts what was sold, not only what is still held."""

from datetime import date
from decimal import Decimal

from myportfolio.domain.fx import StaticFx
from myportfolio.domain.ledger import Account, AccountKind, Buy, Dividend, Sell
from myportfolio.domain.lifetime import lifetime_by_sleeve
from myportfolio.domain.money import Currency, Money
from myportfolio.domain.portfolio import InstrumentInfo, Sleeve, value_portfolio

D = Decimal
PLN = Currency.PLN
ACCOUNT = Account("a", "A", "xtb", AccountKind.TAXABLE, PLN)
INSTRUMENTS = {
    "ETFX": InstrumentInfo("ETFX", "Sold fund", "etf", PLN, Sleeve.CORE),
    "STKY": InstrumentInfo("STKY", "Held share", "stock", PLN, Sleeve.SATELLITE),
}


class Prices:
    def price(self, symbol: str, day: date) -> Decimal:
        return D(120)


def trade(kind: type[Buy] | type[Sell], symbol: str, day: int, price: str) -> Buy | Sell:
    return kind(
        "a", date(2026, 1, day), f"{symbol}{day}", symbol, D(10), D(price), PLN, Money(D(0), PLN)
    )


def lifetime(entries: list[object]) -> dict[Sleeve, object]:
    fx = StaticFx({})
    valuation = value_portfolio(
        entries,
        [ACCOUNT],
        INSTRUMENTS,
        Prices(),
        fx,
        date(2026, 2, 1),  # type: ignore[arg-type]
    )
    return lifetime_by_sleeve(valuation, entries, INSTRUMENTS, fx)  # type: ignore[arg-type,return-value]


def test_a_sleeve_with_nothing_held_still_shows_what_it_earned() -> None:
    entries = [trade(Buy, "ETFX", 5, "100"), trade(Sell, "ETFX", 9, "130")]
    core = lifetime(entries)[Sleeve.CORE]
    assert core.result_pln == D(300)  # type: ignore[attr-defined]
    assert core.return_pct == D(30)  # type: ignore[attr-defined]


def test_held_positions_and_net_dividends_count_too() -> None:
    dividend = Dividend("a", date(2026, 1, 20), "div", "STKY", Money(D(50), PLN), Money(D(10), PLN))
    satellite = lifetime([trade(Buy, "STKY", 5, "100"), dividend])[Sleeve.SATELLITE]
    assert satellite.result_pln == D(240)  # type: ignore[attr-defined]  # 200 unrealized + 40 net
    assert satellite.return_pct == D(24)  # type: ignore[attr-defined]


def test_an_unused_sleeve_has_no_percentage() -> None:
    assert lifetime([])[Sleeve.CRYPTO].return_pct is None  # type: ignore[attr-defined]
