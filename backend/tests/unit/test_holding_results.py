"""Hand-computed results per instrument, and the identity that ties them to the values."""

from datetime import date
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from myportfolio.domain.fx import StaticFx
from myportfolio.domain.holding_results import PeriodResult, results_by_symbol
from myportfolio.domain.ledger import AnyEntry, Buy, Dividend, FutureTrade, Receipt, Sell
from myportfolio.domain.money import Currency, Money

D = Decimal
START = date(2026, 1, 31)
END = date(2026, 3, 31)
FX = StaticFx({Currency.USD: {date(2025, 1, 1): D(4)}})


def pln(amount: str) -> Money:
    return Money(D(amount), Currency.PLN)


def buy(on: date, quantity: str, price: str, fee: str = "0", symbol: str = "AAA") -> Buy:
    return Buy("a", on, f"b{on}{quantity}", symbol, D(quantity), D(price), Currency.PLN, pln(fee))


def sell(on: date, quantity: str, price: str, fee: str = "0") -> Sell:
    return Sell("a", on, f"s{on}", "AAA", D(quantity), D(price), Currency.PLN, pln(fee))


def result(entries: list[AnyEntry], opening: str, closing: str) -> PeriodResult:
    return results_by_symbol(entries, FX, {"AAA": D(opening)}, {"AAA": D(closing)}, START, END)[
        "AAA"
    ]


def test_a_position_held_all_period_earns_its_price_move() -> None:
    held = buy(date(2026, 1, 5), "10", "90")  # before the period: already in the opening value
    assert result([held], "1000", "1100") == PeriodResult(D(100), D(10))


def test_a_purchase_is_not_a_gain_and_joins_the_money_at_work() -> None:
    # 1000 held + 495 + 5 fee bought, worth 1650 at the end: 150 on 1500
    entries: list[AnyEntry] = [buy(date(2026, 2, 10), "5", "99", fee="5")]
    assert result(entries, "1000", "1650") == PeriodResult(D(150), D(10))


def test_sales_and_net_dividends_count_towards_the_result() -> None:
    entries: list[AnyEntry] = [
        sell(date(2026, 2, 10), "5", "120", fee="10"),  # 590 received
        Dividend("a", date(2026, 3, 1), "d", "AAA", pln("50"), pln("10")),  # 40 net
    ]
    # 550 - 1000 + 590 + 40 = 180
    assert result(entries, "1000", "550") == PeriodResult(D(180), D(18))


def test_the_first_day_of_the_period_belongs_to_the_opening_value() -> None:
    assert result([buy(START, "10", "100")], "1000", "1000").gain == 0


def test_nothing_after_the_end_is_counted() -> None:
    assert result([buy(date(2026, 4, 1), "10", "100")], "1000", "1000").gain == 0


def test_shares_received_for_free_are_all_gain() -> None:
    free = Receipt("a", date(2026, 2, 10), "r", "AAA", D(1), D(100), Currency.PLN, pln("0"))
    assert result([free], "1000", "1100").gain == 100


def test_a_foreign_purchase_is_converted_at_the_rate_of_its_day() -> None:
    usd = Money(D(0), Currency.USD)
    entry = Buy("a", date(2026, 2, 10), "u", "AAA", D(1), D(100), Currency.USD, usd)
    assert result([entry], "0", "440") == PeriodResult(D(40), D(10))


def test_a_symbol_new_to_the_list_with_no_money_at_work_has_no_percentage() -> None:
    assert result([], "0", "0") == PeriodResult(D(0), None)


def future(on: date, side: str, contracts: int, price: str) -> FutureTrade:
    return FutureTrade(
        "a", on, f"{side}{on}", "FUT", side, contracts, D(price), D(10), Currency.PLN, pln("5")
    )


def test_futures_show_an_amount_without_a_percentage() -> None:
    entries: list[AnyEntry] = [
        future(date(2026, 1, 5), "open", 2, "100"),
        future(date(2026, 2, 10), "close", 1, "130"),  # 300 realized, 5 commission
    ]
    got = results_by_symbol(entries, FX, {"FUT": D(200)}, {"FUT": D(150)}, START, END)["FUT"]
    # 150 - 200 + 300 - 5
    assert got == PeriodResult(D(245), None)


amounts = st.integers(min_value=0, max_value=10**6).map(Decimal)


@given(opening=amounts, closing=amounts, bought=st.integers(min_value=1, max_value=10**4))
def test_the_gain_is_the_change_in_value_beyond_what_was_paid(
    opening: Decimal, closing: Decimal, bought: int
) -> None:
    entries: list[AnyEntry] = [buy(date(2026, 2, 10), "1", str(bought))]
    got = results_by_symbol(entries, FX, {"AAA": opening}, {"AAA": closing}, START, END)["AAA"]
    assert got.gain == closing - opening - bought
