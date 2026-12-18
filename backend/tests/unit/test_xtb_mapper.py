from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from myportfolio.domain.ledger import (
    Account,
    AccountKind,
    Buy,
    Deposit,
    Dividend,
    Fee,
    FxConversion,
    Interest,
    Sell,
    StockSplit,
    Withdrawal,
    cash_balances,
    positions,
)
from myportfolio.domain.money import Currency
from myportfolio.importers.xtb.mapper import (
    MappedStatement,
    account_for_file,
    instrument_currency,
    map_statement,
)
from myportfolio.importers.xtb.parser import parse_sheets
from tests.xtb_support import sheets

D = Decimal
USD_ACCOUNT = Account("usd", "Konto USD", "xtb", AccountKind.TAXABLE, Currency.USD)
PLN_ACCOUNT = Account("ike", "IKE", "xtb", AccountKind.IKE, Currency.PLN)


def serial(day: date, hour: int = 10) -> str:
    return str((day - date(1899, 12, 30)).days + hour / 24)


def cash_row(
    kind: str, ticker: str, when: str, amount: str, ident: int, comment: str, pos: str = ""
) -> list[str | None]:
    category = "STOCK" if ticker else ""
    return [kind, ticker, ticker, category, when, amount, str(ident), comment, "My Trades", pos]


def mapped(
    data: dict[str, list[list[str | None]]] | None = None, account: Account = USD_ACCOUNT
) -> MappedStatement:
    return map_statement(parse_sheets(data or sheets()), account)


def row_id(row: list[str | None]) -> str | None:
    return row[6] if len(row) > 6 else None


def of_type[T](result: MappedStatement, kind: type[T]) -> list[T]:
    return [e for e in result.entries if isinstance(e, kind)]


class TestAccounts:
    @pytest.mark.parametrize(
        ("name", "account_id", "kind", "currency"),
        [
            ("PLN_1_2006.xlsx", "pln", AccountKind.TAXABLE, Currency.PLN),
            ("EUR_1_2006.xlsx", "eur", AccountKind.TAXABLE, Currency.EUR),
            ("USD_1_2006.xlsx", "usd", AccountKind.TAXABLE, Currency.USD),
            ("IKE_1_2006.xlsx", "ike", AccountKind.IKE, Currency.PLN),
            ("IKZE_1_2006.xlsx", "ikze", AccountKind.IKZE, Currency.PLN),
        ],
    )
    def test_the_file_name_prefix_names_the_account(
        self, name: str, account_id: str, kind: AccountKind, currency: Currency
    ) -> None:
        account = account_for_file(Path(name))
        assert (account.id, account.kind, account.currency, account.broker) == (
            account_id,
            kind,
            currency,
            "xtb",
        )

    def test_an_unknown_prefix_is_refused(self) -> None:
        with pytest.raises(ValueError, match="file name"):
            account_for_file(Path("statement.xlsx"))

    def test_quotation_currency_follows_the_suffix(self) -> None:
        assert instrument_currency("AAA.US") is Currency.USD
        assert instrument_currency("X.PL") is Currency.PLN
        assert instrument_currency("X.DE") is Currency.EUR
        assert instrument_currency("X.XX") is None


class TestEntries:
    def test_cash_flows_trades_and_income_become_entries(self) -> None:
        result = mapped()
        assert [e.amount.amount for e in of_type(result, Deposit)] == [D(1000)]
        assert [e.amount.amount for e in of_type(result, Withdrawal)] == [D(50)]
        buys = [(b.symbol, b.quantity, b.price) for b in of_type(result, Buy)]
        assert ("AAA.US", D(3), D("100.00")) in buys
        assert ("AAA.US", D(2), D("100.00")) in buys
        assert ("BBB.US", D(4), D("102.50")) in buys
        assert [(s.symbol, s.quantity) for s in of_type(result, Sell)] == [
            ("AAA.US", D(1)),
            ("AAA.US", D(2)),
            ("DDD.US", D(1)),
        ]

    def test_a_dividend_takes_its_withholding_tax_row(self) -> None:
        (dividend,) = of_type(mapped(), Dividend)
        assert (dividend.symbol, dividend.gross.amount, dividend.withholding_tax.amount) == (
            "BBB.US",
            D("2.0"),
            D("0.3"),
        )
        assert dividend.net.amount == D("1.7")

    def test_fees_interest_and_its_tax(self) -> None:
        result = mapped()
        assert sorted((f.description, f.amount.amount) for f in of_type(result, Fee)) == [
            ("Interest tax", D("0.01")),
            ("SEC fee AAA.US", D("0.01")),
        ]
        assert [i.amount.amount for i in of_type(result, Interest)] == [D("0.05")]

    def test_every_entry_has_a_unique_key_prefixed_by_the_account(self) -> None:
        keys = [e.key for e in mapped().entries]
        assert len(keys) == len(set(keys))
        assert all(k.startswith("usd:") for k in keys)

    def test_entries_are_in_date_order(self) -> None:
        days = [e.on for e in mapped().entries]
        assert days == sorted(days)

    def test_the_ledger_is_sound_and_matches_the_statement_cash(self) -> None:
        result = mapped()
        total = sum(
            (op.amount for op in parse_sheets(sheets()).cash if op.type != "Margin call"), D(0)
        )
        (balance,) = cash_balances(result.entries).values()
        # the rebuilt lot of the free-standing sale is a receipt: it moves no cash
        assert balance == total
        assert positions(result.entries)[("usd", "BBB.US")] == D(4)

    def test_unknown_operation_types_stay_issues_only(self) -> None:
        result = mapped()
        assert any("Margin call" in i.message for i in result.issues)

    def test_zero_amounts_are_ignored(self) -> None:
        data = sheets()
        data["Cash Operations"].insert(
            5, cash_row("Free funds interest", "", serial(date(2026, 1, 1)), "0.0", 1, "x")
        )
        assert len(of_type(mapped(data), Interest)) == 1

    def test_a_positive_withdrawal_row_is_a_deposit_and_a_negative_deposit_a_withdrawal(
        self,
    ) -> None:
        data = sheets()
        day = serial(date(2026, 1, 2))
        data["Cash Operations"].insert(5, cash_row("Withdrawal", "", day, "5", 1, "refund"))
        data["Cash Operations"].insert(5, cash_row("Deposit", "", day, "-7", 2, "reversal"))
        result = mapped(data)
        assert D(5) in [d.amount.amount for d in of_type(result, Deposit)]
        assert D(7) in [w.amount.amount for w in of_type(result, Withdrawal)]


class TestTrades:
    def test_a_commission_appears_when_the_cash_exceeds_the_gross(self) -> None:
        data = sheets()
        for row in data["Cash Operations"]:
            if row_id(row) == "9004":
                row[5] = "-411.5"  # gross is 410.00
        (buy,) = [b for b in of_type(mapped(data), Buy) if b.symbol == "BBB.US"]
        assert buy.commission.amount == D("1.50")

    def test_cent_rounding_is_not_a_commission(self) -> None:
        data = sheets()
        for row in data["Cash Operations"]:
            if row_id(row) == "9004":
                row[5] = "-410.01"
        (buy,) = [b for b in of_type(mapped(data), Buy) if b.symbol == "BBB.US"]
        assert buy.commission.amount == 0

    def test_the_newer_sale_type_name_is_a_sale(self) -> None:
        data = sheets()
        for row in data["Cash Operations"]:
            if row and row[0] == "Stock sell":
                row[0] = "Stocks/ETF sale"
        result = mapped(data)
        assert of_type(result, Sell) == of_type(mapped(), Sell)
        assert of_type(result, Sell)
        assert not any("Stocks/ETF" in i.message for i in result.issues)

    def test_a_foreign_purchase_is_converted_first_and_a_sale_converted_after(self) -> None:
        result = mapped(account=PLN_ACCOUNT)
        entries = result.entries
        conversions = of_type(result, FxConversion)
        buy_index = next(i for i, e in enumerate(entries) if isinstance(e, Buy) and e.quantity == 3)
        conversion = entries[buy_index - 1]
        assert isinstance(conversion, FxConversion)
        assert (conversion.sold.currency, conversion.bought.currency) == (
            Currency.PLN,
            Currency.USD,
        )
        assert conversion.fee.amount == 0
        sell_index = next(
            i for i, e in enumerate(entries) if isinstance(e, Sell) and e.symbol == "AAA.US"
        )
        after = entries[sell_index + 1]
        assert isinstance(after, FxConversion)
        assert after.sold.currency is Currency.USD
        assert len(conversions) == len(of_type(result, Buy)) + len(of_type(result, Sell))
        # foreign cash is always left at zero: each trade is fully converted
        usd = [v for (acc, cur), v in cash_balances(entries).items() if cur is Currency.USD]
        assert usd == [D(0)] or usd == []

    def test_an_unknown_suffix_is_reported_and_the_trade_skipped(self) -> None:
        data = sheets()
        data["Cash Operations"].insert(
            5,
            cash_row(
                "Stock purchase", "ZZZ.XX", serial(date(2026, 1, 3)), "-9", 1, "OPEN BUY 1 @ 9", "9"
            ),
        )
        result = mapped(data)
        assert any("ZZZ.XX: unknown quotation currency" in i.message for i in result.issues)
        assert all(getattr(e, "symbol", "") != "ZZZ.XX" for e in result.entries)

    def test_instruments_are_collected_with_kind_and_currency(self) -> None:
        result = mapped()
        assert result.instruments["AAA.US"].currency is Currency.USD
        assert result.instruments["AAA.US"].kind == "stock"
        assert "DDD.US" in result.instruments  # seen through the rebuilt purchase

    @pytest.mark.parametrize(
        ("category", "kind"), [("ETF", "etf"), ("ETC", "etf"), ("ETN", "etf"), ("STOCK", "stock")]
    )
    def test_categories_map_to_kinds(self, category: str, kind: str) -> None:
        data = sheets()
        for row in data["Cash Operations"]:
            if row_id(row) == "9002":
                row[3] = category
        assert mapped(data).instruments["AAA.US"].kind == kind

    def test_an_unknown_category_is_reported_and_treated_as_a_stock(self) -> None:
        data = sheets()
        for row in data["Cash Operations"]:
            if row_id(row) == "9002":
                row[3] = "WARRANT"
        result = mapped(data)
        assert any("unknown category" in i.message for i in result.issues)
        assert result.instruments["AAA.US"].kind == "stock"


class TestRebuiltPurchases:
    def test_a_sale_without_its_purchase_gets_a_rebuilt_buy_at_the_open_price(self) -> None:
        result = mapped()
        (rebuilt,) = [b for b in of_type(result, Buy) if b.symbol == "DDD.US"]
        assert (rebuilt.quantity, rebuilt.price, rebuilt.on) == (D(1), D(40), date(2026, 4, 2))
        assert rebuilt.key == "usd:pos:504:open"

    def test_it_is_not_rebuilt_when_it_needs_a_currency_conversion(self) -> None:
        result = mapped(account=PLN_ACCOUNT)
        assert not [b for b in of_type(result, Buy) if b.symbol == "DDD.US" and "pos:" in b.key]
        assert any("cannot be rebuilt" in i.message for i in result.issues)


class TestCorrections:
    def corrected(self) -> dict[str, list[list[str | None]]]:
        data = sheets()
        day = date(2026, 3, 1)
        data["Cash Operations"].insert(
            5,
            cash_row(
                "Dividend",
                "BBB.US",
                serial(day, 12),
                "-2.0",
                1,
                "corr BBB.US USD 0.5/ SHR from 2026-03-01",
                "502",
            ),
        )
        data["Cash Operations"].insert(
            5,
            cash_row(
                "Withholding tax",
                "BBB.US",
                serial(day, 12),
                "0.3",
                2,
                "corr BBB.US USD WHT 15% from 2026-03-01",
                "502",
            ),
        )
        return data

    def test_a_correction_cancels_the_original_dividend_and_tax(self) -> None:
        result = mapped(self.corrected())
        assert of_type(result, Dividend) == []
        assert not [f for f in of_type(result, Fee) if "Withholding" in f.description]

    def test_a_correction_without_an_original_is_reported(self) -> None:
        data = self.corrected()
        data["Cash Operations"] = [
            r for r in data["Cash Operations"] if row_id(r) not in ("9007", "9008")
        ]
        result = mapped(data)
        assert any("correction has no original" in i.message for i in result.issues)

    def test_withholding_tax_without_a_dividend_is_booked_as_a_fee_and_reported(self) -> None:
        data = sheets()
        data["Cash Operations"] = [r for r in data["Cash Operations"] if row_id(r) != "9007"]
        result = mapped(data)
        assert any("withholding tax without a dividend" in i.message for i in result.issues)
        assert [
            f.amount.amount for f in of_type(result, Fee) if f.description == "Withholding tax"
        ] == [D("0.3")]


class TestSplits:
    def split_data(self, later_price: str = "51.00") -> dict[str, list[list[str | None]]]:
        data = sheets()
        data["Cash Operations"].insert(
            5,
            cash_row(
                "Stock purchase",
                "BBB.US",
                serial(date(2026, 6, 1)),
                "-51.0",
                1,
                f"OPEN BUY 1 @ {later_price}",
                "505",
            ),
        )
        data["Cash Operations"].insert(
            5, cash_row("Deposit", "", serial(date(2026, 5, 30)), "100", 2, "top up")
        )
        data["Open Positions"][10][5] = "9.0"  # 4 held, split 2:1 -> 8, plus the 1 bought after
        return data

    def test_a_split_is_inferred_from_the_open_quantity_and_the_price_jump(self) -> None:
        result = mapped(self.split_data())
        (split,) = of_type(result, StockSplit)
        assert (split.symbol, split.factor, split.on) == ("BBB.US", D(2), date(2026, 6, 1))
        index = result.entries.index(split)
        after = result.entries[index + 1]
        assert isinstance(after, Buy)
        assert after.key == "usd:1"
        assert positions(result.entries)[("usd", "BBB.US")] == D(9)
        assert any("2:1 split was inferred" in i.message for i in result.issues)

    def test_no_split_is_inferred_when_the_price_did_not_fall(self) -> None:
        result = mapped(self.split_data(later_price="102.00"))
        assert of_type(result, StockSplit) == []

    def test_no_split_is_inferred_for_a_missing_quantity_that_fits_no_factor(self) -> None:
        data = self.split_data()
        data["Open Positions"][10][5] = "12.0"
        assert of_type(mapped(data), StockSplit) == []


class TestSoundness:
    def test_clearly_negative_cash_is_reported(self) -> None:
        data = sheets()
        data["Cash Operations"][5][5] = "10"  # the deposit shrinks from 1000 to 10
        assert any("cash is negative" in i.message for i in mapped(data).issues)

    def test_a_short_position_is_reported(self) -> None:
        data = sheets()
        data["Cash Operations"] = [
            r for r in data["Cash Operations"] if row_id(r) not in ("9002", "9003")
        ]
        data["Closed Positions"] = [r for r in data["Closed Positions"] if r[-2:-1] != ["501.0"]]
        assert any("negative position" in i.message for i in mapped(data).issues)
