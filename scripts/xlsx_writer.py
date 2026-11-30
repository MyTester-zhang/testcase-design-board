#!/usr/bin/env python3
"""
Minimal OOXML .xlsx writer -- Python standard library only.

No openpyxl / pandas / xlsxwriter dependency. Produces a real Excel workbook
with multiple sheets, frozen header, auto filter, column widths, wrapped text,
custom row heights and list data validations.

Sheet dict:
    {
      "name": "Sheet1",
      "columns": ["A", "B"],
      "rows": [["1", "2"], [], ["3", "4"]],   # [] = blank spacer row
      "validations": [{"col": 2, "values": ["Yes", "No"]}],
                      # or {"sqref": "B5 B9", "values": [...]}
      "heights": {1: 26, 7: 90},             # 1-based Excel row -> height
      "boundary_rows": [4, 8],               # rows getting a stronger bottom border (case separators)
      "autofilter": True,                    # or "A1:L20" to exclude trailing summary rows
    }

Header style: NO vivid fill -- plain background, dark bold text, thin grey border.
No conditional colouring: status is carried by the cell value and its dropdown.
"""

from __future__ import annotations

import os
import re
import tempfile
import zipfile
from xml.sax.saxutils import escape as _xml_escape

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"

_XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def _clean(value) -> str:
    """Coerce to str and remove characters illegal in XML 1.0."""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = str(value)
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    out = []
    for ch in text:
        code = ord(ch)
        if 0xD800 <= code <= 0xDFFF:
            continue
        if code < 32 and ch not in "\t\n":
            continue
        out.append(ch)
    result = "".join(out)
    if len(result) > 32000:
        result = result[:32000] + "\n[内容超长已截断]"
    return result


def _t(value) -> str:
    return _xml_escape(_clean(value))


def _attr(value) -> str:
    return _xml_escape(_clean(value), {'"': "&quot;", "'": "&apos;"})


def col_letter(index: int) -> str:
    """1-based column index -> Excel column letters."""
    letters = ""
    n = index
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def display_width(value) -> int:
    """Widest visual line of a cell; multi-line cells should not inflate columns."""
    best = 0
    for line in _clean(value).split("\n"):
        width = sum(2 if ord(ch) > 127 else 1 for ch in line)
        best = max(best, width)
    return best


def compute_widths(columns: list, rows: list) -> list:
    """Per-column width, shared by the sheet XML and by row-height estimation."""
    widths = []
    for idx, header in enumerate(columns, start=1):
        widest = display_width(header)
        for row in rows:
            if isinstance(row, (list, tuple)) and idx - 1 < len(row):
                widest = max(widest, display_width(row[idx - 1]))
        widths.append(min(60, max(12, widest + 4)))
    return widths


def _sheet_name(name: str, used: set) -> str:
    safe = re.sub(r"[\\/*?:\[\]]", "_", _clean(name)).strip() or "Sheet"
    safe = safe[:31]
    base, i = safe, 2
    while safe in used:
        suffix = f"_{i}"
        safe = base[: 31 - len(suffix)] + suffix
        i += 1
    used.add(safe)
    return safe


def _row_open(index: int, heights: dict, default: int = 15) -> str:
    height = heights.get(index)
    if height:
        return f'<row r="{index}" ht="{height}" customHeight="1">'
    return f'<row r="{index}">'


def _build_sheet_xml(sheet: dict) -> str:
    columns = [_clean(c) for c in sheet.get("columns", [])]
    rows = sheet.get("rows", []) or []
    heights = sheet.get("heights", {}) or {}
    boundary_rows = set(sheet.get("boundary_rows", []) or [])
    n_cols = len(columns)
    n_rows = len(rows) + 1

    # --- column widths ---
    cols_xml = [
        f'<col min="{idx}" max="{idx}" width="{width}" customWidth="1"/>'
        for idx, width in enumerate(compute_widths(columns, rows), start=1)
    ]

    parts = [
        _XML_DECL,
        f'<worksheet xmlns="{MAIN_NS}">',
        '<sheetViews><sheetView workbookViewId="0">',
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>',
        '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/>',
        '</sheetView></sheetViews>',
        '<sheetFormatPr defaultRowHeight="15"/>',
        '<cols>' + "".join(cols_xml) + '</cols>',
        '<sheetData>',
    ]

    header_cells = []
    for idx, header in enumerate(columns, start=1):
        ref = f"{col_letter(idx)}1"
        header_cells.append(
            f'<c r="{ref}" s="1" t="inlineStr"><is><t xml:space="preserve">{_t(header)}</t></is></c>'
        )
    parts.append(_row_open(1, heights, 26) + "".join(header_cells) + '</row>')

    for r_idx, row in enumerate(rows, start=2):
        row = list(row) if isinstance(row, (list, tuple)) else []
        if not row:  # spacer row between case blocks
            parts.append(_row_open(r_idx, heights, 9) + '</row>')
            continue
        style = 3 if r_idx in boundary_rows else 2
        cells = []
        for c_idx, value in enumerate(row[:n_cols], start=1):
            ref = f"{col_letter(c_idx)}{r_idx}"
            cells.append(
                f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{_t(value)}</t></is></c>'
            )
        for c_idx in range(len(row) + 1, n_cols + 1):
            cells.append(
                f'<c r="{col_letter(c_idx)}{r_idx}" s="{style}" t="inlineStr"><is><t></t></is></c>'
            )
        parts.append(_row_open(r_idx, heights) + "".join(cells) + '</row>')

    parts.append('</sheetData>')

    # autofilter 可为 True（覆盖整表）或一段具体 ref（用于把末尾的合计行排除在筛选区外）
    af = sheet.get("autofilter", True)
    if columns and af:
        ref = af if isinstance(af, str) else f"A1:{col_letter(n_cols)}{n_rows}"
        parts.append(f'<autoFilter ref="{_attr(ref)}"/>')

    # 主表只靠取值和下拉表达状态，不做条件着色：交付表统一用素色，
    # 避免执行人以为颜色是脚本给的结论
    validations = sheet.get("validations", []) or []
    if validations:
        pieces = []
        for item in validations:
            values = [_clean(v) for v in item.get("values", [])]
            if not values:
                continue
            sqref = item.get("sqref")
            if not sqref:
                col = int(item.get("col", 0))
                if col <= 0 or col > n_cols:
                    continue
                letter = col_letter(col)
                sqref = f"{letter}2:{letter}{max(n_rows, 500)}"
            joined = ",".join(values)
            if len(joined) > 240:
                continue
            pieces.append(
                '<dataValidation type="list" allowBlank="1" showInputMessage="1" '
                'showErrorMessage="1" errorTitle="取值不在允许范围内" '
                'error="请从下拉列表中选择" '
                f'sqref="{_attr(sqref)}"><formula1>"{_t(joined)}"</formula1></dataValidation>'
            )
        if pieces:
            parts.append(f'<dataValidations count="{len(pieces)}">' + "".join(pieces) + '</dataValidations>')

    parts.append('<pageMargins left="0.4" right="0.4" top="0.6" bottom="0.6" header="0.2" footer="0.2"/>')
    parts.append('</worksheet>')
    return "".join(parts)


def _styles_xml() -> str:
    """Header = dark bold text, NO fill; body = plain with thin grey borders."""
    return "".join([
        _XML_DECL,
        f'<styleSheet xmlns="{MAIN_NS}">',
        '<fonts count="3">',
        '<font><sz val="11"/><name val="Calibri"/></font>',
        '<font><b/><sz val="11"/><color rgb="FF1F2937"/><name val="Calibri"/></font>',
        '<font><sz val="11"/><color rgb="FF1F2937"/><name val="Calibri"/></font>',
        '</fonts>',
        '<fills count="3">',
        '<fill><patternFill patternType="none"/></fill>',
        '<fill><patternFill patternType="gray125"/></fill>',
        '<fill><patternFill patternType="solid"><fgColor rgb="FFF5F7FA"/><bgColor indexed="64"/></patternFill></fill>',
        '</fills>',
        '<borders count="3">',
        '<border><left/><right/><top/><bottom/><diagonal/></border>',
        '<border>'
        '<left style="thin"><color rgb="FFD9DEE5"/></left>'
        '<right style="thin"><color rgb="FFD9DEE5"/></right>'
        '<top style="thin"><color rgb="FFD9DEE5"/></top>'
        '<bottom style="thin"><color rgb="FFD9DEE5"/></bottom><diagonal/>'
        '</border>',
        '<border>'
        '<left style="thin"><color rgb="FFD9DEE5"/></left>'
        '<right style="thin"><color rgb="FFD9DEE5"/></right>'
        '<top style="thin"><color rgb="FFD9DEE5"/></top>'
        '<bottom style="medium"><color rgb="FF9AA4B2"/></bottom><diagonal/>'
        '</border>',
        '</borders>',
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>',
        '<cellXfs count="4">',
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>',
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="1" xfId="0" '
        'applyFont="1" applyBorder="1" applyAlignment="1">'
        '<alignment horizontal="left" vertical="center" wrapText="1"/></xf>',
        '<xf numFmtId="0" fontId="2" fillId="0" borderId="1" xfId="0" '
        'applyFont="1" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="top" wrapText="1"/></xf>',
        '<xf numFmtId="0" fontId="2" fillId="0" borderId="2" xfId="0" '
        'applyFont="1" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="top" wrapText="1"/></xf>',
        '</cellXfs>',
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>',
        # 不做条件着色：dxfs 留空，避免交付表出现自造的颜色结论
        '<dxfs count="0"/>',
        '</styleSheet>',
    ])


def write_xlsx(path: str, sheets: list) -> str:
    """Write sheets to an .xlsx file. Returns the absolute path."""
    if not sheets:
        raise ValueError("至少需要一个 sheet")

    out = os.path.abspath(path)
    parent = os.path.dirname(out)
    if parent:
        os.makedirs(parent, exist_ok=True)

    used_names = set()
    prepared = []
    for i, sheet in enumerate(sheets, start=1):
        prepared.append({
            "name": _sheet_name(sheet.get("name") or f"Sheet{i}", used_names),
            "xml": _build_sheet_xml(sheet),
        })

    ct = [
        _XML_DECL,
        f'<Types xmlns="{CT_NS}">',
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
    ]
    for i in range(len(prepared)):
        ct.append(
            f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
    ct.append('</Types>')

    root_rels = "".join([
        _XML_DECL,
        f'<Relationships xmlns="{PKG_REL_NS}">',
        f'<Relationship Id="rId1" Type="{REL_NS}/officeDocument" Target="xl/workbook.xml"/>',
        '</Relationships>',
    ])

    sheet_tags = "".join(
        f'<sheet name="{_attr(s["name"])}" sheetId="{i}" r:id="rId{i}"/>'
        for i, s in enumerate(prepared, start=1)
    )
    workbook = "".join([
        _XML_DECL,
        f'<workbook xmlns="{MAIN_NS}" xmlns:r="{REL_NS}">',
        f'<sheets>{sheet_tags}</sheets>',
        '</workbook>',
    ])

    rel_items = "".join(
        f'<Relationship Id="rId{i}" Type="{REL_NS}/worksheet" Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, len(prepared) + 1)
    )
    styles_rid = f"rId{len(prepared) + 1}"
    rel_items += (
        f'<Relationship Id="{styles_rid}" Type="{REL_NS}/styles" Target="styles.xml"/>'
    )
    workbook_rels = "".join([
        _XML_DECL,
        f'<Relationships xmlns="{PKG_REL_NS}">', rel_items, '</Relationships>',
    ])

    # Close the temporary handle before ZipFile opens it (required on Windows).
    # Replacing only a complete ZIP preserves an existing workbook on failure.
    with tempfile.NamedTemporaryFile(dir=parent, prefix=".testcase-", suffix=".tmp", delete=False) as handle:
        staged = handle.name
    try:
        with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", "".join(ct))
            zf.writestr("_rels/.rels", root_rels)
            zf.writestr("xl/workbook.xml", workbook)
            zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
            zf.writestr("xl/styles.xml", _styles_xml())
            for i, item in enumerate(prepared, start=1):
                zf.writestr(f"xl/worksheets/sheet{i}.xml", item["xml"])
        os.replace(staged, out)
    finally:
        if os.path.exists(staged):
            os.unlink(staged)

    return out


if __name__ == "__main__":
    import json
    import sys

    payload = json.load(sys.stdin)
    dest = write_xlsx(payload["output"], payload["sheets"])
    print(json.dumps({"output": dest}, ensure_ascii=False))
