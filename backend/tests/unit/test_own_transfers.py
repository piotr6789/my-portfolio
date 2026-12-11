"""Money moved between the owner's own accounts is not money paid in or taken out, and the whole
period's return is the result over what was actually paid in."""

from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import Engine

from myportfolio.db.codec import from_row, to_row
from myportfolio.db.repository import load_entries
from myportfolio.db.session import session_scope
from myportfolio.domain.fx import StaticFx
from myportfolio.domain.ledger import (
    Account,
    AccountKind,
    AnyEntry,
    Buy,
    Deposit,
    Withdrawal,
)
from myportfolio.domain.money import Currency, Money
from myportfolio.domain.portfolio import InstrumentInfo, Sleeve
from myportfolio.domain.returns import compute_returns
from myportfolio.importers.xtb.mapper import map_statement
from myportfolio.importers.xtb.parser import parse_sheets
from myportfolio.services.dashboard import PortfolioContext, build_dashboard_data
from myportfolio.services.importing import _store
from tests.market_support import new_database
from tests.unit.test_xtb_mapper import PLN_ACCOUNT, cash_row, serial
from tests.xtb_support import sheets

D = Decimal
PLN = Currency.PLN
A = Account("a", "A", "xtb", AccountKind.TAXABLE, PLN)
B = Account("b", "B", "xtb", AccountKind.IKE, PLN)


def zl(amount: int) -> Money:
    return Money(D(amount), PLN)


ENTRIES: list[AnyEntry] = [
    Deposit("a", date(2026, 1, 2), "1", zl(1000)),
    Withdrawal("a", date(2026, 3, 2), "2", zl(600), internal=True),
    Deposit("b", date(2026, 3, 2), "3", zl(600), internal=True),
    Withdrawal("a", date(2026, 3, 9), "4", zl(100)),
]


def test_the_whole_portfolio_counts_only_money_from_outside() -> None:
    result = compute_returns(ENTRIES, StaticFx({}), date(2026, 6, 1), D(800))
    assert (result.deposits_pln, result.withdrawals_pln) == (D(1000), D(100))
    assert result.gain_pln == D(-100)


def test_one_account_counts_what_moved_in_or_out_of_it() -> None:
    result = compute_returns(ENTRIES, StaticFx({}), date(2026, 6, 1), D(600), account_id="b")
    assert result.deposits_pln == D(600)


class Prices:
    def price(self, symbol: str, day: date) -> Decimal:
        return D(50) if day >= date(2026, 5, 1) else D(100)


def test_both_returns_of_the_whole_period_skip_moves_between_own_accounts() -> None:
    """1000 paid in, 100 taken out, shares bought late for 800 now worth 400. Time-weighted: the
    900 left became 500. Money-weighted: a loss too, of a similar size."""
    entries: list[AnyEntry] = [
        *ENTRIES[:1],
        ENTRIES[3],
        Buy("a", date(2026, 4, 1), "5", "ZZZ", D(8), D(100), PLN, zl(0)),
    ]
    context = PortfolioContext(
        entries=entries,
        accounts=[A],
        instruments={"ZZZ": InstrumentInfo("ZZZ", "Share", "stock", PLN, Sleeve.SATELLITE)},
        prices=Prices(),
        fx=StaticFx({}),
        as_of=date(2026, 6, 1),
    )
    data = build_dashboard_data(context, "ALL")
    assert data.change_pln == D(-400)
    assert data.paid_in_return_pct is not None
    assert round(data.paid_in_return_pct, 2) == D("-44.44")  # -400 of the 900 left in
    assert data.portfolio_return is not None
    assert round(data.portfolio_return.period_pct, 2) == D("-44.44")
    assert data.investor_return is not None
    assert D(-50) < data.investor_return.period_pct < D(-40)


def statement() -> dict[str, list[list[str | None]]]:
    when = serial(date(2026, 4, 7))
    data = sheets()
    header = data["Cash Operations"][:5]
    data["Cash Operations"] = [
        *header,
        cash_row("IKE deposit", "", when, "600", 901, "Transfer in operation on account with id 1"),
        cash_row("Transfer", "", when, "50", 902, "Currency conversion, USD to PLN"),
        cash_row("Deposit", "", when, "70", 903, "bank deposit"),
        cash_row("IKE deposit", "", when, "80", 904, "bank deposit"),
    ]
    return data


def test_the_importer_marks_transfers_between_own_accounts() -> None:
    entries = map_statement(parse_sheets(statement()), PLN_ACCOUNT).entries
    marked = {e.key: e.internal for e in entries if isinstance(e, Deposit)}
    assert marked == {"ike:901": True, "ike:902": True, "ike:903": False, "ike:904": False}


def test_a_stored_entry_keeps_the_mark_and_an_old_one_has_none() -> None:
    entry = Deposit("a", date(2026, 1, 2), "k", zl(5), internal=True)
    row = to_row(entry)
    assert from_row(row) == entry
    del row.payload["internal"]  # written before the mark existed
    assert from_row(row) == Deposit("a", date(2026, 1, 2), "k", zl(5))


def test_importing_again_marks_what_was_stored_without_the_mark(tmp_path: Path) -> None:
    engine: Engine = new_database(tmp_path, instruments=[], entries=[])
    mapped = map_statement(parse_sheets(statement()), PLN_ACCOUNT)
    _store(engine, mapped)
    with session_scope(engine) as session:
        from sqlalchemy import select

        from myportfolio.db.models import LedgerEntryRow

        for row in session.scalars(select(LedgerEntryRow)):
            row.payload = {k: v for k, v in row.payload.items() if k != "internal"}
    added, _ = _store(engine, mapped)
    with session_scope(engine) as session:
        marked = [e for e in load_entries(session) if isinstance(e, Deposit) and e.internal]
    engine.dispose()
    assert added == 0
    assert len(marked) == 2
