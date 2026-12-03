from collections import defaultdict
from datetime import date
from decimal import Decimal

import pytest

from myportfolio.demo.ledger import (
    ACCOUNTS,
    IKE_YEARLY_LIMIT_PLN,
    MIN_COMMISSION,
    DemoLedger,
    build_demo_ledger,
    demo_fx_rate,
)
from myportfolio.demo.snapshot import Snapshot, load_snapshot
from myportfolio.demo.universe import UNIVERSE
from myportfolio.domain.ledger import (
    Buy,
    Deposit,
    Dividend,
    FutureTrade,
    FxConversion,
    Sell,
    first_negative_balance,
    positions,
)
from myportfolio.domain.money import Currency

D = Decimal


@pytest.fixture(scope="module")
def snapshot() -> Snapshot:
    return load_snapshot()


@pytest.fixture(scope="module")
def ledger(snapshot: Snapshot) -> DemoLedger:
    return build_demo_ledger(snapshot)


class TestSoundness:
    def test_cash_never_goes_negative_at_any_point(self, ledger: DemoLedger) -> None:
        assert first_negative_balance(ledger.entries) is None

    def test_positions_replay_without_oversold_shares(self, ledger: DemoLedger) -> None:
        assert positions(ledger.entries)  # raises on a negative position

    def test_every_demo_instrument_is_held_somewhere(self, ledger: DemoLedger) -> None:
        held = {symbol for (_, symbol) in positions(ledger.entries)}
        assert held == {spec.symbol for spec in UNIVERSE}

    def test_entries_are_chronological_dated_before_the_snapshot_with_unique_keys(
        self, ledger: DemoLedger
    ) -> None:
        days = [e.on for e in ledger.entries]
        assert days == sorted(days)
        assert max(days) <= ledger.snapshot.as_of
        keys = [e.key for e in ledger.entries]
        assert keys == [f"demo-{n:04d}" for n in range(1, len(keys) + 1)]

    def test_building_twice_gives_the_same_ledger(self, snapshot: Snapshot) -> None:
        assert build_demo_ledger(snapshot) == build_demo_ledger(snapshot)

    def test_five_accounts_with_the_intended_kinds(self, ledger: DemoLedger) -> None:
        assert [a.id for a in ledger.accounts] == ["ike", "pln", "eur", "usd", "futures"]
        assert [a.kind.value for a in ACCOUNTS] == [
            "ike",
            "taxable",
            "taxable",
            "taxable",
            "futures",
        ]


class TestCashFlows:
    def test_deposits_are_made_in_the_account_currency_only(self, ledger: DemoLedger) -> None:
        currency = {a.id: a.currency for a in ledger.accounts}
        for entry in ledger.entries:
            if isinstance(entry, Deposit):
                assert entry.amount.currency == currency[entry.account_id]

    def test_ike_contributions_stay_within_the_yearly_limits(self, ledger: DemoLedger) -> None:
        per_year: dict[int, Decimal] = defaultdict(Decimal)
        for entry in ledger.entries:
            if isinstance(entry, Deposit) and entry.account_id == "ike":
                per_year[entry.on.year] += entry.amount.amount
        assert set(per_year) <= set(IKE_YEARLY_LIMIT_PLN)
        for year, total in per_year.items():
            assert 0 < total <= IKE_YEARLY_LIMIT_PLN[year]

    def test_fx_conversions_happen_only_in_pln_accounts_with_a_half_percent_fee(
        self, ledger: DemoLedger
    ) -> None:
        conversions = [e for e in ledger.entries if isinstance(e, FxConversion)]
        assert len(conversions) >= 5
        for conversion in conversions:
            assert conversion.account_id in {"ike", "pln"}
            assert conversion.sold.currency is Currency.PLN
            ratio = conversion.fee.amount / conversion.sold.amount
            assert D("0.0049") <= ratio <= D("0.0051")

    def test_commissions_respect_the_minimum_per_currency(self, ledger: DemoLedger) -> None:
        for entry in ledger.entries:
            if isinstance(entry, Buy | Sell):
                assert entry.commission.amount >= MIN_COMMISSION[entry.currency]


class TestTrades:
    def test_london_stocks_are_traded_in_pounds_not_pence(self, ledger: DemoLedger) -> None:
        london = [e for e in ledger.entries if isinstance(e, Buy) and e.symbol in {"SHEL", "AZN"}]
        assert london
        for buy in london:
            assert buy.currency is Currency.GBP
            pounds = ledger.snapshot.instrument(buy.symbol).close_on(ledger.snapshot.as_of) / 100
            assert D("0.5") < buy.price / pounds < D("1.3")  # a pence price would be 100x larger

    def test_quantities_are_whole_numbers(self, ledger: DemoLedger) -> None:
        for entry in ledger.entries:
            if isinstance(entry, Buy | Sell):
                assert entry.quantity == entry.quantity.to_integral_value()

    def test_one_position_is_sold_at_a_profit_and_one_at_a_loss(self, ledger: DemoLedger) -> None:
        def average_buy(symbol: str) -> Decimal:
            buys = [e for e in ledger.entries if isinstance(e, Buy) and e.symbol == symbol]
            return sum((b.price * b.quantity for b in buys), D(0)) / sum(
                (b.quantity for b in buys), D(0)
            )

        sells = {e.symbol: e for e in ledger.entries if isinstance(e, Sell)}
        assert set(sells) == {"AAPL", "XOM", "MARA"}
        assert sells["AAPL"].price > average_buy("AAPL")
        assert sells["XOM"].price < average_buy("XOM")
        assert sells["MARA"].price < average_buy("MARA")

    def test_futures_are_opened_in_the_futures_account_with_the_contract_specs(
        self, ledger: DemoLedger
    ) -> None:
        trades = [e for e in ledger.entries if isinstance(e, FutureTrade)]
        assert len(trades) == 8
        for trade in trades:
            assert trade.account_id == "futures"
            assert trade.side == "open"
            assert trade.multiplier == D(10)
            assert trade.commission.amount == 4 * trade.contracts
            assert (
                D("0.9") * D(1)
                < trade.price
                / ledger.snapshot.instrument(trade.symbol).close_on(ledger.snapshot.as_of)
                < D("1.1")
            )


class TestDividends:
    def dividends(self, ledger: DemoLedger, symbol: str) -> list[Dividend]:
        return [e for e in ledger.entries if isinstance(e, Dividend) and e.symbol == symbol]

    def test_withholding_tax_follows_the_issuer_country(self, ledger: DemoLedger) -> None:
        expected = {"KO": D("0.15"), "ASML": D("0.15"), "SAP": D("0.26375"), "SHEL": D(0)}
        for symbol, rate in expected.items():
            payments = self.dividends(ledger, symbol)
            assert payments, symbol
            for payment in payments:
                assert payment.withholding_tax.amount == pytest.approx(
                    payment.gross.amount * rate, abs=D("0.01")
                )

    def test_polish_dividends_inside_the_ike_carry_no_withholding_tax(
        self, ledger: DemoLedger
    ) -> None:
        for symbol in ("PKO", "PZU", "PEO"):
            for payment in self.dividends(ledger, symbol):
                assert payment.account_id == "ike"
                assert payment.withholding_tax.amount == 0

    def test_dividends_are_paid_only_after_the_shares_were_bought(self, ledger: DemoLedger) -> None:
        first_buy: dict[tuple[str, str], date] = {}
        for entry in ledger.entries:
            if isinstance(entry, Buy):
                first_buy.setdefault((entry.account_id, entry.symbol), entry.on)
        for entry in ledger.entries:
            if isinstance(entry, Dividend):
                assert entry.on > first_buy[(entry.account_id, entry.symbol)]


class TestPortfolioShape:
    def market_value_pln(self, ledger: DemoLedger) -> dict[str, Decimal]:
        snap = ledger.snapshot
        by_kind: dict[str, Decimal] = defaultdict(Decimal)
        for (_, symbol), quantity in positions(ledger.entries).items():
            instrument = snap.instrument(symbol)
            if instrument.kind == "future":
                continue
            price = instrument.close_on(snap.as_of)
            if instrument.price_unit == "minor":
                price /= 100
            by_kind[instrument.kind] += (
                quantity * price * snap.fx_rate(instrument.currency, snap.as_of)
            )
        return by_kind

    def test_total_value_and_sleeve_split_are_realistic(self, ledger: DemoLedger) -> None:
        values = self.market_value_pln(ledger)
        total = sum(values.values(), D(0))
        assert D(150_000) < total < D(300_000)
        assert D("0.35") < values["etf"] / total < D("0.7")  # Core is the largest sleeve


class TestFxHistory:
    def test_pln_is_one_and_the_window_uses_real_rates(self, snapshot: Snapshot) -> None:
        assert demo_fx_rate(snapshot, "PLN", date(2025, 1, 1)) == 1
        assert demo_fx_rate(snapshot, "USD", snapshot.as_of) == snapshot.fx_rate(
            "USD", snapshot.as_of
        )

    def test_before_the_window_it_is_a_stable_wave_around_the_as_of_rate(
        self, snapshot: Snapshot
    ) -> None:
        base = snapshot.fx_rate("EUR", snapshot.as_of)
        for day in (date(2025, 2, 1), date(2025, 9, 15), date(2026, 5, 1)):
            rate = demo_fx_rate(snapshot, "EUR", day)
            assert rate == demo_fx_rate(snapshot, "EUR", day)
            assert abs(rate / base - 1) < D("0.036")
        assert len({demo_fx_rate(snapshot, "EUR", date(2025, m, 1)) for m in range(1, 13)}) > 6
