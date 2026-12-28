"""A London ticker does not say its currency: the quote provider does, and the ledger follows."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine, select

from myportfolio.db.market import load_listings, store_close
from myportfolio.db.models import InstrumentRow, MetaRow
from myportfolio.db.repository import load_entries
from myportfolio.db.session import make_engine, migrate, session_scope, sqlite_url
from myportfolio.domain.ledger import AnyEntry, Buy, FxConversion, Sell, cash_balances
from myportfolio.domain.money import Currency
from myportfolio.providers.base import PriceSeries, ProviderError, QuotaExceededError
from myportfolio.services.importing import import_directory
from myportfolio.services.listing_currency import confirm_listings
from myportfolio.services.real_context import RealPrices
from tests.market_support import instrument, snapshot
from tests.xtb_support import sheets, write_xlsx

D = Decimal
TODAY = date(2026, 12, 7)


class Quotes:
    def __init__(self, currency: str | None = "GBp", error: Exception | None = None) -> None:
        self.currency, self.error = currency, error
        self.asked: list[str] = []

    def daily_closes(self, symbol: str, start: date, end: date) -> PriceSeries:
        self.asked.append(symbol)
        if self.error:
            raise self.error
        return PriceSeries(symbol, (), currency=self.currency)


class Fx:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def rates(self, currency: str, start: date, end: date) -> dict[date, Decimal]:
        if self.fail:
            raise ProviderError("down")
        return {start: D(5)}


def cash(kind: str, when: str, amount: str, ident: str, comment: str) -> list[str | None]:
    named = ["Alpha Plc", "PPP.UK", "STOCK"] if ident != "1" else ["", "", ""]
    position = "7" if ident != "1" else ""
    return [kind, *named, when, amount, ident, comment, "My Trades", position]


def statement(
    directory: Path, account: str = "PLN", cost: str = "500", proceeds: str = "275"
) -> Path:
    """Invented: 100 shares bought at 1.00 pound, 50 of them sold at 1.10."""
    data = sheets()
    data["Cash Operations"] = [
        *data["Cash Operations"][:5],
        cash("Deposit", "46027.4", "1000", "1", "Bank deposit"),
        cash("Stock purchase", "46028.4", f"-{cost}", "2", "OPEN BUY 100 @ 1.00"),
        cash("Stock sell", "46054.4", proceeds, "3", "CLOSE BUY 50/100 @ 1.10"),
    ]
    data["Closed Positions"] = data["Closed Positions"][:5]
    data["Open Positions"] = data["Open Positions"][:8]
    directory.mkdir(exist_ok=True)
    write_xlsx(directory / f"{account}_1_2006.xlsx", data)
    return directory


def imported(tmp_path: Path, **kwargs: str) -> tuple[Engine, Path]:
    engine = make_engine(sqlite_url(tmp_path / "real.db"))
    migrate(engine)
    directory = statement(tmp_path / "imports", **kwargs)
    import_directory(engine, directory)
    return engine, directory


def entries(engine: Engine) -> list[AnyEntry]:
    with session_scope(engine) as session:
        return load_entries(session)


def quotation(engine: Engine) -> tuple[str, str]:
    with session_scope(engine) as session:
        row = session.scalars(select(InstrumentRow)).one()
        return row.currency, row.price_unit


def test_a_share_quoted_in_pence_is_corrected_from_the_statements(tmp_path: Path) -> None:
    engine, directory = imported(tmp_path)
    assert quotation(engine) == ("USD", "major")
    order = [e.key for e in entries(engine)]
    quotes = Quotes("GBp")

    assert confirm_listings(engine, quotes, Fx(), directory, TODAY) == ("PPP.UK",)

    assert quotes.asked == ["PPP.L"]
    assert quotation(engine) == ("GBP", "minor")
    ledger = entries(engine)
    assert [e.key for e in ledger] == order  # corrected in place
    assert {e.currency for e in ledger if isinstance(e, Buy | Sell)} == {Currency.GBP}
    exchanges = [e for e in ledger if isinstance(e, FxConversion)]
    assert [e.bought.currency for e in exchanges] == [Currency.GBP, Currency.PLN]
    assert cash_balances(ledger)[("pln", Currency.PLN)] == D(775)
    assert cash_balances(ledger).get(("pln", Currency.GBP), D(0)) == 0

    # importing again keeps the confirmed currency and adds nothing
    report = import_directory(engine, directory)
    assert report.added == 0
    assert quotation(engine) == ("GBP", "minor")
    assert entries(engine) == ledger


def test_an_account_in_dollars_gets_the_exchange_it_was_missing(tmp_path: Path) -> None:
    engine, directory = imported(tmp_path, account="USD", cost="130", proceeds="70")
    assert not any(isinstance(e, FxConversion) for e in entries(engine))

    confirm_listings(engine, Quotes("GBp"), Fx(), directory, TODAY)

    ledger = entries(engine)
    assert len([e for e in ledger if isinstance(e, FxConversion)]) == 2
    assert all(e.commission.amount == 0 for e in ledger if isinstance(e, Buy | Sell))
    assert cash_balances(ledger)[("usd", Currency.USD)] == D(940)


def test_a_listing_in_dollars_stays_as_it_was_and_is_asked_once(tmp_path: Path) -> None:
    engine, directory = imported(tmp_path)
    before = entries(engine)
    quotes = Quotes("USD")

    assert confirm_listings(engine, quotes, Fx(fail=True), directory, TODAY) == ()
    assert confirm_listings(engine, quotes, Fx(), directory, TODAY) == ()

    assert quotes.asked == ["PPP.L"]
    assert entries(engine) == before


@pytest.mark.parametrize(
    ("quotes", "fx"),
    [
        (Quotes("CHF"), Fx()),
        (Quotes(error=ProviderError("x")), Fx()),
        (Quotes(error=QuotaExceededError("x")), Fx()),
        (Quotes("GBp"), Fx(fail=True)),  # no rates: a pound position could not be valued
    ],
)
def test_without_an_answer_and_rates_nothing_changes(
    tmp_path: Path, quotes: Quotes, fx: Fx
) -> None:
    engine, directory = imported(tmp_path)

    assert confirm_listings(engine, quotes, fx, directory, TODAY) == ()

    assert quotation(engine) == ("USD", "major")
    with session_scope(engine) as session:
        assert load_listings(session) == {}


def test_history_rejected_for_the_wrong_unit_is_asked_for_again(tmp_path: Path) -> None:
    engine, directory = imported(tmp_path)
    with session_scope(engine) as session:
        session.add(MetaRow(key="yahoo:PPP.UK", value="done"))
        store_close(session, "PPP.UK", "eodhd", TODAY, D(110))

    confirm_listings(engine, Quotes("GBp"), Fx(), directory, TODAY)

    with session_scope(engine) as session:
        assert session.get(MetaRow, "yahoo:PPP.UK") is None


def test_pence_closes_are_valued_in_pounds() -> None:
    listed = instrument("PPP.UK", "GBP", "eodhd", closes={TODAY: D(110)}).model_copy(
        update={"price_unit": "minor"}
    )
    prices = RealPrices(snapshot(instruments=[listed]), [])
    assert prices.price("PPP.UK", TODAY) == D("1.10")
