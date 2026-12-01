#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付前文字校对（零第三方依赖）。

用途：检测交付文本中有限词典与规则能识别的错词、未完成标记和排版问题。
不保证发现全部错误，不判断业务语义；引用原文和测试输入需结合上下文核对。

三种用法：
  python3 proofread.py --input cases.json
  python3 proofread.py --text-files README.md SKILL.md a.csv
  python3 proofread.py --input cases.json --allow-warnings

被 build_testcase_workbook.py / render_mindmap.py / export_feishu_rows.py
直接 import 调用；发现 error 级问题默认阻断生成，修正后重跑。
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
from typing import Iterable

# ---------------------------------------------------------------------------
# 一、错别字词典：键 = 错别字，值 = 建议用词
# ERROR 级：测试用例领域高频且几乎不会出现在正确词语中的错别字，发现即阻断。
# WARN 级：可能出现在其他正确词语里的疑似错字，只提示不阻断。
# 词典只做精确子串匹配，不做自动改写：外部模板表头由用户给定，一律不改。
# ---------------------------------------------------------------------------

ERROR_TYPOS: dict[str, str] = {
    "帐号": "账号",
    "登路": "登录",
    "登际": "登录",
    "按装": "安装",
    "安转": "安装",
    "布署": "部署",
    "布属": "部署",
    "既使": "即使",
    "以经": "已经",
    "己经": "已经",
    "情型": "情形",
    "按扭": "按钮",
    "按纽": "按钮",
    "选顶": "选项",
    "选向": "选项",
    "菜单拦": "菜单栏",
    "加栽": "加载",
    "加截": "加载",
    "予期": "预期",
    "预其": "预期",
    "预期结过": "预期结果",
    "执行结过": "执行结果",
    "测试结过": "测试结果",
    "步聚": "步骤",
    "步奏": "步骤",
    "步棸": "步骤",
    "前题": "前提",
    "前制条件": "前置条件",
    "前至条件": "前置条件",
    "模快": "模块",
    "模玦": "模块",
    "优行级": "优先级",
    "优先及": "优先级",
    "优先极": "优先级",
    "测式": "测试",
    "测试用列": "测试用例",
    "功能用列": "功能用例",
    "冒烟用力": "冒烟用例",
    "功能用力": "功能用例",
    "案列": "案例",
    "场境": "场景",
    "场影": "场景",
    "覆盖距阵": "覆盖矩阵",
    "要典": "要点",
    "要电": "要点",
    "归并压亮": "归并压量",
    "交负": "交付",
    "距阵": "矩阵",
    "矩陈": "矩阵",
    "评申": "评审",
    "评身": "评审",
    "终板": "终版",
    "终扳": "终版",
    "版试": "版式",
    "板试": "版式",
    "版示": "版式",
    "标识烈": "标识列",
    "内容烈": "内容列",
    "页千": "页签",
    "页鉴": "页签",
    "校检": "校验",
    "效验": "校验",
    "冻洁": "冻结",
    "帅选": "筛选",
    "师选": "筛选",
    "筛先": "筛选",
    "遗点": "疑点",
    "凝点": "疑点",
    "漏侧": "漏测",
    "边介值": "边界值",
    "错误推侧": "错误推测",
    "状态迁栘": "状态迁移",
    "端到瑞": "端到端",
    "端到断": "端到端",
    "需球": "需求",
    "需术": "需求",
    "文挡": "文档",
    "飞输": "飞书",
    "思唯导图": "思维导图",
    "思维到图": "思维导图",
    "授全": "授权",
    "权根": "权限",
    "单元各": "单元格",
    "单原格": "单元格",
    "斜杆": "斜杠",
    "全局联续": "全局连续",
    "编吗": "编号",
    "追塑": "追溯",
    "复盖": "覆盖",
    "覆概": "覆盖",
    "闭还": "闭环",
    "幕等": "幂等",
    "回先": "回显",
    "挑转": "跳转",
    "呢称": "昵称",
    "验正码": "验证码",
    "琐定": "锁定",
    "跃权": "越权",
    "阻段": "阻断",
    "修改建意": "修改建议",
    "采呐": "采纳",
    "格试": "格式",
    "排板": "排版",
    "错别子": "错别字",
    "意测": "臆测",
    "优惠卷": "优惠券",
    "抵扣卷": "抵扣券",
    "库寸": "库存",
    "支府": "支付",
    "创但": "创建",
}

WARN_TYPOS: dict[str, str] = {
    "登陆": "登录",          # 军事 / 地理语境可为正确词，测试用例里通常是错字
    "现像": "现象",          # 也可能是「表现像…」
    "修定": "修订",          # 少数文档会这么写
    "受权": "授权",          # 也可能是「接受权限」
    "推侧": "推测",          # 也可能是「推理侧」等组合
    "联续": "连续",          # 也可能是「关联续期」
    "审评": "评审",
    "加够": "加购",
    "订但": "订单",
}

# ---------------------------------------------------------------------------
# 二、占位符 / 未完成标记（交付物里不允许出现）
# ---------------------------------------------------------------------------

ERROR_PLACEHOLDERS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"[{}]"), "花括号占位符（模板变量未替换）"),
    (re.compile(r"…|\.{3,}"), "省略号占位（内容未写完）"),
    (re.compile(r"TODO|TBD|待补充|待填写|待定内容|占位符|FIXME", re.I), "未完成标记"),
    (re.compile(r"（空）|\(空\)|（无）|\(无\)|（略）"), "空值占位文字"),
    (re.compile(r"<[^>]{1,20}>"), "尖括号占位符"),
]

WARN_PLACEHOLDERS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(?:XXX|xxx)\b|示例文本|样例数据|\bN/?A\b|待确认内容", re.I), "疑似示例 / 占位数据"),
    (re.compile(r"\bLorem\b", re.I), "拉丁占位文本"),
]

# ---------------------------------------------------------------------------
# 三、排版检查（warning 级，不阻断）
# ---------------------------------------------------------------------------

LAYOUT_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"。。|，，|；；|！！|？？"), "重复中文标点"),
    (re.compile(r"[\u4e00-\u9fff],\s*[\u4e00-\u9fff]"), "中文之间使用半角逗号"),
    (re.compile(r"[\u4e00-\u9fff]\.\s*[\u4e00-\u9fff]"), "中文之间使用半角句号"),
]

CELL_LAYOUT_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^\s+|\s+$"), "单元格文本首尾多余空白"),
    (re.compile(r"\S {3,}\S"), "单元格文本中出现连续多个半角空格"),
]

# 技术格式串：CSV 表头、下拉枚举必须用半角逗号，不属于排版错误
COMMA_WHITELIST = (
    "标识,内容", "通过,不通过", "P0,P1,P2,P3", "P0,P1,P2",
    "功能用例,端到端用例", "采纳,部分采纳,不采纳",
)


def _issue(severity: str, kind: str, location: str, found: str, suggestion: str) -> dict:
    return {
        "severity": severity,
        "kind": kind,
        "location": location,
        "found": found[:120],
        "suggestion": suggestion,
    }


def mask_literals(text: str, *, scan_values: bool = True) -> str:
    """Mask exact test data without modifying exported text or surrounding prose.

    Backticks explicitly identify literals (including intentionally invalid data).
    JSON is recognized by parsing, HTML by known tag names, paired XML by parsing.
    Unknown bare placeholders such as {amount} and <金额> remain visible.
    """
    text = re.sub(r"```[^\n]*\n[\s\S]*?```|`[^`\n]+`", "X", str(text or ""))
    def invalid_constant(value):
        raise ValueError(f"Invalid JSON constant: {value}")
    decoder = json.JSONDecoder(parse_constant=invalid_constant)
    def string_values(value):
        if isinstance(value, dict):
            return [s for k, v in value.items() for s in [str(k)] + string_values(v)]
        if isinstance(value, list):
            return [s for v in value for s in string_values(v)]
        return [value] if isinstance(value, str) else []
    out, pos = [], 0
    while pos < len(text):
        if text[pos] in "[{":
            try:
                value, size = decoder.raw_decode(text[pos:])
                if isinstance(value, (dict, list)):
                    # Parsed syntax is data. Unmarked placeholder values may
                    # still be unfinished; explicit backticks denote intentional ones.
                    out.append("X " + " ".join(string_values(value)) if scan_values else "X")
                    pos += size
                    continue
            except ValueError:
                pass
        out.append(text[pos])
        pos += 1
    text = "".join(out)
    # Paired XML includes its exact text content; unpaired unknown tags stay visible.
    import xml.etree.ElementTree as ET
    def xml_literal(match):
        try:
            root = ET.fromstring(match.group(0))
            values = list(root.itertext()) + [v for node in root.iter() for v in node.attrib.values()]
            return "X " + " ".join(values) if scan_values else "X"
        except ET.ParseError:
            return match.group(0)
    text = re.sub(r"<([A-Za-z_][\w:.-]*)\b[^>]*>[\s\S]*?</\1\s*>", xml_literal, text)
    html_tags = ("script|div|span|p|a|img|input|button|form|iframe|svg|body|html|"
                 "head|title|style|link|meta|br|hr|table|tr|td|th|ul|ol|li|video|"
                 "audio|source|textarea|select|option|label|h[1-6]")
    def html_literal(match):
        values = re.findall(r'''\s[\w:-]+\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))''', match.group(0))
        return "X " + " ".join(v for group in values for v in group if v) if scan_values else "X"
    return re.sub(r"</?(?:" + html_tags + r")(?=[\s/>])[^>]*>", html_literal, text, flags=re.I)


def check_text(text: str, location: str, *, mode: str = "data") -> list[dict]:
    """校对单条文本。

    mode=data：交付物单元格 / 节点文本，错别字与占位符均阻断生成。
    mode=doc ：规范与模板文档，只查错别字与标点排版；模板示意里的
               省略号、花括号、缩进空格属于正常写法，不作为问题。
    """
    issues: list[dict] = []
    if not isinstance(text, str) or not text.strip():
        return issues
    text = mask_literals(text)
    for wrong, right in ERROR_TYPOS.items():
        if wrong in text:
            issues.append(_issue("error", "错别字", location, wrong, f"建议改为「{right}」"))
    for wrong, right in WARN_TYPOS.items():
        if wrong in text:
            issues.append(_issue("warning", "疑似错别字", location, wrong, f"请确认是否应为「{right}」"))

    if mode == "data":
        for pattern, desc in ERROR_PLACEHOLDERS:
            m = pattern.search(text)
            if m:
                issues.append(_issue("error", "占位符", location, m.group(0), desc + "，交付物中不允许出现"))
        for pattern, desc in WARN_PLACEHOLDERS:
            m = pattern.search(text)
            if m:
                issues.append(_issue("warning", "疑似占位数据", location, m.group(0), desc + "，请人工确认"))
        rules = LAYOUT_RULES + CELL_LAYOUT_RULES
    else:
        rules = LAYOUT_RULES

    scan_text = text
    for safe in COMMA_WHITELIST:
        scan_text = scan_text.replace(safe, safe.replace(",", "、"))
    for pattern, desc in rules:
        m = pattern.search(scan_text)
        if m:
            issues.append(_issue("warning", "排版", location, m.group(0), desc))
    return issues


# ---------------------------------------------------------------------------
# 四、结构化数据遍历
# ---------------------------------------------------------------------------

SKIP_KEYS = {"layout", "fields", "template_source"}


def _walk(value, path: str) -> Iterable[tuple[str, str]]:
    if isinstance(value, dict):
        for k, v in value.items():
            if (str(k).startswith("_") and k != "_title_path") or str(k) in SKIP_KEYS:
                continue
            # These schema locations contain actual condition values, not prose.
            # Their shapes/domains are checked by design_validation before export.
            if ("组合模型" in path or "combination_model" in path) and k in ("条件域", "取值"):
                continue
            yield from _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value, 1):
            yield from _walk(v, f"{path}[{i}]")
    elif isinstance(value, str):
        yield path, value


def case_texts(data: dict) -> Iterable[tuple[str, str]]:
    """产出待校对的 (位置, 文本)。外部模板表头 fields 不校对（用户原文照搬）。"""
    meta = data.get("meta") or {}
    if isinstance(meta, dict) and meta.get("requirement"):
        yield "meta.requirement", str(meta["requirement"])
    for i, case in enumerate(data.get("cases") or [], 1):
        cid = ""
        if isinstance(case, dict):
            cid = str(case.get("用例编号") or case.get("case_id") or "")
        # 用「第 N 条」而不是 cases[N]：N 是从 1 开始计数的，写成下标会误导定位
        prefix = f"第 {i} 条用例 {cid}".strip()
        yield from ((f"{prefix} · {p}", t) for p, t in _walk(case, ""))
    for key in ("requirements", "tmps", "reviews", "rework", "open_questions", "red_team", "coverage_cells"):
        for sub_path, text in _walk(data.get(key) or [], ""):
            location = f"{key}{sub_path}" if sub_path.startswith("[") else f"{key}.{sub_path}"
            yield location, text


def proofread_data(data: dict) -> dict:
    issues: list[dict] = []
    count = 0
    for location, text in case_texts(data):
        count += 1
        issues.extend(check_text(text, location, mode="data"))
    return _summary(count, issues)


def proofread_files(paths: list[str]) -> dict:
    """校对规范 / 模板文档；JSON 按字符串值扫描，避免把语法符号当问题。"""
    issues: list[dict] = []
    count = 0
    for path in paths:
        if not os.path.isfile(path):
            issues.append(_issue("error", "文件", path, path, "文件不存在"))
            continue
        basename = os.path.basename(path)
        if path.lower().endswith(".json"):
            with io.open(path, encoding="utf-8-sig") as fh:
                value = json.load(fh)
            for sub_path, text in _walk(value, ""):
                count += 1
                issues.extend(check_text(text, f"{basename}:{sub_path}", mode="doc"))
            continue
        if path.lower().endswith(".csv"):
            import csv
            with io.open(path, encoding="utf-8-sig", newline="") as fh:
                for rowno, row in enumerate(csv.reader(fh), 1):
                    for colno, cell in enumerate(row, 1):
                        if not cell.strip():
                            continue
                        count += 1
                        issues.extend(check_text(cell, f"{basename}:{rowno}:{colno}", mode="doc"))
            continue
        with io.open(path, encoding="utf-8-sig") as fh:
            for lineno, line in enumerate(fh, 1):
                line = line.rstrip("\r\n")
                if not line.strip():
                    continue
                count += 1
                issues.extend(check_text(line, f"{basename}:{lineno}", mode="doc"))
    return _summary(count, issues)


def _summary(count: int, issues: list[dict]) -> dict:
    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] == "warning"]
    return {
        "checked_texts": count,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "scope": "有限词典、占位与排版规则；业务语义及原文准确性需另行检查",
        "guarantees_zero_errors": False,
    }


def assert_clean(data: dict, *, skip: bool = False) -> list[str]:
    """生成链路调用：有 error 直接抛异常阻断；返回 warning 文案列表。"""
    if skip:
        return []
    result = proofread_data(data)
    if not result["ok"]:
        lines = [f"文字校对未通过（{result['error_count']} 处），已阻断生成："]
        for item in result["errors"][:20]:
            lines.append(f"  - [{item['kind']}] {item['location']}: {item['found']} → {item['suggestion']}")
        if result["error_count"] > 20:
            lines.append(f"  - …另有 {result['error_count'] - 20} 处，详见 proofread.py --input 输出")
        raise ValueError("\n".join(lines))
    return [f"[{i['kind']}] {i['location']}: {i['found']} → {i['suggestion']}"
            for i in result["warnings"]]


def main() -> int:
    ap = argparse.ArgumentParser(description="交付前文字校对：错别字 / 占位符 / 排版（零依赖）")
    ap.add_argument("--input", help="cases.json 路径")
    ap.add_argument("--text-files", nargs="*", default=[], help="校对规范 / 模板文档（只查错别字与标点排版）")
    ap.add_argument("--allow-warnings", action="store_true", help="仅打印摘要，不因警告返回非零")
    args = ap.parse_args()

    result = {"checked_texts": 0, "error_count": 0, "warning_count": 0,
              "ok": True, "errors": [], "warnings": []}
    if args.input:
        with io.open(args.input, encoding="utf-8-sig") as fh:
            result = proofread_data(json.load(fh))
    if args.text_files:
        extra = proofread_files(args.text_files)
        result["checked_texts"] += extra["checked_texts"]
        result["error_count"] += extra["error_count"]
        result["warning_count"] += extra["warning_count"]
        result["errors"].extend(extra["errors"])
        result["warnings"].extend(extra["warnings"])
        result["ok"] = result["error_count"] == 0
    if not args.input and not args.text_files:
        ap.error("至少指定 --input 或 --text-files")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["ok"]:
        return 2
    if result["warning_count"] and not args.allow_warnings:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
