"""Parse the sheets of an xStation statement into typed records and a list of issues.

Columns are found by header name, never by position, because the layout changes between
xStation versions. Anything unrecognised (an operation type, an unreadable comment, a missing
column) becomes an :class:`Issue` for the owner to see; nothing is dropped silently.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from myportfolio.importers.xtb.xlsx import read_xlsx

Sheet = Sequence[Sequence[str | None]]

EXCEL_EPOCH = datetime(1899, 12, 30, tzinfo=UTC)

# Operation types seen in real exports (docs/05-xtb-import.md). Others are reported as issues.
KNOWN_TYPES = frozenset(
    {
        "Deposit",
        "IKE deposit",
        "Withdrawal",
        "Transfer",
        "Stock purchase",
        "Stock sell",
        "Dividend",
        "Withholding tax",
        "SEC fee",
        "Free funds interest",
        "Free funds interest tax",
    }
)
# Newer xStation exports name the cash leg of a sale "Stocks/ETF sale" (and of a purchase
# "Stock purchase"); both are the same operation as the older "Stock sell".
TYPE_ALIASES = {"Stocks/ETF sale": "Stock sell", "Stocks/ETF purchase": "Stock purchase"}
_TRADE_COMMENT = re.compile(
    r"^(?P<side>OPEN|CLOSE) BUY(?: \S+)? (?P<qty>\d+(?:\.\d+)?)(?:/(?P<total>\d+(?:\.\d+)?))? "
    r"@ (?P<price>\d+(?:\.\d+)?)$"
)
_CASH_COLUMNS = ("Type", "Instrument", "Ticker", "Category", "Time", "Amount", "ID", "Comment")
_CLOSED_COLUMNS = (
    "Instrument",
    "Ticker",
    "Category",
    "Type",
    "Volume",
    "Open Price",
    "Open Time (UTC)",
    "Close Price",
    "Close Time (UTC)",
    "Product",
    "Profit/Loss",
    "Position ID",
)
_OPEN_COLUMNS = ("Product", "Instrument/Position", "Ticker", "Category", "Volume", "Open price")


class XtbFormatError(ValueError):
    """The statement does not have the sheets or columns the importer relies on."""


@dataclass(frozen=True)
class Issue:
    sheet: str
    row: int  # 1-based, as in the spreadsheet
    message: str


@dataclass(frozen=True)
class Trade:
    """The structured part of a purchase or sale comment, e.g. ``CLOSE BUY 41/44 @ 82.50``."""

    side: str  # "open" | "close"
    quantity: Decimal  # filled in this operation
    position_volume: Decimal | None  # the whole position when it was filled in parts
    price: Decimal  # per unit, in the instrument's quotation currency


@dataclass(frozen=True)
class CashOperation:
    row: int
    id: str
    type: str
    ticker: str
    instrument: str
    category: str
    time: datetime
    amount: Decimal  # in the account currency, signed
    comment: str
    product: str
    position_id: str | None
    trade: Trade | None


@dataclass(frozen=True)
class ClosedPosition:
    row: int
    position_id: str
    ticker: str
    instrument: str
    category: str
    volume: Decimal
    open_price: Decimal
    open_time: datetime
    close_price: Decimal
    close_time: datetime
    product: str
    profit: Decimal


@dataclass(frozen=True)
class OpenPosition:
    row: int
    product: str
    ticker: str
    instrument: str
    category: str
    volume: Decimal
    open_price: Decimal | None


@dataclass(frozen=True)
class ParsedExport:
    account_number: str
    generated_at: datetime | None
    cash: tuple[CashOperation, ...]
    closed: tuple[ClosedPosition, ...]
    open: tuple[OpenPosition, ...]
    open_value: dict[str, Decimal]  # per product, as reported
    issues: tuple[Issue, ...] = field(default=())


def excel_time(serial: str) -> datetime:
    """xStation writes UTC timestamps as Excel serial days; seconds are the useful precision."""
    days = Decimal(serial)
    return EXCEL_EPOCH + timedelta(seconds=int((days * 86400).to_integral_value()))


def _when(text: str | None) -> datetime | None:
    value = _decimal(text)
    return None if value is None else excel_time(str(value))


def _decimal(text: str | None) -> Decimal | None:
    if text is None or text.strip() == "":
        return None
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _identifier(text: str | None) -> str | None:
    """IDs arrive as ``2.876674628E9`` in some columns; they are whole numbers."""
    value = _decimal(text)
    if value is None or value != value.to_integral_value():
        return None
    return str(int(value))


def _header(
    sheet: Sheet, first: str, required: Sequence[str], name: str
) -> tuple[int, dict[str, int]]:
    for index, row in enumerate(sheet):
        if row and row[0] == first and all(column in row for column in required):
            return index, {str(cell): i for i, cell in enumerate(row) if cell}
    raise XtbFormatError(f"sheet {name!r}: no header row with {', '.join(required)}")


def _cell(row: Sequence[str | None], columns: Mapping[str, int], name: str) -> str:
    index = columns.get(name)
    return (row[index] or "").strip() if index is not None and index < len(row) else ""


def _account_number(sheet: Sheet) -> str:
    for row in sheet[:3]:
        if row and row[0] == "Account number" and len(row) > 1 and row[1]:
            return str(row[1])
    raise XtbFormatError("the statement does not state the account number")


def _parse_cash(sheet: Sheet, issues: list[Issue]) -> list[CashOperation]:
    start, columns = _header(sheet, "Type", _CASH_COLUMNS, "Cash Operations")
    operations: list[CashOperation] = []
    for offset, row in enumerate(sheet[start + 1 :], start=start + 2):
        kind = _cell(row, columns, "Type")
        kind = TYPE_ALIASES.get(kind, kind)
        if kind in ("", "Total"):
            continue
        amount = _decimal(_cell(row, columns, "Amount"))
        time = _when(_cell(row, columns, "Time"))
        identifier = _identifier(_cell(row, columns, "ID"))
        if amount is None or time is None or identifier is None:
            issues.append(Issue("Cash Operations", offset, f"unreadable {kind!r} operation"))
            continue
        comment = _cell(row, columns, "Comment")
        if kind not in KNOWN_TYPES:
            issues.append(Issue("Cash Operations", offset, f"unknown operation type {kind!r}"))
        trade = None
        if kind in ("Stock purchase", "Stock sell"):
            trade = _parse_trade(comment)
            if trade is None:
                issues.append(Issue("Cash Operations", offset, f"unreadable {kind!r} comment"))
        operations.append(
            CashOperation(
                row=offset,
                id=identifier,
                type=kind,
                ticker=_cell(row, columns, "Ticker"),
                instrument=_cell(row, columns, "Instrument"),
                category=_cell(row, columns, "Category"),
                time=time,
                amount=amount,
                comment=comment,
                product=_cell(row, columns, "Product"),
                position_id=_identifier(_cell(row, columns, "Position ID")),
                trade=trade,
            )
        )
    return operations


def _parse_trade(comment: str) -> Trade | None:
    match = _TRADE_COMMENT.match(comment)
    if match is None:
        return None
    total = match["total"]
    return Trade(
        side=match["side"].lower(),
        quantity=Decimal(match["qty"]),
        position_volume=Decimal(total) if total else None,
        price=Decimal(match["price"]),
    )


def _parse_closed(sheet: Sheet, issues: list[Issue]) -> list[ClosedPosition]:
    start, columns = _header(sheet, "Instrument", _CLOSED_COLUMNS, "Closed Positions")
    positions: list[ClosedPosition] = []
    for offset, row in enumerate(sheet[start + 1 :], start=start + 2):
        if not _cell(row, columns, "Ticker"):
            continue  # the trailing "Profit/loss" summary line
        numbers = {
            name: _decimal(_cell(row, columns, name))
            for name in ("Volume", "Open Price", "Close Price", "Profit/Loss")
        }
        opened = _when(_cell(row, columns, "Open Time (UTC)"))
        closed = _when(_cell(row, columns, "Close Time (UTC)"))
        identifier = _identifier(_cell(row, columns, "Position ID"))
        volume, open_price, close_price, profit = (
            numbers["Volume"],
            numbers["Open Price"],
            numbers["Close Price"],
            numbers["Profit/Loss"],
        )
        if (
            volume is None
            or open_price is None
            or close_price is None
            or profit is None
            or identifier is None
            or opened is None
            or closed is None
        ):
            issues.append(Issue("Closed Positions", offset, "unreadable closed position"))
            continue
        if _cell(row, columns, "Type") != "BUY":
            issues.append(Issue("Closed Positions", offset, "only long (BUY) positions are known"))
        positions.append(
            ClosedPosition(
                row=offset,
                position_id=identifier,
                ticker=_cell(row, columns, "Ticker"),
                instrument=_cell(row, columns, "Instrument"),
                category=_cell(row, columns, "Category"),
                volume=volume,
                open_price=open_price,
                open_time=opened,
                close_price=close_price,
                close_time=closed,
                product=_cell(row, columns, "Product"),
                profit=profit,
            )
        )
    return positions


def _parse_open(sheet: Sheet, issues: list[Issue]) -> tuple[list[OpenPosition], dict[str, Decimal]]:
    value: dict[str, Decimal] = {}
    for row in sheet:
        if len(row) > 2 and row[1] == "Open position value" and row[0]:
            amount = _decimal(row[2])
            if amount is not None:
                value[str(row[0])] = amount
    start, columns = _header(sheet, "Product", _OPEN_COLUMNS, "Open Positions")
    positions: list[OpenPosition] = []
    for offset, row in enumerate(sheet[start + 1 :], start=start + 2):
        ticker = _cell(row, columns, "Ticker")
        if not ticker:
            continue
        name = _cell(row, columns, "Instrument/Position")
        if name.isdigit():
            continue  # a per-position line: its parent line already carries the total volume
        volume = _decimal(_cell(row, columns, "Volume"))
        if volume is None:
            issues.append(Issue("Open Positions", offset, "unreadable open position"))
            continue
        positions.append(
            OpenPosition(
                row=offset,
                product=_cell(row, columns, "Product"),
                ticker=ticker,
                instrument=name,
                category=_cell(row, columns, "Category"),
                volume=volume,
                open_price=_decimal(_cell(row, columns, "Open price")),
            )
        )
    return positions, value


def parse_sheets(sheets: Mapping[str, Sheet]) -> ParsedExport:
    missing = [
        n for n in ("Cash Operations", "Closed Positions", "Open Positions") if n not in sheets
    ]
    if missing:
        raise XtbFormatError(f"missing sheet(s): {', '.join(missing)}")
    issues: list[Issue] = []
    cash = _parse_cash(sheets["Cash Operations"], issues)
    closed = _parse_closed(sheets["Closed Positions"], issues)
    open_positions, open_value = _parse_open(sheets["Open Positions"], issues)
    generated = None
    for row in sheets["Open Positions"][:5]:
        if row and row[0] == "Data as of report generated" and len(row) > 1 and row[1]:
            generated = excel_time(row[1])
    return ParsedExport(
        account_number=_account_number(sheets["Cash Operations"]),
        generated_at=generated,
        cash=tuple(cash),
        closed=tuple(closed),
        open=tuple(open_positions),
        open_value=open_value,
        issues=tuple(issues),
    )


def parse_xtb_file(path: Path) -> ParsedExport:
    from myportfolio.importers.xtb.reconcile import reconcile

    export = parse_sheets(read_xlsx(path))
    return replace(export, issues=export.issues + tuple(reconcile(export)))
