from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from myportfolio.domain.ledger import (
    Account,
    AccountKind,
    Buy,
    Deposit,
    Dividend,
    Fee,
    FutureTrade,
    FxConversion,
    Sell,
    Withdrawal,
    cash_balances,
    cash_effects,
    first_negative_balance,
    positions,
)
from myportfolio.domain.money import Currency, Money

D = Decimal
PLN, USD, EUR = Currency.PLN, Currency.USD, Currency.EUR
DAY = date(2026, 1, 5)


def m(amount: str, currency: Currency = PLN) -> Money:
    return Money.of(amount, currency)


def deposit(amount: str = "1000", currency: Currency = PLN, account: str = "a") -> Deposit:
    return Deposit(account, DAY, "k", m(amount, currency))


def buy(
    qty: str = "10",
    price: str = "5",
    currency: Currency = PLN,
    account: str = "a",
    symbol: str = "AAA",
    commission: str = "1",
) -> Buy:
    return Buy(account, DAY, "k", symbol, D(qty), D(price), currency, m(commission, currency))


class TestInvariants:
    def test_account_is_a_plain_value(self) -> None:
        account = Account("ike", "IKE", "xtb", AccountKind.IKE, PLN)
        assert account.kind == "ike"

    @pytest.mark.parametrize("factory", [Deposit, Withdrawal])
    def test_deposits_and_withdrawals_must_be_positive(self, factory: type) -> None:
        with pytest.raises(ValueError, match="positive"):
            factory("a", DAY, "k", m("0"))

    def test_conversion_rules(self) -> None:
        ok = FxConversion("a", DAY, "k", m("100"), m("24", USD), m("0.5"))
        assert ok.bought.currency == USD
        with pytest.raises(ValueError, match="two currencies"):
            FxConversion("a", DAY, "k", m("100"), m("24"), m("0.5"))
        with pytest.raises(ValueError, match="sold currency"):
            FxConversion("a", DAY, "k", m("100"), m("24", USD), m("0.5", USD))
        with pytest.raises(ValueError, match="negative"):
            FxConversion("a", DAY, "k", m("100"), m("24", USD), m("-1"))
        with pytest.raises(ValueError, match="exceed the fee"):
            FxConversion("a", DAY, "k", m("1"), m("24", USD), m("1"))
        with pytest.raises(ValueError, match="bought amount"):
            FxConversion("a", DAY, "k", m("100"), m("0", USD), m("0.5"))

    def test_trade_rules(self) -> None:
        assert buy().gross == m("50")
        with pytest.raises(ValueError, match="quantity"):
            buy(qty="0")
        with pytest.raises(ValueError, match="price"):
            buy(price="0")
        with pytest.raises(ValueError, match="trade currency"):
            Buy("a", DAY, "k", "X", D(1), D(1), PLN, m("1", USD))
        with pytest.raises(ValueError, match="negative"):
            buy(commission="-1")

    def test_dividend_rules(self) -> None:
        dividend = Dividend("a", DAY, "k", "AAA", m("10"), m("1.5"))
        assert dividend.net == m("8.5")
        with pytest.raises(ValueError, match="positive"):
            Dividend("a", DAY, "k", "AAA", m("0"), m("0"))
        with pytest.raises(ValueError, match="dividend currency"):
            Dividend("a", DAY, "k", "AAA", m("10"), m("1", USD))
        with pytest.raises(ValueError, match="between zero"):
            Dividend("a", DAY, "k", "AAA", m("10"), m("11"))

    def test_fee_must_be_positive(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            Fee("a", DAY, "k", m("0"), "x")

    def test_future_rules(self) -> None:
        def future(**kw: object) -> FutureTrade:
            base: dict[str, object] = {
                "symbol": "F",
                "side": "open",
                "contracts": 2,
                "price": D("100"),
                "multiplier": D(10),
                "currency": PLN,
                "commission": m("4"),
            }
            base.update(kw)
            return FutureTrade("a", DAY, "k", **base)  # type: ignore[arg-type]

        assert future().notional == m("2000")
        with pytest.raises(ValueError, match="side"):
            future(side="long")
        with pytest.raises(ValueError, match="contracts"):
            future(contracts=0)
        with pytest.raises(ValueError, match="multiplier"):
            future(multiplier=D(0))
        with pytest.raises(ValueError, match="contract currency"):
            future(commission=m("1", USD))
        with pytest.raises(ValueError, match="negative"):
            future(commission=m("-1"))


class TestCash:
    def test_effects_of_each_entry_type(self) -> None:
        assert cash_effects(deposit("5")) == (m("5"),)
        assert cash_effects(Withdrawal("a", DAY, "k", m("5"))) == (m("-5"),)
        conversion = FxConversion("a", DAY, "k", m("100"), m("24", USD), m("0.5"))
        assert cash_effects(conversion) == (m("-100"), m("24", USD))
        assert cash_effects(buy()) == (m("-51"),)
        sell = Sell("a", DAY, "k", "AAA", D(10), D(6), PLN, m("1"))
        assert cash_effects(sell) == (m("59"),)
        assert cash_effects(Dividend("a", DAY, "k", "A", m("10"), m("1"))) == (m("9"),)
        assert cash_effects(Fee("a", DAY, "k", m("2"), "custody")) == (m("-2"),)
        future = FutureTrade("a", DAY, "k", "F", "open", 1, D(1), D(10), PLN, m("4"))
        assert cash_effects(future) == (m("-4"),)

    def test_balances_are_kept_per_account_and_currency(self) -> None:
        entries = [deposit("100", PLN, "a"), deposit("50", USD, "a"), deposit("7", PLN, "b")]
        assert cash_balances(entries) == {("a", PLN): D(100), ("a", USD): D(50), ("b", PLN): D(7)}

    def test_first_negative_balance_is_found_and_sound_ledgers_pass(self) -> None:
        sound = [deposit("100"), buy("10", "5")]
        assert first_negative_balance(sound) is None
        broke = [deposit("10"), buy("10", "5")]
        found = first_negative_balance(broke)
        assert found is not None
        assert found[1] == PLN
        assert found[2] == D("-41")

    @given(st.decimals(min_value=D("0.01"), max_value=D("100000"), places=2))
    def test_deposit_then_withdrawal_nets_to_zero(self, amount: Decimal) -> None:
        entries = [deposit(str(amount)), Withdrawal("a", DAY, "k", m(str(amount)))]
        assert cash_balances(entries)[("a", PLN)] == 0

    @given(
        st.integers(min_value=1, max_value=1000),
        st.decimals(min_value=D("0.01"), max_value=D("1000"), places=2),
    )
    def test_buy_then_sell_at_the_same_price_loses_only_commissions(
        self, quantity: int, price: Decimal
    ) -> None:
        bought = buy(str(quantity), str(price), commission="1")
        sold = Sell("a", DAY, "k", "AAA", D(quantity), price, PLN, m("1"))
        assert cash_balances([bought, sold])[("a", PLN)] == D(-2)


class TestPositions:
    def test_buys_and_sells_net_out_and_closed_positions_disappear(self) -> None:
        entries = [
            buy("10", account="a"),
            buy("5", account="a"),
            Sell("a", DAY, "k", "AAA", D(15), D(6), PLN, m("1")),
            buy("3", symbol="BBB", account="b"),
        ]
        assert positions(entries) == {("b", "BBB"): D(3)}

    def test_futures_contracts_open_and_close(self) -> None:
        def trade(side: str, contracts: int) -> FutureTrade:
            return FutureTrade("f", DAY, "k", "FX", side, contracts, D(1), D(10), PLN, m("1"))

        assert positions([trade("open", 3), trade("close", 1)]) == {("f", "FX"): D(2)}

    def test_non_trade_entries_are_ignored_and_negative_positions_rejected(self) -> None:
        assert positions([deposit()]) == {}
        oversold = [Sell("a", DAY, "k", "AAA", D(1), D(1), PLN, m("0"))]
        with pytest.raises(ValueError, match="negative position"):
            positions(oversold)


def test_a_receipt_forms_a_lot_but_moves_no_cash() -> None:
    from myportfolio.db.codec import KIND_OF, KINDS
    from myportfolio.domain.ledger import Buy, Receipt, cash_effects, positions

    receipt = Receipt(
        "a",
        date(2026, 1, 5),
        "a:r",
        "XYZ",
        Decimal(3),
        Decimal(10),
        Currency.USD,
        Money(Decimal(0), Currency.USD),
    )
    assert cash_effects(receipt) == ()
    assert positions([receipt]) == {("a", "XYZ"): Decimal(3)}
    assert isinstance(receipt, Buy)
    assert KINDS[KIND_OF[Receipt]] is Receipt
