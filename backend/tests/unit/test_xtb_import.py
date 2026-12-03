import json
import zipfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from myportfolio.importers.xtb.parser import (
    XtbFormatError,
    excel_time,
    parse_sheets,
    parse_xtb_file,
)
from myportfolio.importers.xtb.xlsx import MAX_MEMBER_BYTES, XlsxError, read_xlsx

D = Decimal
FIXTURE = Path(__file__).parent.parent / "fixtures" / "xtb" / "statement_usd.json"


def sheets() -> dict[str, list[list[str | None]]]:
    return json.loads(FIXTURE.read_text())["sheets"]  # type: ignore[no-any-return]


def column_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def write_xlsx(
    path: Path, data: dict[str, list[list[str | None]]], *, shared: bool = False
) -> Path:
    """A minimal workbook like the ones xStation produces (inline or shared strings)."""
    strings: list[str] = []
    sheet_xml: list[str] = []
    for rows in data.values():
        body = []
        for r, row in enumerate(rows, start=1):
            cells = []
            for c, value in enumerate(row):
                if value is None:
                    continue
                ref = f"{column_letter(c)}{r}"
                try:
                    float(value)
                    cells.append(f'<c r="{ref}"><v>{value}</v></c>')
                except ValueError:
                    if shared:
                        strings.append(value)
                        cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
                    else:
                        cells.append(
                            f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>'
                        )
            body.append(f'<row r="{r}">{"".join(cells)}</row>')
        sheet_xml.append(
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"<sheetData>{''.join(body)}</sheetData></worksheet>"
        )
    ns = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    workbook = (
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f"{ns}><sheets>"
        + "".join(
            f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>'
            for i, n in enumerate(data, start=1)
        )
        + "</sheets></workbook>"
    )
    rels = (
        "<Relationships>"
        + "".join(
            f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>'
            for i in range(1, len(data) + 1)
        )
        + "</Relationships>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", rels)
        for i, xml in enumerate(sheet_xml, start=1):
            archive.writestr(f"xl/worksheets/sheet{i}.xml", xml)
        if shared:
            items = "".join(f"<si><t>{escape(s)}</t></si>" for s in strings)
            archive.writestr(
                "xl/sharedStrings.xml",
                f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">{items}</sst>',
            )
    return path


class TestReader:
    @pytest.mark.parametrize("shared", [False, True])
    def test_a_workbook_round_trips(self, tmp_path: Path, shared: bool) -> None:
        data = sheets()
        read = read_xlsx(write_xlsx(tmp_path / "a.xlsx", data, shared=shared))
        assert list(read) == list(data)
        assert read["Cash Operations"][5] == data["Cash Operations"][5]
        assert read["Closed Positions"][-1][0] == "Profit/loss"

    def test_empty_cells_are_none_and_blank_rows_are_empty(self, tmp_path: Path) -> None:
        path = write_xlsx(tmp_path / "a.xlsx", {"S": [["a", None, "c"], [], ["x"]]})
        assert read_xlsx(path)["S"] == [["a", None, "c"], [], ["x"]]

    def test_something_that_is_not_a_workbook_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "x.xlsx"
        path.write_text("not a zip")
        with pytest.raises(XlsxError, match="not an XLSX"):
            read_xlsx(path)
        with pytest.raises(XlsxError):
            read_xlsx(tmp_path / "missing.xlsx")

    def test_a_workbook_without_its_parts_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "x.xlsx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("other.txt", "x")
        with pytest.raises(XlsxError, match="missing part"):
            read_xlsx(path)

    def test_xml_entities_are_refused(self, tmp_path: Path) -> None:
        path = write_xlsx(tmp_path / "x.xlsx", {"S": [["a"]]})
        bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><sst/>'
        with zipfile.ZipFile(path, "a") as archive:
            archive.writestr("xl/sharedStrings.xml", bomb)
        with pytest.raises(XlsxError, match="entities"):
            read_xlsx(path)

    def test_oversized_parts_are_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = write_xlsx(tmp_path / "x.xlsx", {"S": [["a"]]})
        monkeypatch.setattr("myportfolio.importers.xtb.xlsx.MAX_MEMBER_BYTES", 10)
        with pytest.raises(XlsxError, match="too large"):
            read_xlsx(path)
        assert MAX_MEMBER_BYTES > 10_000_000

    def test_a_bad_cell_reference_is_refused(self, tmp_path: Path) -> None:
        path = write_xlsx(tmp_path / "x.xlsx", {"S": [["a"]]})
        broken = (
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row><c r="1"><v>1</v></c></row></sheetData></worksheet>'
        )
        with zipfile.ZipFile(tmp_path / "y.xlsx", "w") as out, zipfile.ZipFile(path) as source:
            for name in source.namelist():
                out.writestr(name, broken if name.endswith("sheet1.xml") else source.read(name))
        with pytest.raises(XlsxError, match="cell reference"):
            read_xlsx(tmp_path / "y.xlsx")


class TestParser:
    def test_excel_serials_become_utc_times(self) -> None:
        assert excel_time("46359.5") == datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
        assert excel_time("38718.0") == datetime(2006, 1, 1, tzinfo=UTC)
        assert excel_time("46338.4225469213").second == 28  # rounded to the second

    def test_cash_operations_are_typed(self) -> None:
        export = parse_sheets(sheets())
        assert export.account_number == "11111111"
        assert export.generated_at == excel_time("46359.6")
        by_id = {op.id: op for op in export.cash}
        assert len(export.cash) == 15
        buy = by_id["9002"]
        assert (buy.type, buy.ticker, buy.amount, buy.position_id) == (
            "Stock purchase",
            "AAA.US",
            D("-300.0"),
            "501",
        )
        assert buy.trade is not None
        assert (buy.trade.side, buy.trade.quantity, buy.trade.position_volume) == (
            "open",
            D(3),
            D(5),
        )
        assert buy.trade.price == D("100.00")

    def test_a_comment_may_repeat_the_ticker_and_omit_the_position_total(self) -> None:
        trade = {op.id: op for op in parse_sheets(sheets()).cash}["9004"].trade
        assert trade is not None
        assert (trade.quantity, trade.position_volume, trade.price) == (D(4), None, D("102.50"))

    def test_non_trades_carry_no_trade_details(self) -> None:
        by_id = {op.id: op for op in parse_sheets(sheets()).cash}
        assert by_id["9001"].trade is None
        assert by_id["9007"].amount == D("2.0")
        assert by_id["9008"].amount == D("-0.3")
        assert by_id["9012"].comment.startswith("Currency conversion, USD to PLN")

    def test_closed_and_open_positions_are_typed(self) -> None:
        export = parse_sheets(sheets())
        assert [(c.position_id, c.volume, c.profit) for c in export.closed] == [
            ("501", D(1), D(32)),
            ("501", D(2), D(64)),
            ("504", D(1), D(10)),
        ]
        assert [(p.ticker, p.volume) for p in export.open] == [
            ("AAA.US", D(2)),
            ("BBB.US", D(8)),
            ("CCC.US", D(1)),
        ]
        assert export.open_value == {"My Trades": D("900.0")}

    def test_summary_rows_and_position_lines_are_not_operations_or_positions(self) -> None:
        export = parse_sheets(sheets())
        assert all(op.type != "Total" for op in export.cash)
        assert all(not p.instrument.isdigit() for p in export.open)

    def test_columns_are_found_by_name_not_position(self) -> None:
        data = sheets()
        cash = data["Cash Operations"]
        order = [4, 3, 2, 1, 0, 5, 6, 7, 8, 9]  # shuffle the leading columns
        data["Cash Operations"] = [
            row if i < 5 and i != 4 else [row[j] if j < len(row) else None for j in order]
            for i, row in enumerate(cash)
        ]
        # only the data rows and header are permuted; "Type" must then not be the first column
        with pytest.raises(XtbFormatError, match="no header row"):
            parse_sheets(data)


class TestIssues:
    def test_unknown_operation_types_are_reported_but_kept(self) -> None:
        export = parse_sheets(sheets())
        assert any("unknown operation type 'Margin call'" in i.message for i in export.issues)
        assert "Margin call" in {op.type for op in export.cash}

    def test_unreadable_rows_are_reported_not_dropped_silently(self) -> None:
        data = sheets()
        data["Cash Operations"].append(
            ["Deposit", "", "", "", "not-a-time", "1", "1", "c", "p", ""]
        )
        data["Cash Operations"].append(
            ["Stock purchase", "X", "XXX.US", "STOCK", "46000.5", "-5", "77", "garbled", "p", ""]
        )
        data["Closed Positions"].insert(5, ["X", "XXX.US", "STOCK", "BUY", "oops"] + [None] * 19)
        data["Open Positions"].append(["My Trades", "Y", "YYY.US", "STOCK", "", "many"])
        messages = [i.message for i in parse_sheets(data).issues]
        assert "unreadable 'Deposit' operation" in messages
        assert "unreadable 'Stock purchase' comment" in messages
        assert "unreadable closed position" in messages
        assert "unreadable open position" in messages

    def test_short_positions_are_flagged_because_only_longs_are_known(self) -> None:
        data = sheets()
        data["Closed Positions"][5][3] = "SELL"
        assert any("only long" in i.message for i in parse_sheets(data).issues)

    def test_the_file_level_reader_adds_the_cross_checks(self, tmp_path: Path) -> None:
        export = parse_xtb_file(write_xlsx(tmp_path / "s.xlsx", sheets()))
        messages = [i.message for i in export.issues]
        assert len(messages) == 3
        assert any("purchase of position 504 is missing" in m for m in messages)
        assert any("BBB.US: Open Positions has +4 more" in m for m in messages)
        assert any("Margin call" in m for m in messages)

    def test_a_consistent_statement_has_no_issues(self, tmp_path: Path) -> None:
        data = sheets()
        data["Cash Operations"] = [
            r
            for r in data["Cash Operations"]
            if r[:1] not in (["Margin call"],) and r[6:7] != ["9014"]
        ]
        data["Closed Positions"] = [r for r in data["Closed Positions"] if r[-2:-1] != ["504.0"]]
        data["Open Positions"][10][5] = "4.0"
        assert parse_xtb_file(write_xlsx(tmp_path / "s.xlsx", data)).issues == ()

    def test_a_mismatch_between_cash_sales_and_closed_volume_is_reported(
        self, tmp_path: Path
    ) -> None:
        data = sheets()
        data["Closed Positions"][5][4] = "2.0"
        messages = [i.message for i in parse_xtb_file(write_xlsx(tmp_path / "s.xlsx", data)).issues]
        assert any(
            "closed 4.0 in Closed Positions but Cash Operations sold 3" in m for m in messages
        )


class TestFormatErrors:
    def test_missing_sheets_are_named(self) -> None:
        with pytest.raises(XtbFormatError, match="Closed Positions"):
            parse_sheets({"Cash Operations": [], "Open Positions": []})

    def test_a_statement_without_an_account_number_is_refused(self) -> None:
        data = sheets()
        data["Cash Operations"][0] = ["Something else"]
        with pytest.raises(XtbFormatError, match="account number"):
            parse_sheets(data)

    def test_a_missing_column_is_refused_by_name(self) -> None:
        data = sheets()
        data["Closed Positions"][4] = [c for c in data["Closed Positions"][4] if c != "Position ID"]  # type: ignore[misc]
        with pytest.raises(XtbFormatError, match="Position ID"):
            parse_sheets(data)

    def test_an_empty_statement_is_valid_and_empty(self) -> None:
        data = sheets()
        data["Cash Operations"] = [*data["Cash Operations"][:5], ["Total"]]
        data["Closed Positions"] = [*data["Closed Positions"][:5], ["Profit/loss"]]
        data["Open Positions"] = data["Open Positions"][:8]
        export = parse_sheets(data)
        assert (export.cash, export.closed, export.open, export.issues) == ((), (), (), ())
