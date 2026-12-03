"""Helpers shared by the XTB importer tests: the invented statement and a tiny XLSX writer."""

import json
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

FIXTURE = Path(__file__).parent / "fixtures" / "xtb" / "statement_usd.json"


def sheets() -> dict[str, list[list[str | None]]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["sheets"]  # type: ignore[no-any-return]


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
