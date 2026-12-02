from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from myportfolio.domain.fx import StaticFx
from myportfolio.domain.ledger import Deposit, Withdrawal
from myportfolio.domain.money import Currency, Money
from myportfolio.domain.returns import PeriodReturn, compute_returns, modified_dietz, xirr

D = Decimal
PLN, USD = Currency.PLN, Currency.USD
START = date(2026, 1, 1)


class TestXirrOracles:
    def test_excel_documentation_example(self) -> None:
        """The XIRR example from Microsoft's documentation: 0.373362535 (37.34%)."""
        flows = [
            (date(2008, 1, 1), D(-10000)),
            (date(2008, 3, 1), D(2750)),
            (date(2008, 10, 30), D(4250)),
            (date(2009, 2, 15), D(3250)),
            (date(2009, 4, 1), D(2750)),
        ]
        rate = xirr(flows)
        assert rate is not None
        assert abs(rate - D("0.373362535")) < D("1e-8")

    def test_one_year_single_deposit_equals_the_simple_return(self) -> None:
        rate = xirr([(START, D(-1000)), (START + timedelta(days=365), D(1100))])
        assert rate is not None
        assert abs(rate - D("0.10")) < D("1e-12")

    def test_two_years_is_the_square_root_of_the_growth(self) -> None:
        rate = xirr([(START, D(-1000)), (START + timedelta(days=730), D(1210))])
        assert rate is not None
        assert abs(rate - D("0.10")) < D("1e-12")  # 1.21 ** (1/2) - 1

    def test_a_loss_gives_a_negative_rate(self) -> None:
        rate = xirr([(START, D(-1000)), (START + timedelta(days=365), D(800))])
        assert rate is not None
        assert abs(rate - D("-0.20")) < D("1e-12")

    def test_order_of_the_flows_does_not_matter(self) -> None:
        flows = [
            (START, D(-100)),
            (START + timedelta(days=200), D(-50)),
            (START + timedelta(days=400), D(170)),
        ]
        shuffled = [flows[2], flows[0], flows[1]]
        assert xirr(flows) == xirr(shuffled)


class TestXirrEdgeCases:
    def test_no_sign_change_has_no_rate(self) -> None:
        assert xirr([(START, D(-100)), (START + timedelta(days=10), D(-5))]) is None
        assert xirr([(START, D(100)), (START + timedelta(days=10), D(5))]) is None

    def test_fewer_than_two_flows_or_a_single_day_has_no_rate(self) -> None:
        assert xirr([]) is None
        assert xirr([(START, D(-100))]) is None
        assert xirr([(START, D(-100)), (START, D(110))]) is None

    def test_zero_flows_are_ignored(self) -> None:
        with_zero = [
            (START, D(-100)),
            (START + timedelta(days=50), D(0)),
            (START + timedelta(days=365), D(110)),
        ]
        assert xirr(with_zero) == xirr([with_zero[0], with_zero[2]])

    def test_a_near_total_loss_in_a_month_is_outside_the_supported_range(self) -> None:
        # losing 80% in 30 days is -99.9999997% per year: beyond the solver's bracket
        assert xirr([(START, D(-100)), (START + timedelta(days=30), D(20))]) is None

    def test_an_extreme_gain_is_reported_as_none_not_a_crash(self) -> None:
        # +99900% in 30 days is far beyond +10^6 % per year
        assert xirr([(START, D(-1)), (START + timedelta(days=30), D(1000))]) is None

    def test_a_large_but_representable_rate_is_found(self) -> None:
        rate = xirr([(START, D(-100)), (START + timedelta(days=365), D(1000))])
        assert rate is not None
        assert abs(rate - 9) < D("1e-12")  # +900% in a year


class TestXirrProperties:
    @settings(max_examples=60, deadline=None)
    @given(
        st.decimals(D("100"), D("100000"), places=2),
        st.decimals(D("0.5"), D("4"), places=3),
        st.integers(90, 2000),  # shorter, extreme periods are covered by the None tests
    )
    def test_matches_the_closed_form_for_one_deposit_and_one_terminal_value(
        self, deposit: Decimal, growth: Decimal, days: int
    ) -> None:
        rate = xirr([(START, -deposit), (START + timedelta(days=days), deposit * growth)])
        assert rate is not None
        expected = (growth ** (D(365) / D(days))) - 1
        assert abs(rate - expected) < D("1e-9") * (1 + abs(expected))

    @settings(max_examples=40, deadline=None)
    @given(st.decimals(D("2"), D("1000"), places=2))
    def test_scaling_all_flows_does_not_change_the_rate(self, factor: Decimal) -> None:
        flows = [
            (START, D(-100)),
            (START + timedelta(days=100), D(-40)),
            (START + timedelta(days=500), D(190)),
        ]
        scaled = [(d, amount * factor) for d, amount in flows]
        a, b = xirr(flows), xirr(scaled)
        assert a is not None
        assert b is not None
        assert abs(a - b) < D("1e-12")


class TestComputeReturns:
    """Deposit 100 USD on 5.1.2026 (last rate before: 4.0 -> 400 PLN), deposit 1000 PLN on 1.2.2026,
    withdraw 200 PLN on 1.3.2026. Value on 1.1.2027 is 1500 PLN.

    gain = 1500 + 200 - (400 + 1000) = 300
    """

    def fx(self) -> StaticFx:
        return StaticFx({USD: {date(2026, 1, 2): D("4.0"), date(2026, 1, 20): D("4.1")}})

    def entries(self) -> list[Deposit | Withdrawal]:
        return [
            Deposit("usd", date(2026, 1, 5), "k1", Money.of("100", USD)),
            Deposit("pln", date(2026, 2, 1), "k2", Money.of("1000", PLN)),
            Withdrawal("pln", date(2026, 3, 1), "k3", Money.of("200", PLN)),
        ]

    def test_totals_and_gain(self) -> None:
        r = compute_returns(self.entries(), self.fx(), date(2027, 1, 1), D(1500))
        assert r.deposits_pln == D(1400)
        assert r.withdrawals_pln == D(200)
        assert r.gain_pln == D(300)
        assert r.value_pln == D(1500)

    def test_the_xirr_is_consistent_with_the_cash_flows(self) -> None:
        r = compute_returns(self.entries(), self.fx(), date(2027, 1, 1), D(1500))
        assert r.xirr is not None
        flows = [
            (date(2026, 1, 5), D(-400)),
            (date(2026, 2, 1), D(-1000)),
            (date(2026, 3, 1), D(200)),
            (date(2027, 1, 1), D(1500)),
        ]
        assert r.xirr == xirr(flows)
        assert D("0.1") < r.xirr < D("0.4")

    def test_a_single_account_can_be_selected(self) -> None:
        r = compute_returns(self.entries(), self.fx(), date(2027, 1, 1), D(1100), account_id="pln")
        assert r.deposits_pln == D(1000)
        assert r.withdrawals_pln == D(200)
        assert r.gain_pln == D(300)

    def test_entries_after_the_valuation_day_are_ignored(self) -> None:
        r = compute_returns(self.entries(), self.fx(), date(2026, 2, 15), D(1450))
        assert r.deposits_pln == D(1400)
        assert r.withdrawals_pln == 0

    def test_trades_and_other_entries_are_not_cash_flows(self) -> None:
        from myportfolio.domain.ledger import Buy

        trade = Buy("pln", date(2026, 2, 2), "b", "X", D(1), D(5), PLN, Money.of("0", PLN))
        r = compute_returns([*self.entries(), trade], self.fx(), date(2027, 1, 1), D(1500))
        assert r.deposits_pln == D(1400)
        assert len(r.flows) == 4  # three cash movements and the terminal value

    def test_no_money_in_means_no_rate_and_a_plain_gain(self) -> None:
        r = compute_returns([], self.fx(), date(2027, 1, 1), D(0))
        assert r.xirr is None
        assert r.gain_pln == 0


class TestModifiedDietz:
    """A period of 100 days. Start 1000, end 1200, a deposit of 100 on day 50.

    gain = 1200 - 1000 - 100 = 100;  weighted capital = 1000 + 100 * (100 - 50) / 100 = 1050
    return = 100 / 1050 = 9.5238...%
    """

    D0 = date(2026, 1, 1)
    D1 = D0 + timedelta(days=100)
    MID = D0 + timedelta(days=50)

    def run(
        self, end: str = "1200", flows: list[tuple[date, Decimal]] | None = None
    ) -> PeriodReturn:
        deposits = [(self.MID, D(100))] if flows is None else flows
        result = modified_dietz(D(1000), D(end), deposits, self.D0, self.D1)
        assert result is not None
        return result

    def test_hand_computed_example(self) -> None:
        result = self.run()
        assert result.gain == D(100)
        assert abs(result.return_pct - D(100) / D(1050) * 100) < D("1e-20")

    def test_without_flows_it_is_the_plain_return(self) -> None:
        assert self.run(flows=[]).return_pct == D(20)

    def test_a_deposit_alone_is_not_a_gain(self) -> None:
        result = self.run(end="1100")  # the deposit of 100 explains the whole increase
        assert (result.gain, result.return_pct) == (0, 0)

    def test_a_withdrawal_is_a_negative_flow(self) -> None:
        result = modified_dietz(D(1000), D(950), [(self.MID, D(-100))], self.D0, self.D1)
        assert result is not None
        assert result.gain == D(50)  # 950 - 1000 + 100

    def test_flows_on_the_boundaries_are_handled(self) -> None:
        at_end = modified_dietz(D(1000), D(1100), [(self.D1, D(100))], self.D0, self.D1)
        assert at_end is not None
        assert at_end.return_pct == 0  # deposited on the last day: weight 0, gain 0
        at_start = modified_dietz(D(1000), D(1300), [(self.D0, D(100))], self.D0, self.D1)
        assert at_start is not None
        assert abs(at_start.return_pct - D(200) / D(1100) * 100) < D("1e-20")

    def test_no_capital_or_no_period_means_no_return(self) -> None:
        assert modified_dietz(D(0), D(100), [], self.D0, self.D1) is None
        assert modified_dietz(D(100), D(110), [], self.D0, self.D0) is None

    @settings(max_examples=60, deadline=None)
    @given(
        st.decimals(D("100"), D("100000"), places=2),
        st.decimals(D("-0.5"), D("2"), places=3),
    )
    def test_without_flows_it_equals_end_over_start_minus_one(
        self, start: Decimal, growth: Decimal
    ) -> None:
        result = modified_dietz(start, start * (1 + growth), [], self.D0, self.D1)
        assert result is not None
        assert abs(result.return_pct - growth * 100) < D("1e-18")
