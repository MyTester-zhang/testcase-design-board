#!/usr/bin/env python3
"""
Render the final test case set as a one-level-module -> TMP -> case mind map.

Outputs two files:
  <stem>.mindmap.md   XMind / 幕布 importable Markdown outline
  <stem>.mermaid.md   Mermaid mindmap code block

Rules: modules are ONE level only (a slash is truncated with a warning);
nodes are 模块 -> TMP 测试要点 -> 用例; end-to-end cases are grouped under a
trailing "端到端流程" node. This is an optional side deliverable -- the main
deliverable is always the Excel workbook.

Pure Python standard library.

  python3 render_mindmap.py --input cases.json --output-dir output/
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from proofread import assert_clean  # noqa: E402

E2E_NODE = "端到端流程"


def _one_line(text) -> str:
    return re.sub(r"\s+", " ", str(text or "").replace("\n", " ")).strip()


def _mermaid_safe(text) -> str:
    return _one_line(text).translate(str.maketrans({
        "(": "（", ")": "）", "[": "【", "]": "】",
        "{": "｛", "}": "｝", '"': "'", "#": "＃",
        ";": "；", ":": "：", "|": "｜",
    }))


def _case_value(case: dict, *keys):
    for key in keys:
        if key in case and case[key] not in (None, ""):
            return str(case[key])
    return ""


def _split_ids(value) -> list:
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


def _tmp_index(data: dict) -> dict:
    """要点编号 -> 展示信息（测试要点原文、校验方向、设计方法）。"""
    index = {}
    for raw in data.get("tmps") or []:
        if not isinstance(raw, dict):
            continue
        tid = ""
        for key in ("要点编号", "id", "tmp_id", "编号"):
            if raw.get(key):
                tid = str(raw[key]).strip()
                break
        if not tid:
            continue
        point = ""
        for key in ("测试要点", "point", "title", "要点"):
            if raw.get(key):
                point = _one_line(raw[key])
                break
        direction = _one_line(raw.get("校验方向") or raw.get("direction") or "")
        method = _one_line(raw.get("设计方法") or raw.get("method") or "")
        index[tid] = {"point": point, "direction": direction, "method": method}
    return index


def build_tree(data: dict):
    meta = data.get("meta") or {}
    root_label = _one_line(meta.get("requirement") or meta.get("name") or "功能测试用例")
    version = _one_line(meta.get("version") or "")
    if version:
        root_label = f"{root_label} · 测试用例 v{version}"

    warnings = []
    tmp_index = _tmp_index(data)
    groups: dict = {}

    for case in data.get("cases") or []:
        raw_module = _case_value(case, "_module", "所属模块", "模块", "module") or "未分类模块"
        module = re.split(r"[/＞>\\]", raw_module)[0].strip() or "未分类模块"
        if module != raw_module.strip():
            warnings.append(f"模块名含分级符号，已按一级模块截断: {raw_module} -> {module}")

        testpoints = _split_ids(case.get("_testpoints") or _case_value(
            case, "_testpoint", "关联测试点", "testpoint"
        )) or ["未归类测试要点"]
        case_type = _one_line(_case_value(case, "用例类型", "case_type")) or "功能用例"
        is_e2e = "端到端" in case_type
        case_id = _case_value(case, "用例编号", "case_id", "Case ID") or "未编号用例"
        title = _one_line(_case_value(case, "用例标题", "测试标题", "title"))
        priority = _one_line(_case_value(case, "优先级", "priority"))

        type_tag = "端到端" if is_e2e else "功能"
        label = f"{case_id} {title}" if title else case_id
        label += f"（{priority}·{type_tag}）" if priority else f"（{type_tag}）"

        top = E2E_NODE if is_e2e else module
        module_node = groups.setdefault(top, {})
        for tp in testpoints:
            info = tmp_index.get(tp) or {}
            tags = "·".join(t for t in (info.get("direction"), info.get("method")) if t)
            head = f"{tp} {info.get('point', '')}".strip() or tp
            if tags:
                head += f"（{tags}）"
            module_node.setdefault(tp, {"label": head, "cases": []})["cases"].append(label)

    def to_tree(name: str, value: dict) -> dict:
        children = []
        # 按设计顺序展示（模块与 TMP 均按首次出现的顺序），不做字典序排序
        for key in value.keys():
            item = value[key]
            cases = item["cases"]
            children.append({
                "label": _one_line(item["label"]),
                "children": [{"label": _one_line(c), "children": []} for c in cases],
            })
        return {"label": _one_line(name), "children": children}

    root_children = []
    for name in [k for k in groups if k != E2E_NODE]:
        root_children.append(to_tree(name, groups[name]))
    if E2E_NODE in groups:
        root_children.append(to_tree(E2E_NODE, groups[E2E_NODE]))

    return {"label": root_label, "children": root_children}, warnings


def render_markdown(tree: dict) -> str:
    lines = []

    def walk(node: dict, level: int) -> None:
        lines.append("#" * min(level, 6) + " " + _one_line(node["label"]))
        for child in node.get("children", []):
            walk(child, level + 1)

    walk(tree, 1)
    return "\n".join(lines) + "\n"


def render_mermaid(tree: dict) -> str:
    lines = ["```mermaid", "mindmap", "  root((" + _mermaid_safe(tree["label"]) + "))"]

    def walk(node: dict, depth: int) -> None:
        for child in node.get("children", []):
            lines.append("  " * depth + _mermaid_safe(child["label"]))
            walk(child, depth + 1)

    walk(tree, 2)
    lines.append("```")
    return "\n".join(lines) + "\n"


def _stem(data: dict, input_path: str, override: str | None) -> str:
    raw = override or (data.get("meta") or {}).get("requirement") or os.path.splitext(
        os.path.basename(input_path)
    )[0]
    return re.sub(r"[\\/:*?\"<>|\s]+", "_", _one_line(raw)).strip("_")[:60] or "testcases"


def main() -> int:
    ap = argparse.ArgumentParser(description="生成一级模块→TMP 测试要点→用例思维导图（零依赖，可选交付）")
    ap.add_argument("--input", required=True, help="cases.json 路径")
    ap.add_argument("--output-dir", default="output", help="输出目录")
    ap.add_argument("--name", help="输出文件名前缀（可选）")
    ap.add_argument("--skip-proofread", action="store_true", help="跳过文字校对（仅调试用，正式交付禁止）")
    args = ap.parse_args()

    try:
        with io.open(args.input, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
        if not data.get("cases"):
            raise ValueError("cases 为空，无法生成思维导图")

        # 交付前文字校对：发现错别字 / 占位符即阻断生成
        from build_testcase_workbook import prepare_design
        _, _, proof_warnings = prepare_design(data, skip_proofread=args.skip_proofread)
        tree, warnings = build_tree(data)
        warnings = proof_warnings + warnings
        stem = _stem(data, args.input, args.name)
        out_dir = os.path.abspath(args.output_dir)
        os.makedirs(out_dir, exist_ok=True)

        md_path = os.path.join(out_dir, stem + ".mindmap.md")
        mm_path = os.path.join(out_dir, stem + ".mermaid.md")

        with io.open(md_path, "w", encoding="utf-8") as fh:
            fh.write(render_markdown(tree))
        with io.open(mm_path, "w", encoding="utf-8") as fh:
            fh.write(
                "# 测试用例思维导图（Mermaid，可选交付）\n\n"
                "> 层级为一级模块 → TMP 测试要点 → 用例；模块只取一级；"
                "端到端用例统一归入「端到端流程」并排在最后。\n\n"
                + render_mermaid(tree)
            )

        def count(node: dict) -> int:
            return 1 + sum(count(c) for c in node.get("children", []))

        print(json.dumps({
            "schema_version": 1, "validation_mode": "strict",
            "markdown": md_path, "mermaid": mm_path,
            "cases": len(data["cases"]), "nodes": count(tree) - 1,
            "warnings": warnings,
        }, ensure_ascii=False))
        return 0
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": str(exc), "errors": getattr(exc, "errors", [])}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
