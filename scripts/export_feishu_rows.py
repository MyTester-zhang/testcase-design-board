#!/usr/bin/env python3
"""生成飞书在线表格写入用的行数据（零第三方依赖）。

本脚本只产出数据，不负责授权、不新建文档、不调用连接器：
  1. 按生效版式（内置默认横向一步一行 / 用户模板一行一用例）组装与本地 xlsx 完全一致的页签行数据；
  2. 输出二维数组 JSON，交给宿主飞书连接器写入**用户给的原链接**；
  3. 同时输出主表 TSV，供未授权时粘贴降级使用。

  python3 export_feishu_rows.py --input cases.json --output-dir output/ \
      --target-link "用户给的飞书表格链接"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_testcase_workbook import (
    ALIASES,
    _norm,
    build_horizontal_sheet,
    build_wide_sheet,
    collect_requirements,
    combination_coverage,
    load_json,
    prepare_design,
    quantity_advisories,
    requirement_coverage,
    resolve_layout,
    source_order_summary,
    template_header_hints,
    template_mapping_hints,
    template_support,
)
from case_contract import validate_export_sheet, title_contract_summary
from coverage_contract import coverage_summary


def _sheet_rows(sheet: dict) -> list[list[str]]:
    """把内部 sheet 结构转成规整二维数组，首行为表头。"""
    columns = [str(c) for c in sheet["columns"]]
    width = len(columns)
    rows: list[list[str]] = [columns]
    for raw in sheet["rows"]:
        cells = ["" if v is None else str(v) for v in raw]
        if len(cells) < width:
            cells += [""] * (width - len(cells))
        rows.append(cells[:width])
    return rows


def _tsv(rows: list[list[str]]) -> str:
    def cell(value: str) -> str:
        return value.replace("\t", " ").replace("\r", " ").replace("\n", "\\n")

    return "\n".join("\t".join(cell(v) for v in row) for row in rows) + "\n"


def _stem(data: dict, input_path: str, override: str | None) -> str:
    raw = (
        override
        or (data.get("meta") or {}).get("requirement")
        or os.path.splitext(os.path.basename(input_path))[0]
    )
    return re.sub(r"[\\/:*?\"<>|\s]+", "_", str(raw)).strip("_")[:60] or "testcases"


def build(
    data: dict,
    template_path: str | None,
    target_link: str,
    *,
    skip_proofread: bool = False,
) -> dict:
    cases, tmps, warnings = prepare_design(data, skip_proofread=skip_proofread)
    layout, fields, source = resolve_layout(data, template_path)
    warnings += template_header_hints(fields, template_path)
    warnings += template_mapping_hints(cases, fields, template_path)

    # 与本地 Excel 一致，仅提供测试用例页签的写入数据。
    sheets = [
        build_horizontal_sheet(cases)
        if layout == "horizontal"
        else build_wide_sheet(cases, fields)
    ]
    validate_export_sheet(sheets[0], layout, ALIASES, _norm)
    reqs = collect_requirements(data, tmps, cases)

    payload = []
    for sheet in sheets:
        rows = _sheet_rows(sheet)
        payload.append({"name": sheet["name"], "row_count": len(rows), "rows": rows})

    return {
        "schema_version": 1,
        "validation_mode": "strict",
        "title_contract": title_contract_summary(data),
        "case_ordering": source_order_summary(data),
        "target_link": target_link,
        "mode": "write_in_place",
        "layout": layout,
        "fields": fields,
        "template_source": source,
        "cases": len(cases),
        "tmps": len(tmps),
        "coverage": {
            "requirements": requirement_coverage(reqs, tmps) if reqs else {},
            "combos": combination_coverage(tmps),
            "scope_evidence": coverage_summary(data),
        },
        "sheets": payload,
        "write_hint": (
            "仅把测试用例页签的 rows 写入 target_link 指向的表格，不创建其他辅助页签；"
            "写入前核对目标表头与生效版式是否一致，已有数据需先确认追加或覆盖，禁止静默清空。"
            "未授权时不得写入，改用本地 Excel 与可粘贴 TSV。"
        ),
        "warnings": warnings,
        "advisories": quantity_advisories(cases, data, tmps),
        "template_support": template_support(fields, template_path, layout),
        "proofreading": {
            "rule_scan_performed": not skip_proofread,
            "scope": "需求条目、TMP、用例、疑点、差集和实际评审/修订记录",
            "limitations": "有限词典与规则检查；语义和业务准确性需另行检查，不保证零错误",
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="生成飞书在线表格写入行数据（零依赖）")
    ap.add_argument("--input", required=True, help="cases.json 路径")
    ap.add_argument("--output-dir", default="output", help="输出目录")
    ap.add_argument("--template", help="用户模板文件（给出则一行一用例，表头完全照搬）")
    ap.add_argument("--target-link", default="", help="用户提供的飞书在线表格链接")
    ap.add_argument("--name", help="输出文件名前缀（可选）")
    ap.add_argument(
        "--skip-proofread",
        action="store_true",
        help="跳过文字校对（仅调试用，正式交付禁止）",
    )
    args = ap.parse_args()

    try:
        data = load_json(args.input)
        result = build(
            data, args.template, args.target_link, skip_proofread=args.skip_proofread
        )
        out_dir = os.path.abspath(args.output_dir)
        os.makedirs(out_dir, exist_ok=True)
        stem = _stem(data, args.input, args.name)

        json_path = os.path.join(out_dir, stem + "_飞书写入.json")
        tsv_path = os.path.join(out_dir, stem + "_飞书写入.tsv")
        with open(json_path, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        with open(tsv_path, "w", encoding="utf-8") as fh:
            fh.write(_tsv(result["sheets"][0]["rows"]))

        print(
            json.dumps(
                {
                    "schema_version": result["schema_version"],
                    "validation_mode": result["validation_mode"],
                    "title_contract": result["title_contract"],
                    "case_ordering": result["case_ordering"],
                    "json": json_path,
                    "tsv": tsv_path,
                    "target_link": result["target_link"],
                    "layout": result["layout"],
                    "cases": result["cases"],
                    "tmps": result["tmps"],
                    "coverage": result["coverage"],
                    "sheets": [
                        {"name": s["name"], "rows": s["row_count"]}
                        for s in result["sheets"]
                    ],
                    "warnings": result["warnings"],
                    "advisories": result["advisories"],
                    "template_support": result["template_support"],
                    "proofreading": result["proofreading"],
                },
                ensure_ascii=False,
            )
        )
        return 0
    except Exception as exc:  # noqa: BLE001
        print(
            json.dumps(
                {"error": str(exc), "errors": getattr(exc, "errors", [])},
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
