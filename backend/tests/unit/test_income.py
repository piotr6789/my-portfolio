from datetime import date
from decimal import Decimal

from myportfolio.domain.fx import StaticFx
from myportfolio.domain.income import dividend_summary, fee_summary, ike_contributions
from myportfolio.domain.ledger import (
    Buy,
    Deposit,
    Dividend,
    Fee,
    FutureTrade,
    FxConversion,
    Sell,
)
from myportfolio.domain.money import Currency, Money

D = Decimal
PLN, USD = Currency.PLN, Currency.USD
FX = StaticFx({USD: {date(2025, 1, 2): D("4.0"), date(2026, 1, 2): D("4.5")}})
AS_OF = date(2026, 6, 30)


def m(amount: str, currency: Currency = PLN) -> Money:
    return Money.of(amount, currency)


class TestDividends:
    """US stock: 10 USD gross, 1.5 USD withheld, paid 5.3.2026 (rate before: 4.5).
    gross 45 PLN, tax 6.75, net 38.25.   Polish stock: 20 PLN gross, 0 tax.
    An old dividend (3.3.2025, 8 USD at 4.0 -> 32 PLN) is outside the trailing 12 months.
    """

    def entries(self) -> list[Dividend]:
        return [
            Dividend("usd", date(2025, 3, 3), "d0", "KO", m("8", USD), m("1.2", USD)),
            Dividend("usd", date(2026, 3, 5), "d1", "KO", m("10", USD), m("1.5", USD)),
            Dividend("ike", date(2026, 4, 10), "d2", "PKO", m("20"), m("0")),
        ]

    def test_totals_in_pln_at_the_rate_before_the_payment(self) -> None:
        s = dividend_summary(self.entries(), FX, AS_OF)
        assert s.gross_pln == D(32) + D(45) + D(20)
        assert s.withholding_pln == D("4.8") + D("6.75")
        assert s.net_pln == s.gross_pln - s.withholding_pln
        assert s.count == 3

    def test_trailing_twelve_months_exclude_older_payments(self) -> None:
        s = dividend_summary(self.entries(), FX, AS_OF)
        assert s.trailing_gross_pln == D(65)  # 45 + 20

    def test_totals_by_symbol_and_by_month(self) -> None:
        s = dividend_summary(self.entries(), FX, AS_OF)
        assert s.by_symbol["KO"].gross_pln == D(77)
        assert s.by_symbol["PKO"].net_pln == D(20)
        assert s.by_month[(2026, 3)] == D("38.25")
        assert s.by_month[(2026, 4)] == D(20)

    def test_yield_on_cost_uses_the_trailing_gross_dividends(self) -> None:
        s = dividend_summary(self.entries(), FX, AS_OF, cost_basis_pln=D(6500))
        assert s.yield_on_cost == D("0.01")  # 65 / 6500
        assert dividend_summary(self.entries(), FX, AS_OF).yield_on_cost is None
        assert (
            dividend_summary(self.entries(), FX, AS_OF, cost_basis_pln=D(0)).yield_on_cost is None
        )

    def test_payments_after_the_valuation_day_and_no_dividends(self) -> None:
        assert dividend_summary(self.entries(), FX, date(2025, 12, 31)).count == 1
        empty = dividend_summary([], FX, AS_OF)
        assert (empty.count, empty.gross_pln, empty.by_symbol) == (0, 0, {})


class TestFees:
    """Rates before the trade day: 2.1.2026 is the last one before 10.1.2026 (4.5).
    buy commission 2 USD = 9 PLN; sell commission 1 USD = 4.5; future commission 8 PLN;
    FX conversion fee 2.5 PLN; custody fee 3 PLN.  Deposits: 10000 PLN.
    """

    def entries(self):  # type: ignore[no-untyped-def]
        day = date(2026, 1, 10)
        return [
            Deposit("pln", date(2026, 1, 3), "k0", m("10000")),
            Buy("pln", day, "k1", "AAA", D(1), D(10), USD, m("2", USD)),
            Sell("pln", day, "k2", "AAA", D(1), D(11), USD, m("1", USD)),
            FutureTrade("fut", day, "k3", "F", "open", 1, D(100), D(10), PLN, m("8")),
            FxConversion("pln", day, "k4", m("100"), m("22", USD), m("2.5")),
            Fee("pln", day, "k5", m("3"), "custody"),
        ]

    def test_categories_and_total(self) -> None:
        s = fee_summary(self.entries(), FX, AS_OF)
        assert s.commissions_pln == D(9) + D("4.5") + D(8)
        assert s.fx_conversion_pln == D("2.5")
        assert s.other_pln == D(3)
        assert s.total_pln == D("27.0")

    def test_totals_per_account(self) -> None:
        s = fee_summary(self.entries(), FX, AS_OF)
        assert s.by_account["pln"].total_pln == D("19.0")
        assert s.by_account["fut"].commissions_pln == D(8)

    def test_percentage_of_invested_capital(self) -> None:
        s = fee_summary(self.entries(), FX, AS_OF, invested_pln=D(10000))
        assert s.percent_of_invested == D("0.27")  # 27 / 10000 * 100
        assert fee_summary(self.entries(), FX, AS_OF).percent_of_invested is None
        assert fee_summary(self.entries(), FX, AS_OF, invested_pln=D(0)).percent_of_invested is None

    def test_fees_after_the_valuation_day_are_ignored(self) -> None:
        late = [Fee("pln", date(2026, 12, 1), "f", m("9"), "later")]
        assert fee_summary(late, FX, AS_OF).total_pln == 0

    def test_a_ledger_without_fees_has_zero_totals(self) -> None:
        s = fee_summary([Deposit("pln", date(2026, 1, 3), "k", m("5"))], FX, AS_OF)
        assert s.total_pln == 0
        assert s.by_account == {}


class TestIke:
    def entries(self) -> list[Deposit]:
        return [
            Deposit("ike", date(2025, 2, 1), "a", m("10000")),
            Deposit("ike", date(2025, 8, 1), "b", m("5000")),
            Deposit("ike", date(2026, 2, 1), "c", m("3000")),
            Deposit("other", date(2026, 2, 1), "d", m("9999")),
        ]

    def test_contributions_per_calendar_year_against_the_limit(self) -> None:
        limits = {2025: D(26019), 2026: D(28260)}
        years = ike_contributions(self.entries(), "ike", limits, AS_OF)
        assert years[2025].contributed == D(15000)
        assert years[2025].limit == D(26019)
        assert years[2025].remaining == D(11019)
        assert years[2026].remaining == D(25260)

    def test_a_year_without_a_known_limit_has_no_remaining_headroom(self) -> None:
        years = ike_contributions(self.entries(), "ike", {2025: D(26019)}, AS_OF)
        assert years[2026].limit is None
        assert years[2026].remaining is None
        assert not years[2026].exceeded

    def test_exceeding_the_limit_is_flagged(self) -> None:
        years = ike_contributions(self.entries(), "ike", {2025: D(12000)}, AS_OF)
        assert years[2025].exceeded
        assert years[2025].remaining == D(-3000)

    def test_other_accounts_and_later_entries_do_not_count(self) -> None:
        years = ike_contributions(self.entries(), "ike", {}, date(2025, 12, 31))
        assert set(years) == {2025}
