#!/usr/bin/env python3
"""Adaptation-10 regression: real exports, full proofreading, stdlib only."""
import copy
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

import build_testcase_workbook as B
import export_feishu_rows as F
from case_contract import compose_title, precondition_cell, title_scope, validate_export_sheet
from coverage_contract import coverage_summary
from design_validation import DesignValidationError
from selftest import base_data

NS = {"s": B.MAIN_NS}


def sample():
    d = base_data()
    d["meta"]["title_contract"] = 1
    for requirement, page in zip(d["requirements"], ("结算", "券管理")):
        requirement["title_locations"] = [{"menu":"营销", "page_module":page}]
    for c in d["cases"]:
        c["_title_path"] = {"kind":"functional", "menu":"营销",
            "page_module":"结算" if c["_testpoints"] == ["TMP-001"] else "券管理",
            "element":"优惠券", "testpoint":c["用例标题"]}
    refresh(d)
    return d


def coverage_sample():
    """Synthetic requirement with three explicit object branches, not user data."""
    d = {"schema_version": 1,
         "meta": {"requirement": "虚构条目查询", "title_contract": 1,
                  "source_order_contract": 1, "coverage_contract": 1},
         "requirements": [{"需求编号": "REQ-001", "需求条目": "三类条目均可按名称查询并显示名称",
             "所属模块": "条目查询", "优先级": "P1", "来源章节": "二、条目查询", "章节顺序": 2, "条目顺序": 1,
             "coverage_scopes": [{"id": "SCOPE-001", "source": "虚构需求 §2：甲类、乙类、丙类条目均可按名称查询并显示名称",
                 "objects": ["甲类条目", "乙类条目", "丙类条目"], "checks": ["按名称查询", "显示名称"]}]}],
         "tmps": [], "cases": [], "open_questions": [], "coverage_cells": []}
    for n, label in enumerate(("甲", "乙", "丙"), 1):
        cid, tid = f"TC-{n:03d}", f"TMP-{n:03d}"
        obj, name = label + "类条目", "演示" + label
        point = obj + "按名称查询后显示匹配名称"
        d["tmps"].append({"要点编号": tid, "测试要点": point, "所属模块": "条目查询", "校验方向": "正向",
            "设计方法": "等价类", "优先级": "P1", "关联需求": ["REQ-001"], "关联用例": [cid]})
        d["cases"].append({"用例编号": cid, "用例标题": point, "所属模块": "条目查询", "优先级": "P1",
            "用例类型": "功能用例", "_order_requirement_id": "REQ-001", "_polarity": "正向", "_testpoints": [tid],
            "_title_path": {"kind": "no_element", "testpoint": point},
            "preconditions": [obj + "存在名称为" + name + "的记录"],
            "steps": [{"step": "在" + obj + "搜索框输入" + name + "并查询", "expected": "查询结果包含" + name},
                      {"step": "查看" + name + "的名称", "expected": "名称显示为" + name}]})
        for step, check in enumerate(("按名称查询", "显示名称"), 1):
            d["coverage_cells"].append({"scope_id": "SCOPE-001", "object": obj, "check": check,
                "status": "covered", "evidence": [{"case_id": cid, "steps": [step]}]})
    return d


def refresh(d):
    for c in d["cases"]:
        c["用例标题"] = compose_title(c["_title_path"], title_scope(d), c["用例类型"])


def number_in_row_order(d):
    mapping={c["用例编号"]:f"TC-{i:03d}" for i,c in enumerate(d["cases"],1)}
    for c in d["cases"]:
        c["用例编号"]=mapping[c["用例编号"]]
    for tmp in d["tmps"]:
        tmp["关联用例"]=[mapping.get(cid,cid) for cid in tmp["关联用例"]]


def module_order_sample():
    """PRD order A1, B1, A2; final case blocks must be A1, A2, B1, E2E."""
    d=sample()
    d["meta"]["source_order_contract"]=1
    d["requirements"][0].update({"来源章节":"一、领券抵扣","章节顺序":1,"条目顺序":1})
    d["requirements"][1].update({"来源章节":"二、券账户状态","章节顺序":2,"条目顺序":1,
                                  "所属模块":"券账户"})
    d["tmps"][1]["所属模块"]="券账户"
    d["cases"][2]["所属模块"]="券账户"
    for c,rid in zip(d["cases"],("REQ-001","REQ-001","REQ-002")):
        c["_order_requirement_id"]=rid
    d["requirements"].append({"需求编号":"REQ-003","需求条目":"订单101元时优惠券抵扣10元",
        "所属模块":"优惠券","优先级":"P1","来源章节":"三、抵扣补充规则","章节顺序":3,
        "条目顺序":1,"title_locations":[{"menu":"营销","page_module":"结算"}]})
    later=copy.deepcopy(d["cases"][0])
    later.update({"用例编号":"TC-004","_testpoints":["TMP-003"],"_order_requirement_id":"REQ-003"})
    later["_title_path"]["testpoint"]="订单金额101元时抵扣10元"
    later["steps"]=[{"step":"结算页选择满100减10元券抵扣101元订单","expected":"应付金额显示91元"}]
    d["tmps"].append({"要点编号":"TMP-003","测试要点":"订单101元时按面额抵扣10元",
        "所属模块":"优惠券","校验方向":"正向","设计方法":"边界值","优先级":"P1",
        "关联需求":["REQ-003"],"关联用例":["TC-004"]})
    e2e=copy.deepcopy(d["cases"][0])
    e2e.update({"用例编号":"TC-005","用例类型":"端到端用例","所属模块":"端到端流程",
                "_testpoints":["TMP-004"],"_order_requirement_id":"REQ-001"})
    e2e["_title_path"]={"kind":"e2e","menus":["营销"],"flow":"领券至结算",
                         "testpoint":"抵扣后券账户状态更新"}
    e2e["steps"]=[{"step":"在结算中使用领取的优惠券提交订单","expected":"应付金额显示90元"},
                  {"step":"回查券账户中该券状态","expected":"该券状态显示已使用"}]
    d["tmps"].append({"要点编号":"TMP-004","测试要点":"结算使用优惠券后券账户状态更新",
        "所属模块":"端到端流程","校验方向":"正向","设计方法":"流程法","优先级":"P1",
        "关联需求":["REQ-001","REQ-002"],"关联用例":["TC-005"]})
    d["cases"].extend([later,e2e])
    refresh(d)
    return d


class ContractTests(unittest.TestCase):
    def blocked(self, d, code):
        for export in (lambda: B.prepare_design(d), lambda: F.build(d,None,"")):
            with self.assertRaises(DesignValidationError) as caught:
                export()
            self.assertIn(code, [e["code"] for e in caught.exception.errors])
            self.assertTrue(all(e["location"] for e in caught.exception.errors))

    def test_scope_coverage_blocks_missing_object_despite_full_req_tmp_links(self):
        d = coverage_sample()
        d["cases"] = d["cases"][:1]
        d["tmps"] = d["tmps"][:1]
        d["coverage_cells"] = d["coverage_cells"][:2]
        cases = [B.normalize_case(c) for c in d["cases"]]
        tmps = B.collect_tmps(d, cases)
        reqs = B.collect_requirements(d, tmps, cases)
        self.assertEqual(B.requirement_coverage(reqs, tmps)["rate"], 100)
        self.blocked(d, "coverage_missing")
        with self.assertRaises(DesignValidationError) as caught:
            B.prepare_design(d, skip_proofread=True)
        missing = [e["location"] for e in caught.exception.errors if e["code"] == "coverage_missing"]
        self.assertEqual(len(missing), 4)
        self.assertTrue(any("乙类条目" in loc for loc in missing))
        self.assertTrue(any("丙类条目" in loc for loc in missing))

    def test_scope_coverage_real_xlsx_online_and_legacy_summary(self):
        d = coverage_sample()
        online = F.build(d, None, "")
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "coverage.xlsx"
            result = B.build(d, str(output), None)
            self.assertEqual(result["coverage"]["scope_evidence"], online["coverage"]["scope_evidence"])
            self.assertEqual(result["coverage"]["scope_evidence"]["bound_cells"], 6)
            self.assertEqual(result["sheets"], ["测试用例"])
            self.assertEqual(len(result["fields"]), 9)
        legacy = sample()
        self.assertEqual(F.build(legacy, None, "")["coverage"]["scope_evidence"]["mode"], "legacy_not_checked")

    def test_scope_coverage_validates_declarations_and_cannot_drop_marker(self):
        mutations = [
            (lambda d: d["meta"].pop("coverage_contract"), "coverage_contract"),
            (lambda d: d["meta"].update(coverage_contract=True), "coverage_contract"),
            (lambda d: d["requirements"][0].pop("coverage_scopes"), "coverage_scope"),
            (lambda d: d["requirements"][0]["coverage_scopes"][0].update(source=""), "coverage_scope"),
            (lambda d: d["requirements"][0]["coverage_scopes"][0].update(objects=["甲类条目", "甲类条目"]), "coverage_scope"),
            (lambda d: d["requirements"][0]["coverage_scopes"].append(copy.deepcopy(d["requirements"][0]["coverage_scopes"][0])), "coverage_scope"),
            (lambda d: d.update(coverage_cells=None), "coverage_cells"),
            (lambda d: d["coverage_cells"].append(copy.deepcopy(d["coverage_cells"][0])), "coverage_cell"),
            (lambda d: d["coverage_cells"][0].update(object="未知条目"), "coverage_cell"),
            (lambda d: d["coverage_cells"][0].update(status="uncovered"), "coverage_unbound"),
        ]
        for mutate, code in mutations:
            with self.subTest(code=code, mutate=mutate):
                d = coverage_sample()
                mutate(d)
                self.blocked(d, code)

    def test_scope_coverage_requires_real_step_evidence_and_trace(self):
        mutations = [
            [], [{"case_id": "TC-999", "steps": [1]}],
            [{"case_id": "TC-001", "steps": []}], [{"case_id": "TC-001", "steps": [0]}],
            [{"case_id": "TC-001", "steps": [3]}], [{"case_id": "TC-001", "steps": [True]}],
            [{"case_id": "TC-001", "steps": [1, 1]}],
        ]
        for evidence in mutations:
            with self.subTest(evidence=evidence):
                d = coverage_sample()
                d["coverage_cells"][0]["evidence"] = evidence
                self.blocked(d, "coverage_evidence")
        d = coverage_sample()
        other = copy.deepcopy(d["requirements"][0])
        other.update(需求编号="REQ-002", 需求条目="另一类条目可查询", 条目顺序=2)
        other["coverage_scopes"][0].update(id="SCOPE-002", objects=["丁类条目"], checks=["按名称查询"])
        d["requirements"].append(other)
        # A legitimate second REQ/TMP path does not allow using REQ-001 evidence for it.
        d["tmps"][2]["关联需求"] = ["REQ-002"]
        d["cases"][2]["_order_requirement_id"] = "REQ-002"
        d["coverage_cells"] = d["coverage_cells"][:4] + [dict(
            scope_id="SCOPE-001", object="丙类条目", check=check, status="covered",
            evidence=[{"case_id": "TC-001", "steps": [1]}]) for check in ("按名称查询", "显示名称")]
        d["coverage_cells"].append(dict(scope_id="SCOPE-002", object="丁类条目", check="按名称查询",
            status="covered", evidence=[{"case_id": "TC-001", "steps": [1]}]))
        self.blocked(d, "coverage_evidence")

    def test_scope_coverage_pending_excluded_remain_in_denominator(self):
        d = coverage_sample()
        d["cases"] = d["cases"][:1]
        d["tmps"] = d["tmps"][:2]
        d["tmps"][1].update(设计状态="待确认", 关联疑点=["Q001"], 关联用例=[])
        d["open_questions"] = [{"id": "Q001", "question": "乙类条目的查询范围尚未明确"}]
        d["red_team"] = [{"编号": "RT-001", "场景描述": "丙类条目的查询与名称展示",
            "所属模块": "条目查询", "未测原因": "范围外", "关联需求": "REQ-001",
            "风险等级": "低", "判定依据": "虚构任务本轮明确排除丙类条目", "处置建议": "后续纳入范围时补设计"}]
        for cell in d["coverage_cells"][2:]:
            cell.pop("evidence")
            if cell["object"] == "乙类条目":
                cell.update(status="pending", reason="查询范围未明确", question_ids=["Q001"])
            else:
                cell.update(status="excluded", reason="本轮明确排除丙类条目", red_team_id="RT-001")
        B.prepare_design(d)
        summary = coverage_summary(d)
        self.assertEqual([summary[key] for key in ("declared_cells", "bound_cells", "pending_cells", "excluded_cells")], [6, 2, 2, 2])
        self.assertEqual(summary["binding_rate"], 33.3)
        for field in ("question_ids", "reason"):
            bad = copy.deepcopy(d)
            bad["coverage_cells"][2].pop(field)
            self.blocked(bad, "coverage_disposition")
        bad = copy.deepcopy(d)
        bad["coverage_cells"][4]["red_team_id"] = "RT-999"
        self.blocked(bad, "coverage_disposition")

    def test_scope_coverage_missing_cells_protect_existing_output(self):
        d = coverage_sample()
        d["coverage_cells"].pop()
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "keep.xlsx"
            output.write_bytes(b"previous workbook")
            with self.assertRaises(DesignValidationError):
                B.build(d, str(output), None, skip_proofread=True)
            self.assertEqual(output.read_bytes(), b"previous workbook")

    def test_scope_coverage_expands_only_declared_applicable_pairs(self):
        d = coverage_sample()
        # A document can require two checks for A/C, but only querying for B.
        scope = d["requirements"][0]["coverage_scopes"][0]
        scope["objects"] = ["甲类条目", "丙类条目"]
        d["requirements"][0]["coverage_scopes"].append({"id": "SCOPE-002",
            "source": "虚构需求补充：乙类条目本轮只要求按名称查询", "objects": ["乙类条目"], "checks": ["按名称查询"]})
        d["coverage_cells"] = [cell for cell in d["coverage_cells"]
                               if not (cell["object"] == "乙类条目" and cell["check"] == "显示名称")]
        for cell in d["coverage_cells"]:
            if cell["object"] == "乙类条目":
                cell["scope_id"] = "SCOPE-002"
        B.prepare_design(d)
        self.assertEqual(coverage_summary(d)["declared_cells"], 5)

    def test_requirement_scope_and_case_count_independence(self):
        d=sample()
        title=d["cases"][0]["用例标题"]
        self.assertTrue(title.startswith("结算_优惠券_"))
        d["requirements"].append({"需求编号":"REQ-003", "需求条目":"仓储库存可见范围待确认",
            "所属模块":"仓储", "设计状态":"待确认", "关联疑点":["Q001"],
            "title_locations":[{"menu":"仓储","page_module":"库存"}]})
        d["open_questions"]=[{"id":"Q001","question":"库存可见范围是什么","impact":"REQ-003"}]
        refresh(d)
        self.assertEqual(B.prepare_design(d)[0][0]["title"], "营销_"+title)
        extra=copy.deepcopy(d["cases"][0])
        extra["用例编号"]="TC-004"
        extra["_title_path"]["testpoint"]="订单金额100.01元时抵扣10元"
        d["cases"].append(extra)
        d["tmps"][0]["关联用例"].append("TC-004")
        refresh(d)
        self.assertEqual(B.prepare_design(d)[0][0]["title"],"营销_"+title)

    def test_all_menu_page_cardinalities(self):
        p={"menu":"营销","page_module":"结算","element":"券","testpoint":"金额100元抵扣10元"}
        fixtures=[
            ({"营销":{"结算"}},"券_金额100元抵扣10元"),
            ({"营销":{"结算","券管理"}},"结算_券_金额100元抵扣10元"),
            ({"营销":{"结算"},"订单":{"列表","详情"}},"营销_券_金额100元抵扣10元"),
            ({"营销":{"结算","券管理"},"订单":{"列表"}},"营销_结算_券_金额100元抵扣10元")]
        for scope,expected in fixtures:
            self.assertEqual(compose_title(p,scope,"功能用例"),expected)

    def test_missing_layers_no_element_and_literal_underscore(self):
        self.assertEqual(compose_title({"kind":"no_element","testpoint":"库存同步空增量后库存保持20"},{},"功能用例"),
                         "库存同步空增量后库存保持20")
        self.assertEqual(compose_title({"kind":"no_element","page_module":"详情","testpoint":"未登录时返回401"},
                                      {"":{"列表","详情"}},"功能用例"),"详情_未登录时返回401")
        self.assertEqual(compose_title({"element":"order_id","testpoint":"值为A_B时原样保存"},{},"功能用例"),
                         r"order\_id_值为A\_B时原样保存")

    def test_cross_menu_e2e_and_linked_requirements(self):
        d=sample()
        d["requirements"][1]["title_locations"]=[{"menu":"订单","page_module":"详情"}]
        d["tmps"][1]["关联需求"]=["REQ-001","REQ-002"]
        c=d["cases"][2]
        c["_title_path"]={"kind":"cross_menu","menus":["营销","订单"],"flow":"领券至下单","testpoint":"过期券被拒绝"}
        refresh(d)
        B.prepare_design(d)
        self.assertEqual(c["用例标题"],"领券至下单_过期券被拒绝")
        c["用例类型"]="端到端用例"
        c["_title_path"]["kind"]="e2e"
        refresh(d)
        B.prepare_design(d)
        c["_title_path"]["element"]="虚构元素"
        self.blocked(d,"title_path")
        d=sample()
        d["cases"][0]["_title_path"]["page_module"]="券管理"
        refresh(d)
        self.blocked(d,"title_path")

    def test_new_design_cases_follow_requirement_source_order(self):
        d=module_order_sample()
        # Following global chapter order interleaves functional module A/B/A.
        self.blocked(d,"source_order")
        d["cases"]=[d["cases"][0],d["cases"][1],d["cases"][3],d["cases"][2],d["cases"][4]]
        number_in_row_order(d)
        cases,_,warnings=B.prepare_design(d)
        self.assertEqual([c["module"] for c in cases],["优惠券","优惠券","优惠券","券账户","端到端流程"])
        self.assertEqual(B.source_order_summary(d)["mode"],"module_grouped_source_order")
        online=F.build(d,None,"")
        self.assertEqual([row[0] for row in online["sheets"][0]["rows"][1:] if row[0]],
                         ["TC-001","TC-002","TC-003","TC-004","TC-005"])
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/"source-order.xlsx"
            info=B.build(d,str(output),None)
            self.assertEqual(info["case_ordering"]["mode"],"module_grouped_source_order")
            with zipfile.ZipFile(output) as z:
                root=ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
            first_cells=[]
            for row in root.findall("s:sheetData/s:row",NS)[1:]:
                cells={c.get("r").rstrip("0123456789"):"".join(t.text or "" for t in c.findall(".//s:t",NS))
                       for c in row.findall("s:c",NS)}
                if cells.get("A"):
                    first_cells.append(cells["A"])
            self.assertEqual(first_cells,["TC-001","TC-002","TC-003","TC-004","TC-005"])
        revision=copy.deepcopy(d)
        revision["meta"]["source_order_revision"]=1
        revision["cases"]=[c for c in revision["cases"] if c["用例编号"]!="TC-002"]
        revision["tmps"][0]["关联用例"].remove("TC-002")
        revised,_,revision_warnings=B.prepare_design(revision)
        self.assertEqual([c["id"] for c in revised],["TC-001","TC-003","TC-004","TC-005"])
        self.assertEqual(B.source_order_summary(revision)["revision"],True)
        self.assertFalse(any("编号不连续" in w for w in revision_warnings))

    def test_e2e_before_functional_tail_is_blocked(self):
        d=module_order_sample()
        a,b,c,later,e2e=d["cases"]
        d["cases"]=[a,b,later,e2e,c]
        number_in_row_order(d)
        self.blocked(d,"source_order")

    def test_source_order_inside_one_module_is_checked(self):
        d=module_order_sample()
        a,b,c,later,e2e=d["cases"]
        d["cases"]=[later,a,b,c,e2e]
        number_in_row_order(d)
        self.blocked(d,"source_order")

    def test_module_order_uses_first_requirement_not_name_or_priority(self):
        d=module_order_sample()
        a,b,c,later,e2e=d["cases"]
        d["cases"]=[c,a,b,later,e2e]
        number_in_row_order(d)
        self.blocked(d,"source_order")

    def test_functional_anchor_must_belong_to_own_module(self):
        d=module_order_sample()
        d["tmps"][0]["关联需求"]=["REQ-001","REQ-002"]
        d["cases"][0]["_order_requirement_id"]="REQ-002"
        self.blocked(d,"source_order_case")

    def test_multiple_requirement_links_do_not_reclassify_a_functional_case(self):
        d=module_order_sample()
        a,b,c,later,e2e=d["cases"]
        d["cases"]=[a,b,later,c,e2e]
        d["tmps"][0]["关联需求"]=["REQ-001","REQ-002"]
        number_in_row_order(d)
        cases,_,_=B.prepare_design(d)
        self.assertEqual(cases[0]["case_type"],"功能用例")
        self.assertEqual(cases[0]["module"],"优惠券")

    def test_e2e_cannot_keep_functional_module_label(self):
        d=module_order_sample()
        d["cases"][-1]["所属模块"]="优惠券"
        self.blocked(d,"source_order_case")

    def test_source_order_contract_requires_valid_anchor_and_positions(self):
        d=sample()
        d["meta"]["source_order_contract"]=1
        d["requirements"][0].update({"来源章节":"一、规则","章节顺序":1,"条目顺序":1})
        d["requirements"][1].update({"来源章节":"二、规则","章节顺序":2,"条目顺序":1})
        for c,rid in zip(d["cases"],("REQ-001","REQ-001","REQ-002")):
            c["_order_requirement_id"]=rid
        d["cases"][0]["_order_requirement_id"]="REQ-002"
        self.blocked(d,"source_order_case")
        d=sample()
        d["meta"]["source_order_contract"]=1
        d["requirements"][0].update({"来源章节":"一、规则","章节顺序":"1","条目顺序":1})
        d["requirements"][1].update({"来源章节":"二、规则","章节顺序":2,"条目顺序":1})
        for c,rid in zip(d["cases"],("REQ-001","REQ-001","REQ-002")):
            c["_order_requirement_id"]=rid
        self.blocked(d,"source_order_requirement")

    def test_duplicate_and_real_condition_disambiguation(self):
        d=sample()
        d["cases"][1]["_title_path"]=copy.deepcopy(d["cases"][0]["_title_path"])
        refresh(d)
        self.blocked(d,"duplicate_title")
        d["cases"][1]["_title_path"]["testpoint"]="订单金额100.01元时抵扣10元"
        refresh(d)
        B.prepare_design(d)

    def test_title_150_151_mixed_unicode_and_full_prefix(self):
        d=sample()
        prefix="结算_优惠券_"
        point="金额100.01元😀"
        point+="a"*(150-len(prefix)-len(point))
        d["cases"][0]["_title_path"]["testpoint"]=point
        refresh(d)
        self.assertEqual(len(d["cases"][0]["用例标题"]),150)
        self.assertEqual(F.build(d,None,"")["sheets"][0]["rows"][1][1],d["cases"][0]["用例标题"])
        d["cases"][0]["preconditions"]=["中"*45,"A"*48]
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/"limits.xlsx"
            B.build(d,str(output),None)
            with zipfile.ZipFile(output) as z:
                sheet=ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
            cells={c.get("r"):"".join(t.text or "" for t in c.findall(".//s:t",NS))
                   for c in sheet.findall(".//s:c",NS)}
            self.assertEqual(cells["B2"],d["cases"][0]["用例标题"])
            self.assertEqual(len(cells["F2"]),100)
        d["cases"][0]["_title_path"]["testpoint"]+="中"
        refresh(d)
        self.blocked(d,"title_length")

    def test_precondition_whole_cell_100_101(self):
        d=sample()
        d["cases"][0]["preconditions"]=["中"*45,"A"*48]
        self.assertEqual(len(precondition_cell(d["cases"][0]["preconditions"])),100)
        B.prepare_design(d)
        d["cases"][0]["preconditions"][1]+="1"
        self.blocked(d,"precondition_length")
        d["cases"][0]["preconditions"]=["中"*100]
        B.prepare_design(d)
        d["cases"][0]["preconditions"][0]+="A"
        self.blocked(d,"precondition_length")
        self.assertEqual(precondition_cell(["未登录\r\n无退款权限"]),"未登录\n无退款权限")

    def test_permissions_state_dependencies_actions_and_expected(self):
        d=sample()
        c=d["cases"][0]
        c["preconditions"]=["未登录","订单O-17已支付且未退款"]
        c["steps"]=[{"step":"拖拽订单O-17至退款区域","expected":"提示「请先登录」"}]
        self.assertFalse(any("动作空泛" in w for w in B.prepare_design(d)[2]))
        c["preconditions"]=["账号无退款权限","订单O-17已支付且未退款"]
        B.prepare_design(d)
        c["preconditions"]=[]
        self.assertEqual(F.build(d,None,"")["sheets"][0]["rows"][1][5],"无")
        c["steps"]=[{"step":"操作一下","expected":"正常"}]
        warnings=B.prepare_design(d)[2]
        self.assertTrue(any("动作空泛" in w for w in warnings))
        self.assertTrue(any("不可判定" in w for w in warnings))

    def test_last_testpoint_proofreading_and_structure(self):
        d=sample()
        d["cases"][0]["_title_path"]["testpoint"]="检查优惠券"
        refresh(d)
        self.assertTrue(any("最终测试点段" in w for w in B.prepare_design(d)[2]))
        d["cases"][0]["_title_path"]["testpoint"]="TODO"
        refresh(d)
        self.blocked(d,"proofread")
        d=sample()
        d["cases"][0]["steps"][0]["expected"]=""
        self.blocked(d,"required_step")
        d=sample()
        d["cases"][0]["用例标题"]+="任意尾缀"
        self.blocked(d,"title_path")
        d=sample()
        d["cases"][0].pop("_title_path")
        self.blocked(d,"title_path")

    def test_actual_xlsx_rows_validations_widths_and_online_equivalence(self):
        d=sample()
        with tempfile.TemporaryDirectory() as folder:
            output=Path(folder)/"actual.xlsx"
            info=B.build(d,str(output),None)
            online=F.build(d,None,"")
            with zipfile.ZipFile(output) as z:
                wb=ET.fromstring(z.read("xl/workbook.xml"))
                self.assertEqual([s.get("name") for s in wb.findall("s:sheets/s:sheet",NS)],["测试用例"])
                self.assertEqual(len([s for s in z.namelist() if s.startswith("xl/worksheets/sheet") and s.endswith(".xml")]),1)
                sheet=ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
            rows=[]
            for row in sheet.findall("s:sheetData/s:row",NS):
                values=["".join(t.text or "" for t in c.findall(".//s:t",NS)) for c in row.findall("s:c",NS)]
                self.assertEqual(len(values),9)
                rows.append(values)
            self.assertEqual(rows,online["sheets"][0]["rows"])
            self.assertEqual(rows[0],["用例编号","用例标题","优先级","用例类型","标识","用例内容","预期结果","执行结果","备注"])
            self.assertEqual(rows[1][2:5],["P1","功能用例","前提条件"])
            self.assertEqual(rows[1][6:],["","",""])
            self.assertEqual(rows[2][:5],["","","","","步骤"])
            self.assertEqual(rows[2][5:],[d["cases"][0]["steps"][0]["step"],d["cases"][0]["steps"][0]["expected"],"NOT RUN",""])
            dvs={v.find("s:formula1",NS).text:v.get("sqref").split() for v in sheet.findall("s:dataValidations/s:dataValidation",NS)}
            self.assertEqual(dvs['"P0,P1,P2,P3"'],["C2","C5","C7"])
            self.assertEqual(dvs['"功能用例,端到端用例"'],["D2","D5","D7"])
            self.assertEqual(dvs['"NOT RUN,PASS,FAIL,BLOCK"'],["H3","H4","H6","H8","H9","H10","H11"])
            self.assertIsNone(sheet.find("s:conditionalFormatting",NS))
            self.assertEqual(sheet.find("s:autoFilter",NS).get("ref"),"A1:I11")
            self.assertEqual(len(sheet.findall("s:cols/s:col",NS)),9)
            self.assertTrue(info["proofreading"]["rule_scan_performed"])

    def test_user_template_aliases_and_final_cell_checks(self):
        d=sample()
        d["cases"][0]["preconditions"]=["中"*100]
        with tempfile.TemporaryDirectory() as folder:
            template=Path(folder)/"user.csv"
            template.write_text("Case ID,Title,模块,Precondition,Steps,Expected,Result\n",encoding="utf-8")
            info=B.build(d,str(Path(folder)/"wide.xlsx"),str(template))
            online=F.build(d,str(template),"")
            self.assertEqual(info["layout"],"wide")
            self.assertEqual(online["sheets"][0]["rows"][1][:4],["TC-001",d["cases"][0]["用例标题"],"优惠券","中"*100])
            self.assertEqual(online["sheets"][0]["rows"][1][6],"NOT RUN")
            self.assertEqual(info["fields"],online["fields"])
            with self.assertRaises(DesignValidationError):
                validate_export_sheet({"name":"测试用例","columns":["Title"],"rows":[["中"*151]]},"wide",B.ALIASES,B._norm)

    def test_legacy_mode_and_csv(self):
        result=F.build(base_data(),None,"")
        self.assertEqual(result["title_contract"]["mode"],"legacy_unstructured")
        self.assertTrue(result["title_contract"]["notice"])
        with (Path(__file__).resolve().parents[1]/"templates/default-testcase-template.csv").open(encoding="utf-8",newline="") as f:
            rows=list(csv.reader(f))
        self.assertEqual(rows[0],B.HORIZONTAL_HEADER)
        self.assertTrue(all(len(row)==9 for row in rows))

    def test_cli_length_errors_protect_new_and_existing_outputs(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder)
            d=sample()
            d["cases"][0]["preconditions"]=["中"*101]
            source=folder/"bad.json"
            source.write_text(json.dumps(d,ensure_ascii=False),encoding="utf-8")
            for script,target,args in [
                ("build_testcase_workbook.py",folder/"out.xlsx",["--output",str(folder/"out.xlsx")]),
                ("export_feishu_rows.py",folder/"out_飞书写入.json",["--output-dir",str(folder),"--name","out"])]:
                command=[sys.executable,"-X","utf8",str(Path(__file__).with_name(script)),"--input",str(source),*args]
                for exists in (False,True):
                    if exists:
                        target.write_bytes(b"previous-user-artifact")
                    run=subprocess.run(command,capture_output=True,text=True,encoding="utf-8")
                    self.assertNotEqual(run.returncode,0)
                    self.assertIn("precondition_length",[e["code"] for e in json.loads(run.stderr)["errors"]])
                    if exists:
                        self.assertEqual(target.read_bytes(),b"previous-user-artifact")
                    else:
                        self.assertFalse(target.exists())


if __name__=="__main__":
    unittest.main(verbosity=2)
