"""Validate declared object/check coverage and step evidence, not PRD semantics."""
from __future__ import annotations

from design_validation import DesignValidationError, first, ids, issue


def coverage_enabled(data):
    marker = (data.get("meta") or {}).get("coverage_contract")
    present = "coverage_cells" in data or any(
        "coverage_scopes" in req for req in data.get("requirements", []))
    if marker is None and not present:
        return False
    if type(marker) is not int or marker != 1:
        raise DesignValidationError([issue("coverage_contract", "meta.coverage_contract",
                                          "声明覆盖矩阵时须设置整数 1；不得静默忽略已有矩阵")])
    return True


def validate_coverage(data, cases, tmps, requirements):
    if not coverage_enabled(data):
        return
    errors = []

    def fail(code, location, message):
        errors.append(issue(code, location, message))

    def text(value):
        return isinstance(value, str) and bool(value.strip())

    def dimension(value):
        return (isinstance(value, list) and bool(value) and all(text(v) for v in value)
                and len(value) == len(set(value)))

    scopes, expected = {}, set()
    for req in data["requirements"]:
        rid = first(req, "需求编号", "id", "requirement_id", "REQ")
        declarations = req.get("coverage_scopes")
        if not isinstance(declarations, list) or not declarations:
            fail("coverage_scope", str(rid) + ".coverage_scopes", "每条需求须从原文声明适用对象与检查项，不能从已有用例反推")
            continue
        for n, declaration in enumerate(declarations, 1):
            loc = f"{rid}.coverage_scopes[{n}]"
            if not isinstance(declaration, dict):
                fail("coverage_scope", loc, "覆盖范围须为对象")
                continue
            sid = declaration.get("id")
            if not text(sid) or sid in scopes:
                fail("coverage_scope", loc + ".id", "范围编号须非空且全局唯一")
                continue
            if not text(declaration.get("source")):
                fail("coverage_scope", loc + ".source", "须有原文章节/位置及规则原文或明确确认依据")
            objects, checks = declaration.get("objects"), declaration.get("checks")
            if not dimension(objects) or not dimension(checks):
                fail("coverage_scope", loc, "objects/checks 须为非空、无重复的文本数组")
                continue
            scopes[sid] = rid
            expected.update((sid, obj, check) for obj in objects for check in checks)

    cells = data.get("coverage_cells")
    if not isinstance(cells, list):
        fail("coverage_cells", "coverage_cells", "须显式提供逐对象/检查项的覆盖记录数组")
        cells = []
    case_map = {case["id"]: case for case in cases}
    tmp_map = {tmp["id"]: tmp for tmp in tmps}
    req_map = {req["id"]: req for req in requirements}
    red_map = {first(row, "编号", "id", "RT"): row for row in data.get("red_team", [])}
    seen = set()
    for n, cell in enumerate(cells, 1):
        loc = f"coverage_cells[{n}]"
        if not isinstance(cell, dict):
            fail("coverage_cell", loc, "覆盖记录须为对象")
            continue
        key = tuple(cell.get(field) for field in ("scope_id", "object", "check"))
        if not all(text(value) for value in key):
            fail("coverage_cell", loc, "须声明 scope_id、object 和 check")
            continue
        if key not in expected or key in seen:
            fail("coverage_cell", loc, "覆盖格未由原文范围声明，或同一覆盖格重复")
            continue
        seen.add(key)
        rid = scopes[key[0]]
        status = cell.get("status")
        evidence = cell.get("evidence", [])
        if not isinstance(evidence, list):
            fail("coverage_evidence", loc, "evidence 须为步骤证据数组")
        if status != "covered":
            if evidence:
                fail("coverage_evidence", loc, "待确认或不设计的覆盖格不得同时声明已承接步骤")
            if not text(cell.get("reason")):
                fail("coverage_disposition", loc, "待确认或不设计须说明具体原因")
            if status == "pending":
                if cell.get("red_team_id"):
                    fail("coverage_disposition", loc, "待确认与不设计不能混用")
                linked = set(req_map[rid].get("question_ids", []))
                linked.update(q for tmp in tmps if rid in ids(tmp["requirement_id"])
                              for q in tmp.get("question_ids", []))
                questions = cell.get("question_ids")
                if not dimension(questions) or set(questions) - linked:
                    fail("coverage_disposition", loc, "待确认须关联该需求或其 TMP 的有效疑点")
            elif status == "excluded":
                if cell.get("question_ids"):
                    fail("coverage_disposition", loc, "不设计与待确认不能混用")
                red_id = cell.get("red_team_id")
                red = red_map.get(red_id) if isinstance(red_id, str) else None
                if red is None or rid not in ids(first(red, "关联需求", "requirement_id", default="")):
                    fail("coverage_disposition", loc, "不设计须关联实际承接本需求的红队差集")
            else:
                fail("coverage_unbound", loc, "明确要求尚未承接；须补用例，不得仅以追溯率判定通过")
            continue
        if cell.get("question_ids") or cell.get("red_team_id"):
            fail("coverage_disposition", loc, "已承接格不能同时标记待确认或不设计")
        if not isinstance(evidence, list) or not evidence:
            fail("coverage_evidence", loc, "已承接须指向实际用例与步骤，标题或 TMP 编号不能代替断言")
            continue
        bindings = set()
        for m, binding in enumerate(evidence, 1):
            ref = f"{loc}.evidence[{m}]"
            if not isinstance(binding, dict) or not isinstance(binding.get("case_id"), str):
                fail("coverage_evidence", ref, "证据须包含 case_id 和从 1 开始的 steps 数组")
                continue
            case = case_map.get(binding["case_id"])
            if case is None:
                fail("coverage_evidence", ref, "引用的用例不存在")
                continue
            traced = {req_id for tid in case["testpoints"]
                      for req_id in ids(tmp_map[tid]["requirement_id"])}
            if rid not in traced:
                fail("coverage_evidence", ref, "用例的实际 TMP→REQ 路径未承接本覆盖范围")
            steps = binding.get("steps")
            if (not isinstance(steps, list) or not steps
                    or any(type(step) is not int or not 1 <= step <= len(case["steps"]) for step in steps)):
                fail("coverage_evidence", ref, "证据须引用实际存在的步骤位置，不接受布尔值或空步骤")
                continue
            for step in steps:
                edge = (case["id"], step)
                if edge in bindings:
                    fail("coverage_evidence", ref, "同一覆盖格的步骤证据重复")
                bindings.add(edge)
    for sid, obj, check in sorted(expected - seen):
        fail("coverage_missing", f"{sid} / {obj} / {check}", "已声明的对象/检查项没有覆盖处置，禁止静默漏项")
    if errors:
        raise DesignValidationError(errors)


def coverage_summary(data):
    if not coverage_enabled(data):
        return {"mode": "legacy_not_checked", "notice": "未提供原文覆盖矩阵；已有需求/TMP 关联率不能证明逐对象、逐检查项完整。"}
    cells = data["coverage_cells"]
    counts = {status: sum(cell["status"] == status for cell in cells)
              for status in ("covered", "pending", "excluded")}
    return {"mode": "declared_scope_evidence", "declared_cells": len(cells),
            "bound_cells": counts["covered"], "pending_cells": counts["pending"],
            "excluded_cells": counts["excluded"],
            "binding_rate": round(100 * counts["covered"] / len(cells), 1) if cells else None,
            "notice": "仅验证已声明范围的逐格处置、追溯和步骤引用；原文提取完整性、通用规则适用性及动作/断言语义须对照原文自检，不代表测试执行或业务全覆盖。"}
