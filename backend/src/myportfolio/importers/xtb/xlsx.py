"""Minimal XLSX reader on the standard library: sheets become lists of string cells.

An xStation export is a plain workbook (strings and numbers, no formulas that matter), so a full
spreadsheet library is not needed. The file is treated as untrusted: size limits and no XML
entities or DTDs, so a crafted archive cannot exhaust memory.
"""

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

Rows = list[list[str | None]]

MAX_MEMBER_BYTES = 32 * 1024 * 1024
_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS = {"m": _MAIN}


class XlsxError(ValueError):
    """The file is not a workbook this reader understands."""


def _xml(archive: zipfile.ZipFile, name: str) -> ET.Element:
    try:
        info = archive.getinfo(name)
    except KeyError:
        raise XlsxError(f"missing part {name}") from None
    if info.file_size > MAX_MEMBER_BYTES:
        raise XlsxError(f"part {name} is too large")
    data = archive.read(name)
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise XlsxError(f"part {name} declares XML entities")
    return ET.fromstring(data)  # noqa: S314 - entity declarations were refused just above


def _column(ref: str) -> int:
    match = re.match(r"[A-Z]+", ref)
    if match is None:
        raise XlsxError(f"bad cell reference {ref!r}")
    index = 0
    for char in match.group():
        index = index * 26 + ord(char) - 64
    return index - 1


def _text(node: ET.Element) -> str:
    return "".join(t.text or "" for t in node.iter(f"{{{_MAIN}}}t"))


def read_xlsx(path: Path) -> dict[str, Rows]:
    """Return every sheet by name; empty cells are ``None`` and short rows are not padded."""
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as error:
        raise XlsxError(f"{path.name} is not an XLSX file") from error
    with archive:
        strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = [
                _text(si) for si in _xml(archive, "xl/sharedStrings.xml").findall("m:si", _NS)
            ]
        targets = {
            rel.get("Id"): rel.get("Target", "")
            for rel in _xml(archive, "xl/_rels/workbook.xml.rels")
        }
        sheets: dict[str, Rows] = {}
        for sheet in _xml(archive, "xl/workbook.xml").iter(f"{{{_MAIN}}}sheet"):
            target = targets.get(sheet.get(f"{{{_REL}}}id"), "")
            part = "xl/" + target.removeprefix("/").removeprefix("xl/")
            sheets[sheet.get("name", "")] = _rows(_xml(archive, part), strings)
        return sheets


def _rows(root: ET.Element, strings: list[str]) -> Rows:
    rows: Rows = []
    for row in root.iter(f"{{{_MAIN}}}row"):
        cells: dict[int, str] = {}
        for cell in row.findall("m:c", _NS):
            kind = cell.get("t")
            value = cell.find("m:v", _NS)
            text: str
            if kind == "inlineStr":
                text = _text(cell)
            elif value is None or value.text is None:
                continue
            elif kind == "s":
                text = strings[int(value.text)]
            else:
                text = value.text
            cells[_column(cell.get("r", "A"))] = text
        rows.append([cells.get(i) for i in range(max(cells) + 1)] if cells else [])
    return rows
