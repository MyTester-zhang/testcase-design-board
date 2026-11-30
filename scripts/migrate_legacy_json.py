#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Explicit, loss-preserving migration of legacy testcase JSON (stdlib only).

Only unambiguous field/array conversions are performed. Business facts, IDs,
requirements and TMP records are never inferred. All inputs are archived in
the draft; the regular export preflight determines readiness.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from design_validation import DesignValidationError, ids
from build_testcase_workbook import load_json, prepare_design


def numbered_lines(value):
    """Split only explicit line-numbered text, rejecting missing/empty entries."""
    if not isinstance(value, str) or not value.strip():
        return None
    markers = list(re.finditer(r"(?m)^\s*(\d+)[.、)]\s*", value))
    if not markers:
        return [value.strip()]
    if value[:markers[0].start()].strip() or [int(m[1]) for m in markers] != list(range(1, len(markers) + 1)):
        return None
    pieces = [value[m.end():markers[n + 1].start() if n + 1 < len(markers) else len(value)].strip()
              for n, m in enumerate(markers)]
    return pieces if all(pieces) else None


def migrate(data: dict) -> tuple[dict, dict]:
    if not isinstance(data, dict):
        raise ValueError("旧输入必须是 JSON 对象；先将原始表格/文档显式整理为 JSON")
    version = data.get("schema_version")
    if version is not None:
        if type(version) is not int or version != 1:
            raise ValueError("不支持该 schema 版本；不能用旧数据迁移器覆盖未知版本")
        raise ValueError("输入已经标记为 schema_version 1；直接修正后运行导出，不要重复迁移")
    draft = copy.deepcopy(data)
    draft.setdefault("_migration_original", copy.deepcopy(data))
    draft["schema_version"] = 1
    changes = []
    for key in ("requirements", "tmps", "cases", "open_questions"):
        if key not in draft:
            draft[key] = []
            changes.append({"location": key, "action": "添加空数组，不补造记录"})
    conversion_errors = []
    records = draft.get("cases")
    for index, case in enumerate(records if isinstance(records, list) else [], 1):
        if not isinstance(case, dict):
            continue
        loc = f"cases[{index}]"
        if "preconditions" not in case:
            present = [k for k in ("前提条件", "预置条件", "precondition") if k in case]
            if present and len({json.dumps(case[k], ensure_ascii=False) for k in present}) == 1:
                value = case[present[0]]
                if isinstance(value, list):
                    case["preconditions"] = copy.deepcopy(value)
                elif isinstance(value, str):
                    lines = numbered_lines(value)
                    if lines is None:
                        lines = [line.strip() for line in value.splitlines() if line.strip()]
                    if lines is not None:
                        case["preconditions"] = lines
                if "preconditions" in case:
                    changes.append({"location": loc + ".preconditions", "action": "按明确旧字段转成数组；原文已保留"})
        link_keys = [k for k in ("_testpoints", "_testpoint", "关联测试点") if k in case]
        if link_keys and all(isinstance(case[k], (str, list)) for k in link_keys):
            values = [ids(case[k]) for k in link_keys]
            if all(v == values[0] for v in values) and ("_testpoints" not in case or isinstance(case["_testpoints"], str)):
                case["_testpoints"] = values[0]
                changes.append({"location": loc + "._testpoints", "action": "只转换现有 TMP 编号，不推断缺失编号或去重"})
        action_keys = [k for k in ("steps", "测试步骤", "操作步骤") if k in case]
        if action_keys and all(isinstance(case[k], str) for k in action_keys):
            expected_keys = [k for k in ("预期结果", "期望结果", "expected") if k in case]
            actions_agree = len({case[k] for k in action_keys}) == 1
            expected_agree = expected_keys and all(isinstance(case[k], str) for k in expected_keys) and len({case[k] for k in expected_keys}) == 1
            actions = numbered_lines(case[action_keys[0]]) if actions_agree else None
            outcomes = numbered_lines(case[expected_keys[0]]) if expected_agree else None
            if actions and outcomes and len(actions) == len(outcomes):
                case["steps"] = [{"step": a, "expected": e} for a, e in zip(actions, outcomes)]
                changes.append({"location": loc + ".steps", "action": "按等长明确编号逐项配对，原步骤/预期文本已保留"})
            else:
                conversion_errors.append({"severity": "error", "code": "migration_pairing", "location": loc + ".steps",
                                          "message": "旧步骤与预期无法明确逐项配对；保留原文，需人工据原需求整理"})
    errors, warnings = list(conversion_errors), []
    try:
        _, _, warnings = prepare_design(draft)
    except DesignValidationError as exc:
        errors.extend(exc.errors)
    report = {
        "status": "validation_passed" if not errors else "draft_requires_completion",
        "schema_version": 1,
        "checks": {"export_preflight_passed": not errors,
                   "scope": "结构、关键追溯、组合与有限文字规则；不证明业务语义或完整覆盖"},
        "counts": {key: len(draft[key]) if isinstance(draft[key], list) else None
                   for key in ("requirements", "tmps", "cases", "open_questions")},
        "inferred_requirement_rows": 0, "inferred_tmp_rows": 0, "fabricated_ids": 0,
        "changes": changes, "errors": errors, "warnings": warnings,
        "next_step": "按原始需求修复 errors，保留 _migration_original 原文记录，再走同一严格导出命令；迁移不生成工作簿。",
    }
    return draft, report


def main() -> int:
    parser = argparse.ArgumentParser(description="显式迁移旧 JSON 为新 schema 草稿与缺项报告，不补造需求或 TMP")
    parser.add_argument("--input", required=True, help="旧 JSON 路径")
    parser.add_argument("--output", required=True, help="新草稿路径；必须不存在且不能与输入相同")
    parser.add_argument("--report", help="报告路径；默认 <output>.migration-report.json")
    args = parser.parse_args()
    source = Path(args.input).resolve()
    output = Path(args.output).resolve()
    report_path = Path(args.report or args.output + ".migration-report.json").resolve()
    try:
        if len({os.path.normcase(str(p)) for p in (source, output, report_path)}) != 3:
            raise ValueError("输入、草稿和报告必须使用互不相同的路径")
        if output.exists() or report_path.exists():
            raise ValueError("迁移不会覆盖已有文件；请选择新的草稿和报告路径")
        migrated, report = migrate(load_json(str(source)))
        report["source"] = {"path": str(source), "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
        encoded = [(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")
                   for path, value in ((output, migrated), (report_path, report))]
        for path, _ in encoded:
            path.parent.mkdir(parents=True, exist_ok=True)
        created = []
        try:
            for path, value in encoded:
                with path.open("x", encoding="utf-8", newline="\n") as handle:
                    created.append(path)
                    handle.write(value)
        except OSError:
            for path in created:
                path.unlink(missing_ok=True)
            raise
        print(json.dumps({"output": str(output), "report": str(report_path), "status": report["status"],
                          "errors": len(report["errors"]), "warnings": len(report["warnings"])}, ensure_ascii=False))
        return 0 if report["checks"]["export_preflight_passed"] else 2
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": str(exc), "errors": getattr(exc, "errors", [])}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
