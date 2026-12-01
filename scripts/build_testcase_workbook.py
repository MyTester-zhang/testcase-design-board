#!/usr/bin/env python3
"""
Build a standard Excel workbook from the final test case set (v3.3).

Default layout: one precondition row plus one row per step. Columns A..I are
fixed. E marks the row as 前提条件 or 步骤; F carries that row's content.
Expected results and execution states are attached to individual step rows.

The workbook contains exactly one sheet, 测试用例, with one precondition row
plus one row per step. Requirements, TMP links, open questions, and process
records remain internal design inputs for validation and summary statistics.

External template: wide layout with one row per case, only recognized single-row headers and column order are reused.

Pure Python standard library (uses xlsx_writer.py, no openpyxl needed).

  python3 build_testcase_workbook.py --input cases.json --output 测试用例_v3.3.xlsx
  python3 build_testcase_workbook.py --input cases.json --output out.xlsx --template 我的模板.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from design_validation import (
    VALID_UNCOVERED_REASONS,
    DesignValidationError,
    combination_stats,
    first,
    validate_design,
    validate_shape,
)
from proofread import mask_literals, proofread_data
from case_contract import precondition_cell, prepare_titles, validate_export_sheet, title_contract_summary
from coverage_contract import validate_coverage, coverage_summary
from xlsx_writer import col_letter, compute_widths, write_xlsx

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

# 内置默认横向版式：列顺序固定，A=用例编号、B=用例标题……依次往后推
# E 列是行标识，F 列写前提条件块或单一步骤；每步骤单独一行。
HORIZONTAL_HEADER = [
    "用例编号",
    "用例标题",
    "优先级",
    "用例类型",
    "标识",
    "用例内容",
    "预期结果",
    "执行结果",
    "备注",
]
# 执行结果枚举：设计交付默认 NOT RUN，执行后改为 PASS / FAIL / BLOCK
EXEC_RESULTS = ("NOT RUN", "PASS", "FAIL", "BLOCK")
DEFAULT_RESULT = "NOT RUN"
# TMP 页签：Test Main Point 测试重点，先设计 TMP、再由 TMP 派生用例
# 条件桩数和动作桩数仅描述结构；组合覆盖按显式条件域与用例映射核算。
TMP_COLUMNS = [
    "要点编号",
    "测试要点",
    "所属模块",
    "校验方向",
    "设计方法",
    "条件桩数",
    "动作桩数",
    "组合覆盖",
    "未覆盖说明",
    "优先级",
    "关联需求",
    "关联用例",
    "归并说明",
]
# 条件数量只触发执行成本参考，不据此强制化简。
MAX_CONDITION_STUBS = 6
VALID_CASE_TYPES = ("功能用例", "端到端用例")
VALID_DIRECTIONS = ("正向", "负向")
VALID_METHODS = (
    "等价类",
    "边界值",
    "判定表",
    "状态迁移",
    "错误推测",
    "流程法",
    "场景法",
)
# 数量只触发参考提示，不用于判定通过或强制拆并。
MAX_STEPS = 10
# 每条测试要点派生用例数的参考值。
MAX_CASES_PER_TMP = 3
# 预期结果禁用词：只写这些词等于没写，执行人无法判定通过与否
VAGUE_EXPECTED = {
    "正常",
    "正确",
    "无误",
    "符合预期",
    "正常显示",
    "显示正常",
    "功能正常",
    "符合要求",
    "正常使用",
    "可用",
    "成功",
    "ok",
    "OK",
    "正常跳转",
    "表现正常",
}
# 预期结果过短且不含任何可观察信号，视为不可判定
MIN_EXPECTED_CHARS = 4
# 单格文字超过这个长度，在 Excel 里已不可读、不可执行，通常是几件事糊在一起
MAX_CELL_CHARS = 200
# 一步只能有一个预期：预期结果里出现逗号 / 分号 / 句号 / 并列连词，说明这一行
# 塞了多个判定，必须拆成多个步骤，每步只写一个结果
MULTI_EXPECTED = re.compile(r"[，,；;。]|并且|以及|另(?:外|外还)")
# 引号、括号里是界面文案（如「库存不足，请调整数量」），里面的逗号不算并列
QUOTED_TEXT = re.compile(
    r"「[^」]*」|“[^”]*”|\"[^\"]*\"|『[^』]*』|（[^）]*）|\([^)]*\)"
)
# 检查最终测试点段，避免菜单/页面/元素前缀掩盖空泛任务名。
BAD_TITLE_PREFIX = ("测试", "检查", "看一下", "验证一下")

REVIEW_COLUMNS = [
    "意见ID",
    "来源",
    "关联用例",
    "分类",
    "严重度",
    "问题描述",
    "修改建议",
    "状态",
]
REWORK_COLUMNS = ["意见ID", "来源", "处置", "理由", "涉及用例", "改动前", "改动后"]
QUESTION_COLUMNS = ["编号", "疑点", "影响", "建议确认对象"]
# 第 6 页签：需求 → TMP → 用例 的三级追溯，覆盖率一列直接回答甲方「每一条需求测到了吗」
REQ_COLUMNS = [
    "需求编号",
    "需求条目",
    "所属模块",
    "优先级",
    "关联TMP",
    "TMP数",
    "已覆盖TMP",
    "关联用例",
    "用例数",
    "覆盖率",
    "覆盖结论",
    "缺口说明",
]
# 第 7 页签：红队差集——主动列出没测的场景与理由，而不是等评审来问
REDTEAM_COLUMNS = [
    "编号",
    "场景描述",
    "所属模块",
    "未测原因",
    "关联需求",
    "关联TMP",
    "风险等级",
    "判定依据",
    "处置建议",
]
# 未测原因必须落在枚举里：写「时间不够」不算理由，写清是判定表化简、环境不可构造
# 还是需求本身没定义，评审才知道该找谁补
VALID_RISK_LEVELS = ("高", "中", "低")

ALIASES = {
    "测试标题": "用例标题",
    "用例名称": "用例标题",
    "标题": "用例标题",
    "case title": "用例标题",
    "title": "用例标题",
    "case_id": "用例编号",
    "用例id": "用例编号",
    "编号": "用例编号",
    "case no": "用例编号",
    "模块": "所属模块",
    "功能模块": "所属模块",
    "module": "所属模块",
    "级别": "优先级",
    "重要级别": "优先级",
    "priority": "优先级",
    "预置条件": "前提条件",
    "precondition": "前提条件",
    "操作步骤": "测试步骤",
    "步骤": "测试步骤",
    "steps": "测试步骤",
    "用例内容": "测试步骤",
    "内容": "测试步骤",
    "期望结果": "预期结果",
    "预期": "预期结果",
    "expected": "预期结果",
    "结果": "执行结果",
    "测试结论": "执行结果",
    "是否通过": "执行结果",
    "测试结果": "执行结果",
    "执行结论": "执行结果",
    "result": "执行结果",
    "说明": "备注",
    "注释": "备注",
    "comment": "备注",
    "remark": "备注",
    "类型": "用例类型",
    "用例分类": "用例类型",
    "case type": "用例类型",
}


def _norm(name: str) -> str:
    return re.sub(r"[\s_\-]", "", str(name)).strip().lower()


# Lookups use normalized field names, including aliases such as "Case ID".
ALIASES = {_norm(alias): canonical for alias, canonical in ALIASES.items()}


def load_json(path: str):
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def _clean_header(cells) -> list:
    fields = [str(c or "").replace("\ufeff", "").strip() for c in cells]
    if not any(fields) or all(re.fullmatch(r"[-:\s|]*", f) for f in fields):
        return []
    if any(not f for f in fields):
        raise ValueError(
            "模板含空表头或空列，无法无损映射；请明确所需字段，不能静默删除空列"
        )
    return fields


def read_template_header(path: str) -> list:
    """Read the first meaningful row of a template file as the header."""
    ext = os.path.splitext(path)[1].lower()

    if ext in (".csv", ".txt", ".tsv"):
        with open(path, "r", encoding="utf-8-sig") as fh:
            lines = [line for line in fh if line.strip()]
        if not lines:
            raise ValueError(f"模板文件为空: {path}")
        try:
            dialect = csv.Sniffer().sniff("\n".join(lines[:5]), delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        return _clean_header(next(csv.reader([lines[0]], dialect)))

    if ext == ".md":
        with open(path, "r", encoding="utf-8-sig") as fh:
            for line in fh:
                if "|" not in line:
                    continue
                header = _clean_header(
                    [c.strip() for c in line.strip().strip("|").split("|")]
                )
                if header:
                    return header
        raise ValueError(f"Markdown 模板中未找到表头行: {path}")

    if ext == ".xlsx":
        with zipfile.ZipFile(path) as zf:
            shared = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in root.findall(f"{{{MAIN_NS}}}si"):
                    shared.append(
                        "".join(t.text or "" for t in si.iter(f"{{{MAIN_NS}}}t"))
                    )
            sheets = sorted(
                n
                for n in zf.namelist()
                if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)
            )
            if not sheets:
                raise ValueError(f"xlsx 模板中未找到工作表: {path}")
            root = ET.fromstring(zf.read(sheets[0]))
            for row in root.iter(f"{{{MAIN_NS}}}row"):
                cells = []
                for c in row.findall(f"{{{MAIN_NS}}}c"):
                    address = re.match(r"([A-Z]+)", c.get("r", ""))
                    if address:
                        column = 0
                        for letter in address.group(1):
                            column = column * 26 + ord(letter) - ord("A") + 1
                        cells.extend([""] * max(0, column - len(cells) - 1))
                    kind = c.get("t")
                    if kind == "inlineStr":
                        node = c.find(f"{{{MAIN_NS}}}is")
                        value = (
                            "".join(t.text or "" for t in node.iter(f"{{{MAIN_NS}}}t"))
                            if node is not None
                            else ""
                        )
                    else:
                        node = c.find(f"{{{MAIN_NS}}}v")
                        raw = (node.text or "") if node is not None else ""
                        value = (
                            shared[int(raw)] if kind == "s" and raw.isdigit() else raw
                        )
                    cells.append(value)
                header = _clean_header(cells)
                if header:
                    row_number = row.get("r", "1")
                    for merge in root.findall(f".//{{{MAIN_NS}}}mergeCell"):
                        limits = re.findall(r"[A-Z]+(\d+)", merge.get("ref", ""))
                        if len(limits) == 2 and int(limits[0]) <= int(
                            row_number
                        ) <= int(limits[1]):
                            raise ValueError(
                                "模板表头包含合并单元格，当前仅支持简单单行表头；请先确认字段映射"
                            )
                    return header
        raise ValueError(f"xlsx 模板中未找到表头: {path}")

    if ext == ".docx":
        with zipfile.ZipFile(path) as zf:
            root = ET.fromstring(zf.read("word/document.xml"))
            table = root.find(f".//{{{W_NS}}}tbl")
            if table is None:
                raise ValueError(f"docx 模板中未找到表格: {path}")
            first_row = table.find(f"{{{W_NS}}}tr")
            return _clean_header(
                [
                    "".join(t.text or "" for t in tc.iter(f"{{{W_NS}}}t"))
                    for tc in first_row.findall(f"{{{W_NS}}}tc")
                ]
            )

    with open(path, "r", encoding="utf-8-sig") as fh:
        for line in fh:
            if line.strip():
                return _clean_header(re.split(r"[,;\t|]", line.strip()))
    raise ValueError(f"模板文件为空: {path}")


def count_expectations(text: str) -> int:
    """数一条预期结果里塞了几个判定。

    先把引号 / 括号里的界面文案换成占位符（「库存不足，请调整数量」里的逗号
    不是并列），再按逗号、分号、句号和并列连词分句；每个非空分句算一个预期。
    """
    clean = QUOTED_TEXT.sub("X", mask_literals(str(text or ""), scan_values=False))
    parts = [p.strip(" 　") for p in MULTI_EXPECTED.split(clean)]
    return len([p for p in parts if len(p) >= 2])


def split_ids(value) -> list:
    """Split 'TMP-001、TMP-003' / list into a deduped id list."""
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value]
    else:
        items = re.split(r"[、,，;；/\s]+", str(value or ""))
    out = []
    for item in items:
        text = item.strip()
        if text and text not in out:
            out.append(text)
    return out


def normalize_case(raw: dict) -> dict:
    """Normalize a validated schema-v1 case; no legacy text parsing."""

    def val(*keys):
        for key in keys:
            if key in raw and raw[key] not in (None, ""):
                value = raw[key]
                # list / dict 是结构化字段（steps、preconditions 等），有自己的解析分支；
                # 在这里 str() 会把 Python 字面量当正文写进单元格
                if isinstance(value, (list, tuple, dict, bool)):
                    continue
                return str(value).replace("\r\n", "\n").replace("\r", "\n").strip()
        return ""

    case_id = val("用例编号", "case_id", "Case ID")
    title = val("用例标题", "测试标题", "title")
    module = val("所属模块", "模块", "module")
    priority = val("优先级", "priority")
    case_type = val("用例类型", "类型", "case_type") or "功能用例"

    preconditions = [p.strip() for p in raw["preconditions"]]
    normalized_steps = []
    for item in raw["steps"]:
        result = str(item.get("result", "") or item.get("执行结果", "")).strip().upper()
        normalized_steps.append(
            {
                "step": item["step"].strip(),
                "expected": item["expected"].strip(),
                "result": result if result in EXEC_RESULTS else DEFAULT_RESULT,
                "_result_raw": result,
            }
        )

    return {
        "id": case_id,
        "title": title,
        "module": module,
        "priority": priority,
        "case_type": case_type,
        "preconditions": preconditions,
        "steps": normalized_steps,
        "result": val("执行结果", "测试结果", "result").upper(),
        "remark": val("备注", "remark", "comment"),
        "polarity": val("_polarity", "校验方向"),
        "testpoints": split_ids(
            first(raw, "_testpoints", "_testpoint", "关联测试点", default="")
        ),
        "_requirement_id": val("_requirement_id", "关联需求ID"),
        "order_requirement_id": val("_order_requirement_id"),
        "raw": raw,
    }


def _int_or_none(value):
    """把「4」/「4 个」/4 解析成 4；空值与无法解析返回 None（表示未填写）。"""
    if value in (None, ""):
        return None
    match = re.search(r"\d+", str(value))
    return int(match.group()) if match else None


def normalize_tmp(raw: dict) -> dict:
    """Convert one TMP (Test Main Point) record into a canonical dict."""

    def val(*keys):
        for key in keys:
            if key in raw and raw[key] not in (None, ""):
                value = raw[key]
                # list / dict 是结构化字段（steps、preconditions 等），有自己的解析分支；
                # 在这里 str() 会把 Python 字面量当正文写进单元格
                if isinstance(value, (list, tuple, dict, bool)):
                    continue
                return str(value).strip()
        return ""

    return {
        "id": val("要点编号", "id", "tmp_id", "编号"),
        "point": val("测试要点", "point", "title", "要点"),
        "module": val("所属模块", "module", "模块"),
        "direction": val("校验方向", "direction", "方向"),
        "method": val("设计方法", "method", "方法"),
        "priority": val("优先级", "priority"),
        "requirement_id": "、".join(
            split_ids(
                first(raw, "关联需求", "requirement_id", "关联需求ID", default="")
            )
        ),
        # 判定表结构信息；组合总数由实际条件域和约束决定。
        "condition_stubs": _int_or_none(val("条件桩数", "condition_stubs", "条件数")),
        "action_stubs": _int_or_none(val("动作桩数", "action_stubs", "动作数")),
        "covered_combos": _int_or_none(
            val("已覆盖组合", "covered_combos", "组合覆盖数")
        ),
        "uncovered_note": val("未覆盖说明", "uncovered_note", "未覆盖理由"),
        "case_ids": split_ids(raw.get("case_ids") or raw.get("关联用例") or ""),
        "merge_note": val("归并说明", "merge_note", "说明"),
        "design_status": val("设计状态", "design_status") or "已设计",
        "question_ids": split_ids(raw.get("关联疑点") or raw.get("question_ids") or ""),
        "combination_model": first(raw, "组合模型", "combination_model"),
        "_explicit_case_links": any(k in raw for k in ("关联用例", "case_ids")),
    }


def is_pending(record: dict) -> bool:
    return record.get("design_status") == "待确认"


def pending_questions(record: dict, data: dict) -> list:
    """Only actual, nonempty questions can account for unresolved design items."""
    known = {
        str(q.get("id") or q.get("编号") or ""): q
        for q in (data.get("open_questions") or [])
        if isinstance(q, dict)
    }
    return [
        qid
        for qid in record.get("question_ids", [])
        if qid in known
        and str(known[qid].get("question") or known[qid].get("疑点") or "").strip()
    ]


def has_design_case(tmp: dict) -> bool:
    return bool(tmp.get("design_case_ids", tmp.get("case_ids"))) and not is_pending(tmp)


def has_pending_inputs(data: dict) -> bool:
    return any(
        is_pending({"design_status": raw.get("设计状态") or raw.get("design_status")})
        and pending_questions(
            {
                "question_ids": split_ids(
                    raw.get("关联疑点") or raw.get("question_ids") or ""
                )
            },
            data,
        )
        for key in ("requirements", "tmps")
        for raw in (data.get(key) or [])
        if isinstance(raw, dict)
    )


def combo_stats(tmp: dict) -> tuple:
    """Return total/covered/display; None means evidence is insufficient."""
    return tmp.get("_combo_stats") or combination_stats(tmp)


def combination_coverage(tmps: list) -> dict:
    known = unknown = pending = total = covered = 0
    for tmp in tmps:
        n, count, text = combo_stats(tmp)
        applicable = (
            tmp.get("combination_model") is not None
            or tmp.get("condition_stubs") is not None
            or "判定表" in (tmp.get("method") or "")
        )
        if text == "待确认" and applicable:
            pending += 1
        elif n is None:
            unknown += 1
        elif n:
            known += 1
            total += n
            covered += count
    return {
        "tmps": known,
        "unknown_tmps": unknown,
        "pending_tmps": pending,
        "total": total,
        "covered": covered,
        "rate": round(covered * 100 / total, 1)
        if total and not unknown and not pending
        else None,
        "known_rate": round(covered * 100 / total, 1) if total else None,
        "scope": "仅按显式条件域、排除依据及有效用例映射核算；已核算子集不代表整体",
    }


def collect_tmps(data: dict, cases: list) -> list:
    """Normalize the explicit TMP manifest; only derive omitted reverse case links."""
    tmps = [normalize_tmp(t) for t in data["tmps"]]
    case_ids = {c["id"] for c in cases}
    for tmp in tmps:
        if not tmp["_explicit_case_links"]:
            tmp["case_ids"] = [
                c["id"] for c in cases if tmp["id"] and tmp["id"] in c["testpoints"]
            ]
        tmp["design_case_ids"] = [cid for cid in tmp["case_ids"] if cid in case_ids]
    return tmps


def self_check(cases: list, data: dict, tmps: list | None = None) -> list:
    warnings = []
    tmps = collect_tmps(data, cases) if tmps is None else tmps
    ids = [c["id"] for c in cases]
    source_ordered = (data.get("meta") or {}).get("source_order_contract") == 1
    if not source_ordered:
        # Legacy datasets retain input-order checks. Source-ordered new designs
        # may place a later-numbered revision beside its original PRD section.
        offbeat = [
            (i, c["id"]) for i, c in enumerate(cases, start=1)
            if c["id"] != f"TC-{i:03d}"
        ]
        if offbeat and len(offbeat) < len(cases):
            first = offbeat[0]
            rest = "、".join(f"{cid or '空'}→TC-{i:03d}" for i, cid in offbeat[1:4])
            tail = ("，其余 " + rest + ("…" if len(offbeat) > 4 else "")) if rest else ""
            warnings.append(
                f"用例编号不连续：共 {len(offbeat)} 处与顺序不符，首个在第 {first[0]} 条"
                f"（{first[1] or '空'}，应为 TC-{first[0]:03d}）{tail}。编号应全局连续，逐条递增"
            )
        elif offbeat:
            warnings.append(
                "用例编号全部与顺序不符：当前编号与排列顺序不一致，请整体重排为 TC-001 起连续递增"
            )
    if len(set(ids)) != len(ids):
        dup = sorted({i for i in ids if ids.count(i) > 1 and i})
        warnings.append("用例编号存在重复: " + "、".join(dup[:10]))

    # 标题重复：复制的用例是评审必挑项
    seen_title: dict = {}
    for case in cases:
        title = case["title"]
        if not title:
            continue
        seen_title.setdefault(title, []).append(case["id"] or "未编号")
    for title, owners in seen_title.items():
        if len(owners) > 1:
            warnings.append(
                f"用例标题重复：{title}（{('、'.join(owners[:5]))}），确认是否为复制未改"
            )

    for case in cases:
        label = case["id"] or "未编号用例"
        # 必填项为空：空标题 / 空模块出稿会留下无法辨认的行
        if not case["title"]:
            warnings.append(f"{label} 用例标题为空")
        elif case.get("testpoint", case["title"]).startswith(BAD_TITLE_PREFIX):
            warnings.append(
                f"{label} 标题以任务名开头（{case['title'][:12]}…），"
                f"最终测试点段应包含具体条件或验证目标，不能由定位前缀掩盖空泛描述"
            )
        if not case["module"]:
            warnings.append(f"{label} 所属模块为空（无法归类，也无法按模块筛选）")
        if not case["priority"]:
            warnings.append(f"{label} 优先级为空")
        if re.search(r"[/＞>\\]", case["module"]):
            warnings.append(
                f"{label} 所属模块带分级符号（应为一级模块）: {case['module']}"
            )
        if not case["steps"]:
            warnings.append(f"{label} 没有任何步骤（steps 为空或缺少 step / expected）")
        for k, item in enumerate(case["steps"], start=1):
            expected = item["expected"]
            if re.fullmatch(r"(?:操作一下|操作|处理一下|执行操作)[。.!！]?", item["step"]):
                warnings.append(f"{label} 第 {k} 步动作空泛：写具体动作、对象及必要数据；动词不采用封闭白名单")
            # 单格超过 200 字在 Excel 里既难读也难执行，通常是几件事糊在一起
            if len(item["step"]) > MAX_CELL_CHARS:
                warnings.append(
                    f"{label} 第 {k} 步动作 {len(item['step'])} 字，超过 {MAX_CELL_CHARS} 字："
                    f"应拆成几个动作，或把数据准备挪到前提条件"
                )
            if not expected:
                warnings.append(f"{label} 第 {k} 行步骤缺少预期结果")
            else:
                # 一步一判：一个步骤只能对应一个预期，多个判定必须拆成多个步骤
                judged = count_expectations(expected)
                if judged >= 2:
                    warnings.append(
                        f"{label} 第 {k} 步的预期结果含 {judged} 个预期"
                        f"（「{expected[:26]}{'…' if len(expected) > 26 else ''}」）："
                        f"一步只能判一个结果，应拆成 {judged} 个步骤，每步只留一个判定"
                    )
                bare = re.sub(r"[\s。，,.!！?？]", "", expected)
                vague_word = any(
                    w in bare
                    for w in ("正常", "正确", "无误", "符合", "成功", "可用", "友好")
                )
                if (
                    bare in VAGUE_EXPECTED
                    or bare.lower() in VAGUE_EXPECTED
                    or (vague_word and len(bare) <= 6)
                ):
                    warnings.append(
                        f"{label} 第 {k} 行预期结果不可判定（「{expected}」）："
                        f"要写清看哪里、看到什么值或什么状态"
                    )
                elif len(bare) < MIN_EXPECTED_CHARS:
                    warnings.append(
                        f"{label} 第 {k} 行预期结果过短（「{expected}」），无法判定通过与否"
                    )
        # 执行结果：非法值已在归一化时回落 NOT RUN，但必须明确告知，不能静默吞掉
        bad_results = []
        for k, item in enumerate(case["steps"], start=1):
            bad = (item.get("_result_raw") or "").strip()
            if bad and bad not in EXEC_RESULTS:
                bad_results.append(f"第 {k} 步「{bad}」")
        if bad_results:
            more = f" 等 {len(bad_results)} 处" if len(bad_results) > 3 else ""
            warnings.append(
                f"{label} 执行结果非法: {'、'.join(bad_results[:3])}{more}"
                f"（只能是 {' / '.join(EXEC_RESULTS)}），已按 {DEFAULT_RESULT} 落表"
            )
        if case["result"] and case["result"] not in EXEC_RESULTS:
            warnings.append(
                f"{label} 执行结果非法: {case['result']}（只能是 {' / '.join(EXEC_RESULTS)}）"
            )
        if case["remark"]:
            warnings.append(f"{label} 备注非空（设计阶段应留空，供执行后贴截图）")
        if case["case_type"] not in VALID_CASE_TYPES:
            warnings.append(f"{label} 用例类型非法: {case['case_type']}")
        # 正向用例一条只覆盖一个测试点；负向用例才允许聚合多个测试点
        if case["polarity"] == "正向" and len(case["testpoints"]) > 1:
            warnings.append(
                f"{label} 正向用例关联了 {len(case['testpoints'])} 个测试点"
                f"（{'、'.join(case['testpoints'])}），正向必须一用例一测试点，应拆分"
            )
        if case["polarity"] and case["polarity"] not in VALID_DIRECTIONS:
            warnings.append(f"{label} 校验方向非法: {case['polarity']}")

    e2e_positions = [i for i, c in enumerate(cases) if c["case_type"] == "端到端用例"]
    if e2e_positions and not source_ordered:
        first = e2e_positions[0]
        late_functional = [
            c["id"] for c in cases[first:] if c["case_type"] == "功能用例"
        ]
        if late_functional:
            warnings.append(
                "端到端用例之后仍出现功能用例（设计顺序错误）: "
                + ", ".join(late_functional[:5])
            )

    # --- TMP 双向追溯 ---
    if tmps:
        valid_ids = set(ids)
        tmp_ids = [t["id"] for t in tmps if t["id"]]
        if len(tmp_ids) != len(set(tmp_ids)):
            warnings.append("测试要点编号存在重复")
        linked = set()
        for i, tmp in enumerate(tmps, start=1):
            label = tmp["id"] or f"第 {i} 条测试要点"
            if not tmp["point"]:
                warnings.append(f"{label} 缺少测试要点描述")
            elif len(re.sub(r"[\s。，,.!！?？]", "", tmp["point"])) < 10:
                warnings.append(
                    f"{label} 测试要点过短（「{tmp['point']}」）：要点要写成一个可判定的验证结论，"
                    f"写模块名或「XX 功能」太粗，无法据以派生用例"
                )
            if is_pending(tmp):
                if not pending_questions(tmp, data):
                    warnings.append(f"{label} 待确认但未关联有效疑点")
                if tmp["case_ids"]:
                    warnings.append(
                        f"{label} 待确认却关联用例，不计为已设计；请核对规则是否已明确"
                    )
            elif not tmp["case_ids"]:
                warnings.append(f"{label} 未派生任何用例（测试要点无承接）")
            if tmp.get("design_status") not in (None, "已设计", "待确认"):
                warnings.append(f"{label} 设计状态非法，只支持已设计或待确认")
            missing = [cid for cid in tmp["case_ids"] if cid not in valid_ids]
            if missing:
                warnings.append(f"{label} 关联了不存在的用例: " + "、".join(missing))
            linked.update(tmp["case_ids"])
            if tmp["direction"] and tmp["direction"] not in VALID_DIRECTIONS:
                warnings.append(f"{label} 校验方向非法: {tmp['direction']}")
            if tmp["method"] and not any(m in tmp["method"] for m in VALID_METHODS):
                warnings.append(f"{label} 设计方法不在枚举内: {tmp['method']}")
        orphan_cases = [c["id"] for c in cases if c["id"] and c["id"] not in linked]
        if orphan_cases:
            warnings.append("未关联任何测试要点的用例: " + "、".join(orphan_cases[:10]))
        empty_dir = [
            t["id"] or "未编号"
            for t in tmps
            if not t["direction"] and not is_pending(t)
        ]
        if empty_dir:
            warnings.append("缺少校验方向的测试要点: " + "、".join(empty_dir[:10]))
        # 用例侧与 TMP 侧必须一致：两边声明的关联关系不能只写一边
        known_tmp = {t["id"] for t in tmps if t["id"]}
        for case in cases:
            label = case["id"] or "未编号用例"
            if case["testpoints"]:
                unknown = [tp for tp in case["testpoints"] if tp not in known_tmp]
                if unknown:
                    warnings.append(
                        f"{label} 关联了不存在的测试要点: " + "、".join(unknown)
                    )
            elif case["id"] in linked:
                warnings.append(
                    f"{label} 自身未挂测试要点，但 TMP 页签声明它承接了要点，两侧不一致"
                )
    elif cases or not has_pending_inputs(data):
        warnings.append(
            "没有测试要点（TMP）数据：本次只输出用例表，无法核对 TMP 覆盖与归并"
        )

    # --- 组合覆盖：只认可显式域和实际映射，未知如实列出 ---
    combo_gaps = []  # [(TMP 编号, 未覆盖组合数)]
    for i, tmp in enumerate(tmps or [], start=1):
        if is_pending(tmp):
            continue
        label = tmp["id"] or f"第 {i} 条测试要点"
        total, covered, _ = combo_stats(tmp)
        if total is None:
            warnings.append(
                f"{label} 组合覆盖未核算：须提供条件域、排除依据与用例组合映射；不按用例数估算"
            )
            continue
        if covered < total:
            combo_gaps.append((tmp["id"], total - covered))
            if not tmp["uncovered_note"]:
                warnings.append(
                    f"{label} 组合覆盖 {covered}/{total}，未覆盖的 {total - covered} 种未写理由："
                    f"评审一定会问「这 {total - covered} 种为什么不需要」"
                )

    # --- 需求追溯：每条需求都要有 TMP，或者有红队差集里的不测理由 ---
    reqs = collect_requirements(data, tmps, cases)
    req_gaps = [r["id"] for r in reqs if not r["tmp_ids"]]
    accounted_pending = {
        r["id"] for r in reqs if is_pending(r) and pending_questions(r, data)
    }
    for req in reqs:
        if is_pending(req) and not pending_questions(req, data):
            warnings.append(f"{req['id']} 待确认但未关联有效疑点")
        if req.get("design_status") not in (None, "已设计", "待确认"):
            warnings.append(f"{req['id']} 设计状态非法，只支持已设计或待确认")
    redteam = [
        normalize_redteam(r)
        for r in (data.get("red_team") or [])
        if isinstance(r, dict)
    ]
    redteam = [r for r in redteam if r["scenario"] or r["id"]]
    rt_req = {r["requirement_id"] for r in redteam if r["requirement_id"]}
    rt_tmp = {r["tmp_id"] for r in redteam if r["tmp_id"]}
    if reqs:
        stats = requirement_coverage(reqs, tmps)
        silent = [
            rid
            for rid in req_gaps
            if rid not in rt_req and rid not in accounted_pending
        ]
        if silent:
            warnings.append(
                "未派生任何 TMP 的需求: "
                + "、".join(silent[:10])
                + f"（共 {len(silent)} 条，需求追溯承接率 {stats['requirement_rate']:g}%）："
                f"要么补 TMP，要么在红队差集里写明为什么不测"
            )

    # --- 红队差集：缺口要么被测，要么被解释，不能既不测也不说 ---
    if redteam:
        rt_ids = [r["id"] for r in redteam if r["id"]]
        if len(rt_ids) != len(set(rt_ids)):
            warnings.append("红队差集编号存在重复")
        known_req = {r["id"] for r in reqs}
        known_tmp = {t["id"] for t in tmps or []}
        for i, item in enumerate(redteam, start=1):
            label = item["id"] or f"第 {i} 条红队条目"
            if not item["scenario"]:
                warnings.append(f"{label} 缺少场景描述")
            if not item["rationale"]:
                warnings.append(
                    f"{label} 缺少判定依据：只写「不测」不说为什么，等于没交代"
                )
            if item["reason"] and item["reason"] not in VALID_UNCOVERED_REASONS:
                warnings.append(
                    f"{label} 未测原因不在枚举内: {item['reason']}"
                    f"（只能是 {' / '.join(VALID_UNCOVERED_REASONS)}）"
                )
            if item["risk"] and item["risk"] not in VALID_RISK_LEVELS:
                warnings.append(
                    f"{label} 风险等级非法: {item['risk']}（只能是 高 / 中 / 低）"
                )
            if (
                item["requirement_id"]
                and known_req
                and item["requirement_id"] not in known_req
            ):
                warnings.append(f"{label} 关联了不存在的需求: {item['requirement_id']}")
            if item["tmp_id"] and known_tmp and item["tmp_id"] not in known_tmp:
                warnings.append(f"{label} 关联了不存在的测试要点: {item['tmp_id']}")

        # 已有红队差集却漏了某些缺口 —— 比完全没有更危险，会显得「已经查过了」
        missed = [
            rid
            for rid in req_gaps
            if rid not in rt_req and rid not in accounted_pending
        ]
        missed += [f"{tid} 的 {n} 种组合" for tid, n in combo_gaps if tid not in rt_tmp]
        if missed:
            warnings.append("未覆盖项未在红队差集交代: " + "、".join(missed[:8]))
    elif set(req_gaps) - accounted_pending or combo_gaps:
        warnings.append(
            f"存在 {len(req_gaps)} 条未覆盖需求、{len(combo_gaps)} 个未覆盖组合，"
            f"但红队差集为空：交付必须主动列出没测的场景与理由，"
            f"而不是等评审一条条问「这个测了吗」"
        )

    reviews = data.get("reviews") or []
    rework = data.get("rework") or []
    if reviews and rework:
        missing = sorted(
            {str(r.get("id", "")) for r in reviews}
            - {str(w.get("id", "")) for w in rework}
        )
        if missing:
            warnings.append("未闭环的评审意见 ID: " + ", ".join(missing[:10]))
    return warnings


def validate_source_order(data: dict, cases: list, tmps: list) -> None:
    """Check contiguous functional modules, source positions, and an E2E tail."""
    marker = (data.get("meta") or {}).get("source_order_contract")
    if marker is None:
        return  # Historical schema-v1 files keep their existing input order.
    errors = []

    def fail(code, location, message):
        errors.append({"severity": "error", "code": code,
                       "location": location, "message": message})

    if type(marker) is not int or marker != 1:
        fail("source_order_contract", "meta.source_order_contract",
             "新设计的来源章节排序契约只能是整数 1")
        raise DesignValidationError(errors)

    revision_marker = (data.get("meta") or {}).get("source_order_revision", 0)
    if type(revision_marker) is not int or revision_marker not in (0, 1):
        fail("source_order_revision", "meta.source_order_revision",
             "修订标记只能省略、设为 0 或整数 1")
    case_numbers = [int(case["id"][3:]) for case in cases
                    if re.fullmatch(r"TC-\d{3,}", case["id"])]
    expected_numbers = list(range(1, len(cases) + 1))
    if revision_marker != 1 and case_numbers != expected_numbers:
        fail("source_order_case_ids", "cases.用例编号",
             "新设计须先按模块分组及组内章节排序，再按行从 TC-001 连续编号，并同步更新 TMP/组合映射")

    requirements = data.get("requirements", [])
    positions = {}
    requirement_modules = {}
    module_positions = {}
    for index, raw in enumerate(requirements, 1):
        rid = str(first(raw, "需求编号", "id", "requirement_id", "REQ", default="")).strip()
        chapter = raw.get("章节顺序")
        item = raw.get("条目顺序")
        heading = str(raw.get("来源章节", "")).strip()
        loc = f"requirements[{index}] ({rid or '未编号'})"
        if not rid:
            fail("source_order_requirement", loc, "缺少需求编号，无法建立来源章节顺序")
        if type(chapter) is not int or chapter < 1:
            fail("source_order_requirement", loc + ".章节顺序", "必须是需求文档中的正整数章节位置")
        if type(item) is not int or item < 1:
            fail("source_order_requirement", loc + ".条目顺序", "必须是章节内的正整数条目位置")
        if not heading:
            fail("source_order_requirement", loc + ".来源章节", "必须记录需求文档原有章节标题或路径")
        if rid and type(chapter) is int and chapter > 0 and type(item) is int and item > 0:
            positions[rid] = (chapter, item, index)
            module = str(first(raw, "所属模块", "module", "模块", default="")).strip()
            requirement_modules[rid] = module
            if module:
                module_positions[module] = min(module_positions.get(module, positions[rid]),
                                               positions[rid])

    tmp_by_id = {tmp["id"]: tmp for tmp in tmps}
    sortable = []
    for index, case in enumerate(cases):
        label = case["id"] or f"第 {index + 1} 条用例"
        if not re.fullmatch(r"TC-\d{3,}", case["id"]):
            fail("source_order_case", label + ".用例编号",
                 "新排序契约中的用例编号须符合 TC-001 格式")
        anchor = case.get("order_requirement_id", "")
        if not anchor:
            fail("source_order_case", label + "._order_requirement_id",
                 "每条新用例须指定其主要对应需求，用于按原文位置排序")
            continue
        if anchor not in positions:
            fail("source_order_case", label + "._order_requirement_id",
                 f"排序锚点 {anchor} 不在需求清单中")
            continue
        linked_requirements = set()
        for tid in case["testpoints"]:
            tmp = tmp_by_id.get(tid)
            if tmp:
                linked_requirements.update(split_ids(tmp["requirement_id"]))
        if anchor not in linked_requirements:
            fail("source_order_case", label + "._order_requirement_id",
                 f"排序锚点 {anchor} 未由该用例关联的 TMP → 需求追溯承接")
            continue
        if (case["case_type"] == "功能用例"
                and requirement_modules.get(anchor) != case["module"]):
            fail("source_order_case", label + "._order_requirement_id",
                 f"功能用例锚点 {anchor} 不属于模块 {case['module']}；功能用例须锚定本模块的来源需求")
            continue
        # Group functional cases into one contiguous block per declared module.
        # Module order follows the first source requirement for that module;
        # chapter/item position sorts cases inside each module. Cross-module
        # journeys form a separate E2E block after all functional modules.
        if case["case_type"] == "功能用例":
            if case["module"] not in module_positions:
                fail("source_order_case", label + ".所属模块",
                     f"功能模块 {case['module']} 未映射到需求清单模块，无法形成连续模块分组")
                continue
            key = (0, *module_positions[case["module"]], *positions[anchor], index)
        else:
            if case["module"] != "端到端流程":
                fail("source_order_case", label + ".所属模块",
                     "端到端用例所属模块须为“端到端流程”，不能混入功能模块组")
                continue
            key = (1, 0, 0, 0, *positions[anchor], index)
        sortable.append((key, index))

    expected = [index for _, index in sorted(sortable)]
    actual = [index for _, index in sortable]
    if len(expected) == len(actual) and actual != expected:
        first_mismatch = next(i for i, (a, b) in enumerate(zip(actual, expected)) if a != b)
        current = cases[actual[first_mismatch]]
        should_be = cases[expected[first_mismatch]]
        fail("source_order", current["id"],
             f"用例排列偏离模块分组顺序；此处应先出现 {should_be['id']} "
             f"（模块 {should_be['module']}，锚点 {should_be.get('order_requirement_id')}），再出现 {current['id']} "
             f"（模块 {current['module']}，锚点 {current.get('order_requirement_id')}）")
    if errors:
        raise DesignValidationError(errors)


def source_order_summary(data: dict) -> dict:
    if (data.get("meta") or {}).get("source_order_contract") == 1:
        return {
            "mode": "module_grouped_source_order",
            "sort_key": "功能用例按所属模块连续分组（模块首个来源需求顺序）→ 模块内章节/条目顺序 → 全部端到端用例",
            "revision": (data.get("meta") or {}).get("source_order_revision") == 1,
            "legacy_ids": "修订时保留已有编号；章节排序不要求编号与行位置一致",
        }
    return {
        "mode": "legacy_input_order",
        "notice": "未启用需求章节顺序契约；沿用 cases 数组顺序",
    }


def quantity_advisories(cases: list, data: dict, tmps: list) -> list:
    """数量参考信号，不要求通过增删、拆并或降级消除提示。"""
    notes = []
    for case in cases:
        if len(case["steps"]) > MAX_STEPS:
            notes.append(
                f"{case['id']} 有 {len(case['steps'])} 步，超过参考值 10；按独立场景与状态依赖自检，可保留完整长链路"
            )
    for tmp in tmps:
        if len(tmp["case_ids"]) > MAX_CASES_PER_TMP:
            notes.append(
                f"{tmp['id']} 派生 {len(tmp['case_ids'])} 条用例；按实际场景检查重复，不因超过参考值 3 强制归并"
            )
        if (tmp.get("condition_stubs") or 0) > MAX_CONDITION_STUBS:
            notes.append(
                f"{tmp['id']} 条件桩数超过参考值 6；评估组合执行成本，不强行合并独立条件"
            )
    if cases:
        p0 = sum(c["priority"] == "P0" for c in cases)
        if p0 / len(cases) > 0.30:
            notes.append(
                f"P0 占比 {p0 / len(cases):.0%}（{p0}/{len(cases)}），超过参考值 30%；按真实风险核对，不为占比降低优先级"
            )
    pages = (data.get("meta") or {}).get("requirement_pages")
    try:
        density = len(cases) / float(pages) if float(pages or 0) > 0 else None
    except (ValueError, TypeError):
        density = None
    if density is not None and (density < 10 or density > 25):
        notes.append(
            f"用例密度 {density:.1f} 条/页，历史参考 10–25；按功能复杂度自检，不自动增删用例"
        )
    total = len([t for t in tmps if t["id"]])
    if total and not 1.2 <= len(cases) / total <= 3.0:
        notes.append(
            f"用例/TMP 数量比 {len(cases) / total:.2f}；历史参考 1.2–3.0 不作门槛，按有效关联和真实复杂度判断"
        )
    return notes


def build_tmp_sheet(tmps: list) -> dict:
    """TMP 页签：一行一条测试要点，反查它被哪些用例承接，并给出组合覆盖。

    「组合覆盖 12/16（75%）」表示模型有 16 个有效组合，12 个已关联用例；
    剩下 4 种为什么不需要测，写在「未覆盖说明」里——评审一定会问这一句，
    与其被问，不如先把答案放在同一行。
    """
    rows = []
    for t in tmps:
        _, _, combo_text = combo_stats(t)
        rows.append(
            [
                t["id"],
                t["point"],
                t["module"],
                t["direction"],
                t["method"],
                "" if t["condition_stubs"] is None else t["condition_stubs"],
                "" if t["action_stubs"] is None else t["action_stubs"],
                combo_text,
                t["uncovered_note"],
                t["priority"],
                t["requirement_id"],
                "、".join(t["case_ids"]),
                (
                    "待确认（" + "、".join(t.get("question_ids", [])) + "）；"
                    if is_pending(t)
                    else ""
                )
                + t["merge_note"],
            ]
        )
    validations = [
        {"col": TMP_COLUMNS.index("校验方向") + 1, "values": list(VALID_DIRECTIONS)},
        {"col": TMP_COLUMNS.index("优先级") + 1, "values": ["P0", "P1", "P2", "P3"]},
    ]
    return {
        "name": "TMP测试要点",
        "columns": TMP_COLUMNS,
        "rows": rows,
        "validations": validations,
    }


def collect_requirements(data: dict, tmps: list, cases: list) -> list:
    """Use explicit requirement records; derive only reverse links, never new rows."""
    declared = data["requirements"]
    reqs = []
    for raw in declared:

        def val(*keys, record=raw):
            for key in keys:
                if key in record and record[key] not in (None, ""):
                    value = record[key]
                    if isinstance(value, (list, tuple, dict, bool)):
                        continue
                    return str(value).strip()
            return ""

        req_id = val("需求编号", "id", "requirement_id", "REQ")
        reqs.append(
            {
                "id": req_id,
                "title": val("需求条目", "title", "requirement", "描述"),
                "module": val("所属模块", "module", "模块"),
                "priority": val("优先级", "priority"),
                "source": val("需求来源", "source", "来源"),
                "declared": True,
                "tmp_ids": split_ids(raw.get("关联TMP") or raw.get("tmp_ids") or ""),
                "case_ids": [],
                "design_status": val("设计状态", "design_status") or "已设计",
                "question_ids": split_ids(
                    raw.get("关联疑点") or raw.get("question_ids") or ""
                ),
                "_explicit_tmp_links": any(k in raw for k in ("关联TMP", "tmp_ids")),
            }
        )

    for req in reqs:
        if req["tmp_ids"] or req.get("_explicit_tmp_links"):
            continue
        for tmp in tmps:
            if req["id"] in split_ids(tmp["requirement_id"]):
                req["tmp_ids"].append(tmp["id"])
    by_id = {t["id"]: t for t in tmps}
    for req in reqs:
        for tmp_id in req["tmp_ids"]:
            tmp = by_id.get(tmp_id)
            if tmp:
                for cid in (
                    tmp.get("design_case_ids", tmp["case_ids"])
                    if not is_pending(tmp) and not is_pending(req)
                    else []
                ):
                    if cid not in req["case_ids"]:
                        req["case_ids"].append(cid)
    return reqs


def requirement_coverage(reqs: list, tmps: list) -> dict:
    """设计关联统计，不表示测试执行、通过或业务规则完整性。旧键保留兼容。"""
    by_id = {t["id"]: t for t in tmps if t["id"]}
    full = partial = missing = pending = 0
    for req in reqs:
        ids = req["tmp_ids"]
        count = (
            sum(has_design_case(by_id.get(i, {})) for i in ids)
            if not is_pending(req)
            else 0
        )
        if is_pending(req) or any(is_pending(by_id.get(i, {})) for i in ids):
            pending += 1
        if ids and count == len(ids):
            full += 1
        elif count:
            partial += 1
        else:
            missing += 1
    total = len(by_id)
    covered = sum(has_design_case(t) for t in by_id.values())
    return {
        "requirements": len(reqs),
        "full": full,
        "partial": partial,
        "missing": missing,
        "pending_requirements": pending,
        "pending_tmps": sum(is_pending(t) for t in by_id.values()),
        "tmps": total,
        "covered_tmps": covered,
        "rate": round(covered * 100 / total, 1) if total else 0.0,
        "requirement_rate": round((full + partial) * 100 / len(reqs), 1)
        if reqs
        else 0.0,
        "metric_labels": {
            "rate": "TMP 用例设计覆盖率",
            "requirement_rate": "需求追溯承接率",
        },
        "scope": "仅统计设计关联；部分设计也计需求承接，待确认保留在分母；不代表测试执行或通过",
    }


def build_requirement_sheet(reqs: list, tmps: list, cases: list, redteam: list) -> dict:
    """第 6 页签：需求 → TMP → 用例 三级追溯 + 每需求追溯承接率。

    末行是一条「合计」，通过 autofilter ref 把它排除在筛选区外，
    这样筛选某个模块时合计行不会被筛掉或被当成一条需求。
    """
    by_id = {t["id"]: t for t in tmps}
    rt_reqs = {r["requirement_id"] for r in redteam}
    rows = []
    for req in reqs:
        tmp_total = len(req["tmp_ids"])
        uncovered_tmps = [
            i
            for i in req["tmp_ids"]
            if is_pending(req) or not has_design_case(by_id.get(i, {}))
        ]
        tmp_covered = tmp_total - len(uncovered_tmps)
        if not tmp_total:
            rate_text, verdict = "0%", "未设计"
            gap = "需求未派生任何 TMP"
            if req["id"] in rt_reqs:
                gap += "（不测理由见红队差集）"
        elif not uncovered_tmps:
            rate_text, verdict, gap = "100%", "已明确 TMP 均有设计", ""
        else:
            rate_text = f"{round(tmp_covered * 100 / tmp_total)}%"
            verdict = "部分设计" if tmp_covered else "未设计"
            gap = f"{'、'.join(uncovered_tmps)} 未派生用例"
        if is_pending(req):
            rate_text, verdict = "0%", "待确认（未设计）"
            gap = "规则待确认，关联疑点：" + "、".join(req.get("question_ids", []))
        elif any(is_pending(by_id.get(i, {})) for i in req["tmp_ids"]):
            verdict = "部分设计（含待确认）" if tmp_covered else "待确认（未设计）"
            gap += "；待确认疑点：" + "、".join(
                dict.fromkeys(
                    q
                    for i in req["tmp_ids"]
                    for q in by_id.get(i, {}).get("question_ids", [])
                )
            )
        rows.append(
            [
                req["id"],
                req["title"],
                req["module"],
                req["priority"],
                "、".join(req["tmp_ids"]),
                tmp_total or "",
                tmp_covered or "",
                "、".join(req["case_ids"]),
                len(req["case_ids"]) or "",
                rate_text,
                verdict,
                gap,
            ]
        )

    stats = requirement_coverage(reqs, tmps)
    total_tmps = len([t for t in tmps if t["id"]])
    rows.append([])
    rows.append(
        [
            "合计",
            f"共 {stats['requirements']} 条需求 / {total_tmps} 条 TMP / {len(cases)} 条用例",
            "",
            "",
            "",
            stats["tmps"],
            stats["covered_tmps"],
            "",
            len(cases),
            f"{stats['rate']:g}%",
            f"完整设计关联 {stats['full']} 条 / 部分 {stats['partial']} 条 / 未设计 {stats['missing']} 条",
            (
                f"TMP 用例设计覆盖率 {stats['rate']:g}%（已覆盖 TMP {stats['covered_tmps']}/{stats['tmps']}）；"
                f"需求追溯承接率 {stats['requirement_rate']:g}%（{stats['full'] + stats['partial']}/{stats['requirements']} 条需求至少派生一条用例）；"
                f"待确认需求 {stats['pending_requirements']} 条 / TMP {stats['pending_tmps']} 条；缺口见待确认清单或红队差集；仅为设计关联，不代表执行或通过"
            ),
        ]
    )
    last_data_row = len(rows) - 1  # 合计行之前那一行（Excel 行号 = 列表长度 - 1）
    ref = f"A1:{col_letter(len(REQ_COLUMNS))}{last_data_row}"
    return {
        "name": "需求追溯",
        "columns": REQ_COLUMNS,
        "rows": rows,
        "validations": [],
        "autofilter": ref,
    }


def build_redteam_sheet(redteam: list) -> dict:
    """第 7 页签：红队差集——没测的场景 + 为什么不测，主动交给评审。"""
    rows = [
        [
            r["id"],
            r["scenario"],
            r["module"],
            r["reason"],
            r["requirement_id"],
            r["tmp_id"],
            r["risk"],
            r["rationale"],
            r["suggestion"],
        ]
        for r in redteam
    ]
    return {
        "name": "红队差集",
        "columns": REDTEAM_COLUMNS,
        "rows": rows,
        "validations": [
            {
                "col": REDTEAM_COLUMNS.index("未测原因") + 1,
                "values": list(VALID_UNCOVERED_REASONS),
            },
            {
                "col": REDTEAM_COLUMNS.index("风险等级") + 1,
                "values": list(VALID_RISK_LEVELS),
            },
        ],
    }


def normalize_redteam(raw: dict) -> dict:
    def val(*keys):
        for key in keys:
            if key in raw and raw[key] not in (None, ""):
                value = raw[key]
                if isinstance(value, (list, tuple, dict, bool)):
                    continue
                return str(value).strip()
        return ""

    return {
        "id": val("编号", "id", "RT"),
        "scenario": val("场景描述", "场景", "scenario", "title"),
        "module": val("所属模块", "模块", "module"),
        "reason": val("未测原因", "reason", "reason_type"),
        "requirement_id": val("关联需求", "requirement_id", "req"),
        "tmp_id": val("关联TMP", "关联要点", "tmp_id", "tmp"),
        "risk": val("风险等级", "风险", "risk"),
        "rationale": val("判定依据", "理由", "为什么不测", "rationale"),
        "suggestion": val("处置建议", "处置", "suggestion"),
    }


def _numbered_cell(items) -> str:
    """一个单元格装多行：多于一条时按 1. / 2. / 3. 编号换行，只有一条时不编号。"""
    texts = [str(i).strip() for i in items if str(i).strip()]
    if len(texts) <= 1:
        return texts[0] if texts else ""
    return "\n".join(f"{i}. {text}" for i, text in enumerate(texts, start=1))


def _wrapped_lines(value, width: int) -> int:
    text = "" if value is None else str(value)
    lines = 0
    for line in text.split("\n"):
        visual = sum(2 if ord(ch) > 127 else 1 for ch in line)
        lines += max(1, -(-visual // max(1, width - 1)))
    return max(1, lines)


def build_horizontal_sheet(cases: list) -> dict:
    """内置默认横向版式：一个步骤一行。

    列结构：A 用例编号 / B 用例标题 / C 优先级 / D 用例类型 /
    E 标识 / F 用例内容 / G 预期结果 / H 执行结果 / I 备注。
    - 前提条件**只占一行**：多条条件按 1. 2. 3. 换行写在 F 列同一个单元格里，没有条件写「无」
    - 步骤**一步一行**：每行只写一个动作、一个预期、一个执行结果、一个备注，所以
      「13 步里 1、2、3 通过、4 没通过」能直接看出来，执行进度也能按行统计
    - A–D 的用例级字段落在该用例第一行，往下的步骤行留空
    - 执行结果默认 NOT RUN、带四值下拉，但**不按值着色**，状态只由文字表达
    """
    rows = []
    heights = {}
    priority_cells, type_cells, result_cells = [], [], []
    boundary_rows = []

    for case in cases:
        steps = case["steps"] or [
            {"step": "", "expected": "", "result": DEFAULT_RESULT}
        ]
        # 前提条件行：一条用例只有这一行，多条在格内换行编号
        first_row = len(rows) + 2  # 表头占第 1 行
        rows.append(
            [
                case["id"],
                case["title"],
                case["priority"],
                case["case_type"],
                "前提条件",
                precondition_cell(case["preconditions"]),
                "",
                "",
                "",
            ]
        )
        priority_cells.append(f"C{first_row}")
        type_cells.append(f"D{first_row}")
        # 步骤行：一步一行，动作 / 预期 / 执行结果 / 备注各自一格
        for item in steps:
            rows.append(
                [
                    "",
                    "",
                    "",
                    "",
                    "步骤",
                    item["step"],
                    item["expected"],
                    item.get("result") or DEFAULT_RESULT,
                    "",
                ]
            )
            result_cells.append(f"H{len(rows) + 1}")
        boundary_rows.append(len(rows) + 1)  # 本用例最后一行（末步）的 Excel 行号

    # 行高按「换行后的实际行数」估：长文本不会被压成一条缝
    widths = compute_widths(HORIZONTAL_HEADER, rows)
    for index, row in enumerate(rows, start=2):
        lines = max(_wrapped_lines(value, widths[col]) for col, value in enumerate(row))
        heights[index] = min(409, max(30, lines * 15 + 8))

    validations = [
        {"sqref": " ".join(priority_cells), "values": ["P0", "P1", "P2", "P3"]},
        {"sqref": " ".join(type_cells), "values": list(VALID_CASE_TYPES)},
        {"sqref": " ".join(result_cells), "values": list(EXEC_RESULTS)},
    ]
    return {
        "name": "测试用例",
        "columns": HORIZONTAL_HEADER,
        "rows": rows,
        "heights": heights,
        "validations": [v for v in validations if v["sqref"]],
        # 每条用例的末步用偏深下边框分界，一眼看出用例到哪结束
        "boundary_rows": sorted(set(boundary_rows)),
        # 筛选用于「只看未执行 / 只看失败」，按 H 列筛；排序会打散用例区块，文档已提示别用
        "autofilter": True,
    }


def flat_case(case: dict) -> dict:
    """Flatten a case for one-row-per-case wide rendering (external template)."""
    raw = dict(case["raw"])
    raw.update(
        {
            "用例编号": case["id"],
            "用例标题": case["title"],
            "所属模块": case["module"],
            "优先级": case["priority"],
            "用例类型": case["case_type"],
            "前提条件": precondition_cell(case["preconditions"]),
            "测试步骤": "\n".join(
                f"{i}. {s['step']}" for i, s in enumerate(case["steps"], 1)
            ),
            "预期结果": "\n".join(
                f"{i}. {s['expected']}" for i, s in enumerate(case["steps"], 1)
            ),
            "执行结果": DEFAULT_RESULT,
            "备注": "",
            "步骤数": str(len(case["steps"])),
        }
    )
    for field in list(raw):
        canonical = ALIASES.get(_norm(field))
        if canonical in ("执行结果", "备注", "用例标题", "前提条件"):
            raw[field] = raw[canonical]
    return raw


def pick(case: dict, field: str):
    if field in case:
        return case[field]
    target = _norm(field)
    for key, value in case.items():
        if _norm(key) == target:
            return value
    canonical = ALIASES.get(_norm(field), ALIASES.get(field))
    if canonical:
        if canonical in case:
            return case[canonical]
        for key, value in case.items():
            if _norm(key) == _norm(canonical):
                return value
    for alias, canon in ALIASES.items():
        if _norm(canon) == target:
            for key, value in case.items():
                if _norm(key) == _norm(alias):
                    return value
    return ""


def build_wide_sheet(cases: list, fields: list) -> dict:
    rows = [[pick(flat_case(c), f) for f in fields] for c in cases]

    def find_col(canonical):
        for i, field in enumerate(fields, start=1):
            if _norm(field) == _norm(canonical):
                return i
        for i, field in enumerate(fields, start=1):
            if _norm(ALIASES.get(_norm(field), "")) == _norm(canonical):
                return i
        return None

    validations = []
    for name, values in (
        ("优先级", ["P0", "P1", "P2", "P3"]),
        ("用例类型", list(VALID_CASE_TYPES)),
        ("执行结果", list(EXEC_RESULTS)),
    ):
        idx = find_col(name)
        if idx:
            validations.append({"col": idx, "values": values})
    return {
        "name": "测试用例",
        "columns": fields,
        "rows": rows,
        "validations": validations,
    }


def _rows(records: list, columns: list, keymap: dict) -> list:
    result = []
    for rec in records or []:
        row = []
        for col in columns:
            value = ""
            for key in keymap.get(col, [col]):
                if key in rec and rec[key] not in (None, ""):
                    value = rec[key]
                    break
            row.append("" if value is None else str(value))
        result.append(row)
    return result


def auxiliary_sheets(data: dict) -> list:
    sheets = []
    specs = [
        (
            "reviews",
            "评审记录",
            REVIEW_COLUMNS,
            {
                "意见ID": ["id", "意见 ID"],
                "来源": ["source", "来源"],
                "关联用例": ["case_id", "关联用例"],
                "分类": ["category", "分类"],
                "严重度": ["severity", "严重度"],
                "问题描述": ["issue", "问题描述"],
                "修改建议": ["suggestion", "修改建议"],
                "状态": ["status", "状态"],
            },
        ),
        (
            "rework",
            "修订记录",
            REWORK_COLUMNS,
            {
                "意见ID": ["id", "意见 ID"],
                "来源": ["source", "来源"],
                "处置": ["disposition", "处置"],
                "理由": ["reason", "理由"],
                "涉及用例": ["case_id", "涉及用例"],
                "改动前": ["before", "改动前"],
                "改动后": ["after", "改动后"],
            },
        ),
        (
            "open_questions",
            "待确认清单",
            QUESTION_COLUMNS,
            {
                "编号": ["id", "编号"],
                "疑点": ["question", "疑点"],
                "影响": ["impact", "影响"],
                "建议确认对象": ["owner", "建议确认对象"],
            },
        ),
    ]
    for key, name, columns, keymap in specs:
        records = data.get(key) or []
        if records:
            sheets.append(
                {
                    "name": name,
                    "columns": columns,
                    "rows": _rows(records, columns, keymap),
                }
            )
    return sheets


def resolve_layout(data: dict, template_path: str | None):
    """Return (layout, fields, source). 用户模板一律 wide，一行一用例。"""
    if template_path:
        fields = read_template_header(template_path)
        if "标识" in fields and "用例内容" in fields:
            raise ValueError(
                "检测到逐步骤行模板：外部模板仅支持单行表头、一行一用例；不能自动转成 wide 并丢失逐步行内容。请使用内置默认布局或明确提供一行一用例的字段模板。"
            )
        return "wide", fields, os.path.basename(template_path)
    if data.get("layout") == "wide" and data.get("fields"):
        return "wide", [str(f).strip() for f in data["fields"]], "input.fields"
    return "horizontal", HORIZONTAL_HEADER, "built-in horizontal layout"


# 标准字段名（含常见同义写法）：用户模板表头与之仅差 1 个字时提示疑似错别字
CANONICAL_HEADERS = (
    "用例编号",
    "用例标题",
    "所属模块",
    "优先级",
    "用例类型",
    "前提条件",
    "用例内容",
    "内容",
    "步骤",
    "操作步骤",
    "预期结果",
    "期望结果",
    "执行结果",
    "备注",
    "要点编号",
    "测试要点",
    "校验方向",
    "设计方法",
    "关联需求",
    "关联用例",
)


def template_header_hints(fields: list, template_path: str | None) -> list:
    """表头照搬用户模板，但发现疑似错别字 / 重复表头时提示，绝不擅自改名。"""
    if not template_path:
        return []
    hints = []
    seen = {}
    for index, raw in enumerate(fields, start=1):
        text = str(raw).strip()
        if not text:
            continue
        if text in seen:
            hints.append(
                f"模板表头「{text}」重复出现（第 {seen[text]} 列与第 {index} 列），请与用户确认"
            )
            continue
        seen[text] = index
        if text in CANONICAL_HEADERS or len(text) < 3:
            continue
        close = [
            c
            for c in CANONICAL_HEADERS
            if len(c) == len(text) and sum(a != b for a, b in zip(text, c)) == 1
        ]
        if close:
            hints.append(
                f"模板表头「{text}」与标准字段「{close[0]}」仅差 1 个字，疑似错别字；"
                f"已按用户模板原样照搬，请与用户确认是否要改"
            )
    return hints


def template_mapping_hints(
    cases: list, fields: list, template_path: str | None
) -> list:
    if not template_path:
        return []
    notes = []
    recognized = {_norm(ALIASES.get(_norm(f), f)) for f in fields}
    for required in ("测试步骤", "预期结果"):
        if _norm(required) not in recognized:
            notes.append(
                f"模板缺少可识别的「{required}」字段；不擅自加列，需说明设计内容无法完整映射的差异"
            )
    for field in fields:
        canonical = ALIASES.get(_norm(field), field)
        if canonical in ("备注", "执行结果"):
            continue
        if not any(str(pick(flat_case(c), field)).strip() for c in cases):
            notes.append(
                f"模板字段「{field}」没有可映射值，已保留该列；请核对自定义字段含义"
            )
    return notes


def template_support(
    fields: list, template_path: str | None, layout: str | None = None
) -> dict:
    wide = layout == "wide" or bool(template_path)
    return {
        "mode": "main_table_headers_only" if wide else "built_in",
        "fields": fields,
        "row_layout": "one_case_per_row" if wide else "precondition_plus_step_rows",
        "preserved": ["识别后的主表字段", "列顺序"],
        "not_copied": [
            "样式",
            "合并单元格",
            "图片",
            "公式",
            "模板数据验证",
            "模板辅助页签",
            "原数据",
        ],
        "normalization": "去除 BOM 与表头首尾空白；仅支持简单单行表头",
        "execution_state": "执行结果字段默认 NOT RUN，下拉 NOT RUN / PASS / FAIL / BLOCK",
        "auxiliary_sheets": "不生成或复制；工作簿仅含测试用例",
    }


def render_red_team_md(data: dict, summary: dict) -> str:
    """把红队差集渲染成可直接贴进交付说明的 Markdown（附录件）。"""
    redteam = [
        normalize_redteam(r)
        for r in (data.get("red_team") or [])
        if isinstance(r, dict)
    ]
    redteam = [r for r in redteam if r["scenario"] or r["id"]]
    meta = data.get("meta") or {}
    cov = summary.get("coverage") or {}
    req_cov = cov.get("requirements") or {}
    combo = cov.get("combos") or {}
    risk_count = {
        level: len([r for r in redteam if r["risk"] == level])
        for level in VALID_RISK_LEVELS
    }
    reason_count = {}
    for item in redteam:
        reason_count[item["reason"] or "未标注"] = (
            reason_count.get(item["reason"] or "未标注", 0) + 1
        )

    lines = [
        "# 红队差集：本次没测的场景与理由",
        "",
        f"- 需求：{meta.get('requirement') or '未标注'}",
        f"- 版本：v{meta.get('version') or summary.get('version') or '—'}　日期：{meta.get('date') or '未标注'}",
        f"- 规模：{summary.get('cases', 0)} 条用例 / {summary.get('tmps', 0)} 条 TMP / {summary.get('main_rows', 0)} 行主表",
        f"- 差集条目：{len(redteam)} 项（高 {risk_count['高']} / 中 {risk_count['中']} / 低 {risk_count['低']}）",
        "",
        (
            "> 这份清单是**主动交代**，不是被问出来的：凡是没测的场景，在这里一次说清为什么不测、"
            "谁该接手、风险多大。评审不用再逐条问「这个测了吗」。"
        ),
        "",
        "## 一、覆盖结论",
        "",
        "| 维度 | 结果 |",
        "|---|---|",
        (
            f"| 需求覆盖 | 需求追溯承接率 {req_cov.get('requirement_rate', 0):g}%"
            f"（{req_cov.get('full', 0) + req_cov.get('partial', 0)}/{req_cov.get('requirements', 0)} 条需求至少派生一条用例）："
            f"全覆盖 {req_cov.get('full', 0)} / 部分 {req_cov.get('partial', 0)} / 未覆盖 {req_cov.get('missing', 0)} |"
        ),
        (
            f"| 要点覆盖 | TMP 用例设计覆盖率 {req_cov.get('rate', 0):g}%"
            f"（{req_cov.get('covered_tmps', 0)}/{req_cov.get('tmps', 0)} 条 TMP 已派生用例） |"
        ),
        f"| 组合覆盖 | 已核算 {combo.get('covered', 0)}/{combo.get('total', 0)} 种；未核算 {combo.get('unknown_tmps', 0)} 项、待确认 {combo.get('pending_tmps', 0)} 项；整体比例 {str(combo.get('rate')) + '%' if combo.get('rate') is not None else '未核算'} |",
        f"| 差集条目 | {len(redteam)} 项未测场景已逐条给出理由 |",
        "",
    ]
    if reason_count:
        lines += ["## 二、按未测原因分布", "", "| 未测原因 | 条数 |", "|---|---|"]
        for reason, count in sorted(reason_count.items(), key=lambda kv: -kv[1]):
            lines.append(f"| {reason} | {count} |")
        lines.append("")
    lines += [
        "## 三、逐条差集",
        "",
        "| 编号 | 场景 | 模块 | 未测原因 | 风险 | 为什么不测 | 处置建议 |",
        "|---|---|---|---|---|---|---|",
    ]
    for item in redteam:
        cells = [
            item["id"] or "—",
            item["scenario"] or "—",
            item["module"] or "—",
            item["reason"] or "—",
            item["risk"] or "—",
            (item["rationale"] or "—").replace("|", "／"),
            (item["suggestion"] or "—").replace("|", "／"),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    lines += [
        "",
        "## 四、怎么用这张表",
        "",
        "1. 按实际缺口原因与风险检查后续处置，不因同类条目数量要求回炉。",
        "2. 「风险等级 = 高」的条目，要么补用例，要么由业务方书面接受，不允许默认挂空。",
        "3. 本表只说明用例设计范围及缺口，不代表已执行、测试通过或完整业务覆盖。",
        "",
    ]
    return "\n".join(lines)


def prepare_design(data: dict, *, skip_proofread: bool = False) -> tuple:
    """Common preflight for all outputs. No filesystem mutation occurs here."""
    validate_shape(data)
    raw_cases = data.get("cases") or []
    if not raw_cases and not has_pending_inputs(data):
        raise DesignValidationError(
            [
                {
                    "severity": "error",
                    "code": "no_cases",
                    "location": "cases",
                    "message": "cases 为空且无有效待确认依据：拒绝生成空工作簿",
                }
            ]
        )
    cases = [normalize_case(c) for c in raw_cases]
    tmps = collect_tmps(data, cases)
    reqs = collect_requirements(data, tmps, cases)
    validate_design(data, cases, tmps, reqs)
    validate_coverage(data, cases, tmps, reqs)
    validate_source_order(data, cases, tmps)
    prepare_titles(data, cases, tmps)
    proof = (
        proofread_data(data) if not skip_proofread else {"errors": [], "warnings": []}
    )
    if proof["errors"]:
        raise DesignValidationError(
            [
                dict(
                    item,
                    code="proofread",
                    message=item["suggestion"] + ": " + item["found"],
                )
                for item in proof["errors"]
            ]
        )
    warnings = self_check(cases, data, tmps) + [
        f"[{i['kind']}] {i['location']}: {i['found']} → {i['suggestion']}"
        for i in proof["warnings"]
    ]
    return cases, tmps, warnings


def build(
    data: dict,
    output: str,
    template_path: str | None,
    *,
    skip_proofread: bool = False,
    red_team_md: str | None = None,
) -> dict:
    cases, tmps, warnings = prepare_design(data, skip_proofread=skip_proofread)
    layout, fields, source = resolve_layout(data, template_path)
    warnings += template_header_hints(fields, template_path) + template_mapping_hints(
        cases, fields, template_path
    )

    # 交付只含测试用例；需求、TMP、疑点等仍参与预检和摘要统计。
    sheets = [
        build_horizontal_sheet(cases)
        if layout == "horizontal"
        else build_wide_sheet(cases, fields)
    ]
    validate_export_sheet(sheets[0], layout, ALIASES, _norm)

    reqs = collect_requirements(data, tmps, cases)
    redteam = [
        normalize_redteam(r)
        for r in (data.get("red_team") or [])
        if isinstance(r, dict)
    ]
    redteam = [r for r in redteam if r["scenario"] or r["id"]]
    dest = write_xlsx(output, sheets)

    req_cov = requirement_coverage(reqs, tmps) if reqs else {}
    result = {
        "schema_version": 1,
        "validation_mode": "strict",
        "title_contract": title_contract_summary(data),
        "output": dest,
        "layout": layout,
        "cases": len(cases),
        "tmps": len(tmps),
        "main_rows": len(sheets[0]["rows"]),
        "fields": fields,
        "template_source": source,
        "case_ordering": source_order_summary(data),
        "sheets": [s["name"] for s in sheets],
        "coverage": {
            "requirements": req_cov,
            "combos": combination_coverage(tmps),
            "scope_evidence": coverage_summary(data),
        },
        "red_team": {
            "total": len(redteam),
            "by_reason": {
                k: len([r for r in redteam if r["reason"] == k])
                for k in VALID_UNCOVERED_REASONS
            },
            "by_risk": {
                k: len([r for r in redteam if r["risk"] == k])
                for k in VALID_RISK_LEVELS
            },
        },
        "warnings": warnings,
        "advisories": quantity_advisories(cases, data, tmps),
        "template_support": template_support(fields, template_path, layout),
        "proofreading": {
            "rule_scan_performed": not skip_proofread,
            "scope": "需求条目、TMP、用例、疑点、差集和实际评审/修订记录",
            "limitations": "有限词典与规则检查；语义和业务准确性需另行检查，不保证零错误",
        },
    }
    if red_team_md:
        with open(red_team_md, "w", encoding="utf-8") as fh:
            fh.write(render_red_team_md(data, result))
        result["red_team_md"] = os.path.abspath(red_team_md)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(
        description="生成仅含测试用例页签的 Excel（默认横向一步一行，零依赖）"
    )
    ap.add_argument("--input", required=True, help="cases.json 路径")
    ap.add_argument("--output", required=True, help="输出 .xlsx 路径")
    ap.add_argument(
        "--template",
        help="外部模板文件（csv/md/xlsx/docx/txt），给出则一行一用例 wide 版式",
    )
    ap.add_argument("--review", help="评审记录 JSON（可选）")
    ap.add_argument("--rework", help="修订记录 JSON（可选）")
    ap.add_argument(
        "--tmps", help="测试要点 TMP JSON（可选，也可直接写在 cases.json 的 tmps 里）"
    )
    ap.add_argument(
        "--requirements",
        help="需求清单 JSON（可选，也可写在 cases.json 的 requirements 里）",
    )
    ap.add_argument(
        "--red-team", help="红队差集 JSON（可选，也可写在 cases.json 的 red_team 里）"
    )
    ap.add_argument("--red-team-md", help="红队差集 Markdown 附录输出路径（可选）")
    ap.add_argument(
        "--skip-proofread",
        action="store_true",
        help="跳过文字校对（仅调试用，正式交付禁止）",
    )
    args = ap.parse_args()

    try:
        data = load_json(args.input)
        for key, path in (
            ("reviews", args.review),
            ("rework", args.rework),
            ("tmps", args.tmps),
            ("requirements", args.requirements),
            ("red_team", args.red_team),
        ):
            if path:
                value = load_json(path)
                data[key] = value if isinstance(value, list) else value.get(key, [])
        print(
            json.dumps(
                build(
                    data,
                    args.output,
                    args.template,
                    skip_proofread=args.skip_proofread,
                    red_team_md=args.red_team_md,
                ),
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
