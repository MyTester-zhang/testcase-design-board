"""Shared blocking validation and evidence-based combination accounting (stdlib)."""
from __future__ import annotations

import json
import math
import re

VALID_UNCOVERED_REASONS = (
    "判定表化简", "需求未定义", "环境不可构造", "成本高于收益",
    "外部依赖不可控", "范围外", "风险已接受",
)


def is_pending(record):
    return record.get("design_status") == "待确认"


class DesignValidationError(ValueError):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("交付校验未通过，已阻断生成：\n" + "\n".join(
            f"  - [{e['code']}] {e['location']}: {e['message']}" for e in errors))


def issue(code, location, message):
    return {"severity": "error", "code": code, "location": location, "message": message}


def first(raw, *keys, default=None):
    for key in keys:
        if key in raw:
            return raw[key]
    return default


def ids(value):
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v for v in re.split(r"[、,，;；/\s]+", str(value or "")) if v]


def validate_shape(data):
    errors = []
    if not isinstance(data, dict):
        raise DesignValidationError([issue("shape", "$", "输入必须是 JSON 对象")])
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        errors.append(issue("schema_version", "schema_version", "正式导出只接受显式 schema_version: 1；旧数据先运行迁移脚本"))
    for key in ("requirements", "tmps", "cases", "open_questions"):
        if key not in data:
            errors.append(issue("manifest_required", key, "新 schema 必须显式提供此数组；没有记录时填 []"))
    for key in ("cases", "tmps", "requirements", "open_questions", "red_team", "reviews", "rework"):
        records = data.get(key, [])
        if not isinstance(records, list):
            errors.append(issue("shape", key, "必须是对象数组"))
            continue
        for index, raw in enumerate(records, 1):
            loc = f"{key}[{index}]"
            if not isinstance(raw, dict):
                errors.append(issue("shape", loc, "必须是对象，不能静默丢弃"))
                continue
            text_keys = {
                "cases": ("用例编号", "case_id", "Case ID", "用例标题", "测试标题", "title",
                          "所属模块", "模块", "module", "优先级", "priority", "用例类型", "case_type",
                          "执行结果", "测试结果", "result", "_requirement_id", "关联需求ID",
                          "_order_requirement_id"),
                "tmps": ("要点编号", "id", "tmp_id", "编号", "测试要点", "point", "title", "要点"),
                "requirements": ("需求编号", "id", "requirement_id", "REQ", "需求条目", "title"),
                "open_questions": ("id", "编号", "question", "疑点"),
            }.get(key, ())
            for field in text_keys:
                if field in raw and not isinstance(raw[field], str):
                    errors.append(issue("shape", loc + "." + field, "必须是文本"))
            if key in ("tmps", "requirements"):
                for field in ("所属模块", "模块", "module", "优先级", "priority", "设计状态", "design_status",
                              "校验方向", "direction", "设计方法", "method"):
                    if field in raw and not isinstance(raw[field], str):
                        errors.append(issue("shape", loc + "." + field, "必须是文本"))
            id_keys = {
                "cases": ("用例编号", "case_id", "Case ID"),
                "tmps": ("要点编号", "id", "tmp_id", "编号"),
                "requirements": ("需求编号", "id", "requirement_id", "REQ"),
                "open_questions": ("id", "编号"),
            }.get(key, ())
            declared_ids = [raw[k].strip() for k in id_keys if isinstance(raw.get(k), str)]
            if len(set(declared_ids)) > 1:
                errors.append(issue("alias_conflict", loc, "同一编号的不同别名声明冲突"))
            if key == "tmps":
                for field in ("条件桩数", "condition_stubs", "条件数", "动作桩数", "action_stubs", "动作数"):
                    value = raw.get(field)
                    if value not in (None, "") and (isinstance(value, bool) or
                            not re.fullmatch(r"[1-9]\d*", str(value))):
                        errors.append(issue("shape", loc + "." + field, "须为正整数"))
            # IDs and links must be checked before normalization deduplicates/falls back.
            link_groups = {
                "cases": [("_testpoints", "_testpoint", "关联测试点")],
                "tmps": [("关联用例", "case_ids"), ("关联需求", "requirement_id", "关联需求ID"),
                         ("关联疑点", "question_ids")],
                "requirements": [("关联TMP", "tmp_ids"), ("关联疑点", "question_ids")],
            }.get(key, [])
            for group in link_groups:
                supplied = []
                for name in group:
                    if name not in raw:
                        continue
                    value = raw[name]
                    if not isinstance(value, (str, list)) or (isinstance(value, list) and
                            any(not isinstance(v, str) or not v.strip() for v in value)):
                        errors.append(issue("shape", loc + "." + name, "关联编号须为非空字符串或字符串数组"))
                        continue
                    links = ids(value)
                    if len(links) != len(set(links)):
                        errors.append(issue("duplicate_link", loc + "." + name, "关联编号重复"))
                    supplied.append(set(links))
                if supplied and any(s != supplied[0] for s in supplied):
                    errors.append(issue("alias_conflict", loc, "同一关联字段的不同别名声明冲突"))
            if key == "cases":
                for field in ("steps", "preconditions", "_testpoints"):
                    if not isinstance(raw.get(field), list):
                        errors.append(issue("shape", loc + "." + field, "新 schema 必须显式提供数组；旧文本字段先迁移"))
                if isinstance(raw.get("steps"), list):
                    for n, step in enumerate(raw["steps"], 1):
                        for field in ("step", "expected"):
                            value = step.get(field) if isinstance(step, dict) else None
                            if not isinstance(value, str) or not value.strip():
                                errors.append(issue("required_step", f"{loc}.steps[{n}].{field}",
                                                    "步骤动作和预期结果均须为非空文本"))
                if "preconditions" in raw and (not isinstance(raw["preconditions"], list) or
                        any(not isinstance(v, str) or not v.strip() for v in raw["preconditions"])):
                    errors.append(issue("shape", loc + ".preconditions", "须为非空文本数组；无前提时可用空数组"))
    if errors:
        raise DesignValidationError(errors)


def combination_stats(tmp):
    """No inferred 2^n or case-count numerator; don't enumerate the Cartesian product."""
    if tmp.get("design_status") == "待确认":
        return 0, 0, "待确认"
    model = tmp.get("combination_model")
    applicable = model is not None or tmp.get("condition_stubs") is not None or "判定表" in (tmp.get("method") or "")
    if model is None:
        return (None, None, "未核算") if applicable else (0, 0, "")
    loc = f"{tmp.get('id', 'TMP')}.组合模型"
    errors = []
    def fail(message):
        errors.append(issue("combination", loc, message))
    if not isinstance(model, dict):
        raise DesignValidationError([issue("combination", loc, "必须是对象")])
    if "条件域" not in model:
        # A partial design can honestly remain unknown. Still reject broken
        # supplied shapes/references; no tuple can be verified without domains.
        for key in ("用例组合", "排除组合"):
            if key not in model:
                continue
            records = model[key]
            if not isinstance(records, list):
                fail(f"{key}须为对象数组")
                continue
            for item in records:
                if not isinstance(item, dict) or not isinstance(item.get("取值"), dict):
                    fail(f"{key}条目须包含取值对象")
                elif key == "用例组合" and item.get("用例编号") not in tmp.get("case_ids", []):
                    fail("组合关联不存在或未承接当前 TMP 的用例")
                elif key == "排除组合" and not isinstance(item.get("依据"), str):
                    fail("排除组合缺少依据")
        if errors:
            raise DesignValidationError(errors)
        return None, None, "未核算"
    domains = model.get("条件域")
    mappings = model.get("用例组合")
    exclusions = model.get("排除组合", [])
    if not isinstance(domains, dict) or not domains:
        fail("条件域必须是非空对象，逐一列出条件及全部取值")
        raise DesignValidationError(errors)
    def token(value):
        if not isinstance(value, (str, bool, int, float)) or isinstance(value, float) and not math.isfinite(value):
            raise ValueError("取值只支持有限数字、布尔或字符串")
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    sets = {}
    for name, values in domains.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(values, list) or not values:
            fail("每个条件须有非空名称和非空取值数组")
            continue
        try:
            encoded = [token(v) for v in values]
            if len(encoded) != len(set(encoded)):
                fail(f"条件 {name} 的取值重复")
            sets[name] = set(encoded)
        except ValueError as exc:
            fail(str(exc))
    stubs = tmp.get("condition_stubs")
    if stubs is not None and stubs != len(domains):
        fail("条件桩数与条件域数量不一致")
    if errors:
        raise DesignValidationError(errors)
    def assignment(raw):
        if not isinstance(raw, dict) or set(raw) != set(domains):
            fail("每个组合必须完整列出所有条件，不支持省略或通配符")
            return None
        try:
            result = tuple(token(raw[k]) for k in domains)
            if any(v not in sets[k] for k, v in zip(domains, result)):
                fail("组合取值不在条件域中")
                return None
            return result
        except ValueError as exc:
            fail(str(exc))
            return None
    if not isinstance(exclusions, list):
        fail("排除组合须为对象数组")
        exclusions = []
    excluded = set()
    for item in exclusions:
        if not isinstance(item, dict) or not isinstance(item.get("依据"), str) or not item["依据"].strip():
            fail("每个排除组合必须写明非空依据；未执行或环境缺失不能缩小分母")
            continue
        value = assignment(item.get("取值"))
        if value in excluded:
            fail("排除组合重复")
        if value is not None:
            excluded.add(value)
    total = math.prod(len(v) for v in sets.values()) - len(excluded)
    if total <= 0:
        fail("所有组合均被排除，无法计算覆盖率；请改为不适用并说明范围")
    covered = set()
    seen = set()
    if "用例组合" in model and not isinstance(mappings, list):
        fail("用例组合须为对象数组")
        mappings = []
    for item in mappings or []:
        if not isinstance(item, dict):
            fail("用例组合条目须为对象")
            continue
        cid = item.get("用例编号")
        if not isinstance(cid, str) or not cid.strip():
            fail("组合映射的用例编号须为非空文本")
            continue
        if cid not in tmp.get("design_case_ids", tmp.get("case_ids", [])):
            fail(f"组合关联不存在或未承接当前 TMP 的用例: {cid}")
        value = assignment(item.get("取值"))
        if value is None:
            continue
        if value in excluded:
            fail("用例映射到了已排除组合")
        edge = (cid, value)
        if edge in seen:
            fail("同一用例与组合的关联重复")
        seen.add(edge)
        covered.add(value)
    if errors:
        raise DesignValidationError(errors)
    if mappings is None:
        return None, None, "未核算"
    count = len(covered)
    return total, count, f"{count}/{total}（{round(count * 100 / total)}%）"


def validate_design(data, cases, tmps, requirements, *, scope="cases"):
    errors = []
    def fail(code, loc, text):
        errors.append(issue(code, loc, text))
    if scope not in ("cases", "testpoints"):
        fail("scope", "scope", "仅支持完整用例或仅测试要点校验")
    if scope == "testpoints" and cases:
        fail("scope", "cases", "仅测试要点校验不能携带用例")
    groups = [("cases", cases), ("tmps", tmps), ("requirements", requirements)]
    for name, records in groups:
        known = set()
        for index, record in enumerate(records, 1):
            rid = record.get("id", "")
            if not rid:
                fail("required_id", f"{name}[{index}]", "缺少编号")
            elif rid in known:
                fail("duplicate_id", name, f"编号存在重复: {rid}")
            known.add(rid)
    cids, tids, rids = ({r["id"] for r in records} for _, records in groups)
    if not requirements:
        fail("empty_requirements", "requirements", "需求清单不能为空；规则未明确时列出需求并关联有效疑点")
    question_ids = set()
    for index, q in enumerate(data.get("open_questions", []), 1):
        qid = first(q, "id", "编号", default="")
        if not isinstance(qid, str) or not qid.strip() or qid in question_ids:
            fail("question_id", f"open_questions[{index}]", "疑点编号为空或重复")
        elif not str(first(q, "question", "疑点", default="") or "").strip():
            fail("required_question", qid, "疑点正文为空")
        else:
            question_ids.add(qid)
    for record in tmps + requirements:
        loc = record["id"]
        status = record.get("design_status", "已设计")
        refs = record.get("question_ids", [])
        if status not in ("已设计", "待确认"):
            fail("design_status", loc, "设计状态只能是已设计或待确认")
        if set(refs) - question_ids or status == "待确认" and not refs:
            fail("question_ref", loc, "待确认项须关联有效疑点，所有疑点引用须存在")
        if status == "待确认" and record.get("case_ids"):
            fail("pending_cases", loc, "待确认项不能同时声明已设计用例")
    for case in cases:
        for key in ("title", "module", "priority"):
            if not case.get(key):
                fail("required_case", case["id"], f"缺少关键字段 {key}")
        if case.get("priority") not in ("P0", "P1", "P2", "P3"):
            fail("priority", case["id"], "优先级非法")
        if case.get("case_type") not in ("功能用例", "端到端用例"):
            fail("case_type", case["id"], "用例类型非法")
        if not case["steps"] or any(not s["step"] or not s["expected"] for s in case["steps"]):
            fail("required_step", case["id"], "没有完整的步骤动作与预期结果")
        results = [case.get("result")] + [s.get("_result_raw") for s in case["steps"]]
        if any(r and r not in ("NOT RUN", "PASS", "FAIL", "BLOCK") for r in results):
            fail("execution_result", case["id"], "执行结果非法，禁止静默替换")
        if case["testpoints"] and set(case["testpoints"]) - tids:
            fail("dangling_link", case["id"], "关联了不存在的 TMP")
        if not case["testpoints"]:
            fail("missing_link", case["id"], "用例未关联任何 TMP")
        if case.get("_requirement_id") and set(ids(case["_requirement_id"])) - rids:
            fail("dangling_link", case["id"], "关联了不存在的需求")
        traced = {rid for t in tmps if t["id"] in case["testpoints"] for rid in ids(t["requirement_id"])}
        if case.get("_requirement_id") and set(ids(case["_requirement_id"])) - traced:
            fail("trace_conflict", case["id"], "用例直接关联需求与 TMP 追溯路径不一致")
    for tmp in tmps:
        for key in ("point", "module", "direction", "method", "priority"):
            if not tmp.get(key):
                fail("required_tmp", tmp["id"], f"缺少关键字段 {key}")
        if tmp.get("priority") not in ("P0", "P1", "P2", "P3"):
            fail("priority", tmp["id"], "优先级非法")
        if tmp.get("direction") not in ("正向", "负向"):
            fail("direction", tmp["id"], "校验方向非法")
        if not tmp["requirement_id"]:
            fail("missing_link", tmp["id"], "TMP 缺少关联需求")
        if set(tmp["case_ids"]) - cids:
            fail("dangling_link", tmp["id"], "关联了不存在的用例")
        if scope == "cases" and not is_pending(tmp) and not tmp["case_ids"]:
            fail("missing_link", tmp["id"], "已设计 TMP 未承接任何用例")
        if set(ids(tmp["requirement_id"])) - rids:
            fail("dangling_link", tmp["id"], "关联了需求清单里没有的需求编号")
        # An absent reverse list can be derived. An explicitly empty list is a declaration.
        if tmp.get("_explicit_case_links"):
            reverse = {c["id"] for c in cases if tmp["id"] in c["testpoints"]}
            if set(tmp["case_ids"]) != reverse:
                fail("trace_conflict", tmp["id"], "TMP 与用例的双向关联不一致")
        try:
            tmp["_combo_stats"] = combination_stats(tmp)
        except DesignValidationError as exc:
            errors.extend(exc.errors)
    no_test_reqs = set()
    for item in data.get("red_team", []):
        req_id = first(item, "关联需求", "requirement_id", "req", default="")
        scenario = first(item, "场景描述", "场景", "scenario", "title", default="")
        rationale = first(item, "判定依据", "理由", "为什么不测", "rationale", default="")
        reason = first(item, "未测原因", "reason", "reason_type", default="")
        rt_id = first(item, "编号", "id", "RT", default="")
        risk = first(item, "风险等级", "风险", "risk", default="")
        if (isinstance(req_id, str) and req_id.strip() and isinstance(rt_id, str) and rt_id.strip()
                and isinstance(scenario, str) and scenario.strip() and isinstance(rationale, str) and rationale.strip()
                and reason in VALID_UNCOVERED_REASONS and risk in ("高", "中", "低")):
            no_test_reqs.update(ids(req_id))
    for req in requirements:
        if not req.get("title"):
            fail("required_requirement", req["id"], "需求条目正文为空")
        if set(req["tmp_ids"]) - tids:
            fail("dangling_link", req["id"], "关联了不存在的 TMP")
        if req.get("_explicit_tmp_links"):
            reverse = {t["id"] for t in tmps if req["id"] in ids(t["requirement_id"])}
            if set(req["tmp_ids"]) != reverse:
                fail("trace_conflict", req["id"], "需求与 TMP 的双向关联不一致")
        if not req["tmp_ids"] and not is_pending(req) and req["id"] not in no_test_reqs:
            fail("missing_link", req["id"], "需求未关联 TMP；请补设计、关联有效疑点或提供完整的不测依据")
    for item in data.get("red_team", []):
        for names, known in ((("关联需求", "requirement_id"), rids), (("关联TMP", "tmp_id"), tids)):
            if set(ids(first(item, *names, default=""))) - known:
                fail("dangling_link", str(first(item, "编号", "id", default="red_team")), "差集引用不存在的需求或 TMP")
    if errors:
        raise DesignValidationError(errors)
