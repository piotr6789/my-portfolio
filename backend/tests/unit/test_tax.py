from datetime import date
from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from myportfolio.domain.ledger import Dividend
from myportfolio.domain.lots import RealizedPart
from myportfolio.domain.money import Currency, Money
from myportfolio.domain.tax import TaxYear, tax_estimate

D = Decimal


class Fx:
    def rate_on_or_before(self, currency: Currency, day: date) -> Decimal:
        return {Currency.USD: D("4"), Currency.PLN: D(1)}[currency]


def part(account: str, sold: date, buy: str, sell: str, qty: str = "10") -> RealizedPart:
    return RealizedPart(
        "AAA", account, Currency.USD, date(2025, 1, 10), sold, D(qty),
        D(buy), D(sell), D("4"), D("4"), D("1"), D("1"),
    )  # fmt: skip


def dividend(account: str, on: date, gross: str, tax: str) -> Dividend:
    return Dividend(
        account,
        on,
        f"{account}:{on}",
        "AAA",
        Money(D(gross), Currency.USD),
        Money(D(tax), Currency.USD),
    )


class TestTaxEstimate:
    def test_gain_is_proceeds_minus_cost_with_commissions_at_19_percent(self) -> None:
        # buy 10 @ 100 + 1 fee = 1001 USD, sell 10 @ 120 - 1 fee = 1199 USD, both at 4.00
        years = tax_estimate(
            [part("pln", date(2026, 3, 1), "100", "120")], [], Fx(), {"pln"}, date(2026, 12, 3)
        )
        (y,) = years
        assert (y.year, y.revenue_pln, y.cost_pln) == (2026, D(4796), D(4004))
        assert y.gain_pln == D(792)
        assert y.capital_tax_pln == D("150.48")
        assert y.total_pln == D("150.48")

    def test_losses_net_against_gains_within_the_year_and_never_make_tax_negative(self) -> None:
        win = part("pln", date(2026, 3, 1), "100", "120")
        loss = part("pln", date(2026, 4, 1), "100", "50")
        (y,) = tax_estimate([win, loss], [], Fx(), {"pln"}, date(2026, 12, 3))
        assert y.gain_pln == D(792) + D(4 * (10 * 50 - 1) - 4 * (10 * 100 + 1))
        assert y.gain_pln < 0
        assert y.capital_tax_pln == 0

    def test_ike_and_later_entries_are_left_out(self) -> None:
        parts = [
            part("ike", date(2026, 3, 1), "100", "120"),
            part("pln", date(2027, 1, 5), "1", "2"),
        ]
        assert tax_estimate(parts, [], Fx(), {"pln"}, date(2026, 12, 3)) == ()

    def test_dividends_are_taxed_at_19_percent_less_the_tax_withheld(self) -> None:
        entries = [
            dividend("pln", date(2026, 5, 5), "100", "15"),
            dividend("ike", date(2026, 5, 5), "9", "1"),
        ]
        (y,) = tax_estimate([], entries, Fx(), {"pln"}, date(2026, 12, 3))
        assert y.dividends_gross_pln == D(400)
        assert y.dividends_withheld_pln == D(60)
        assert y.dividend_tax_due_pln == D(16)  # 76 - 60

    def test_tax_withheld_above_19_percent_is_credited_only_up_to_19_percent(self) -> None:
        (y,) = tax_estimate(
            [], [dividend("pln", date(2026, 5, 5), "100", "30")], Fx(), {"pln"}, date(2026, 12, 3)
        )
        assert y.dividend_tax_due_pln == 0

    def test_years_are_listed_in_order(self) -> None:
        parts = [part("pln", date(2026, 3, 1), "1", "2"), part("pln", date(2025, 3, 1), "1", "2")]
        assert [y.year for y in tax_estimate(parts, [], Fx(), {"pln"}, date(2026, 12, 3))] == [
            2025,
            2026,
        ]


amount = st.decimals(min_value=0, max_value=10**7, places=2)


@given(amount, amount, amount, amount)
def test_tax_is_never_negative_and_credit_never_exceeds_the_tax(
    revenue: Decimal, cost: Decimal, gross: Decimal, withheld: Decimal
) -> None:
    y = TaxYear(2026, revenue, cost, gross, withheld)
    assert y.capital_tax_pln >= 0
    assert 0 <= y.dividend_tax_due_pln <= gross * D("0.19")
    assert y.total_pln == y.capital_tax_pln + y.dividend_tax_due_pln
