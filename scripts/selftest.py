#!/usr/bin/env python3
"""包内自检：用内联数据集回归生成器的关键行为。

不依赖任何外部文件与第三方库，买家、维护者都能直接跑：

    python3 scripts/selftest.py            # 全部跑一遍
    python3 scripts/selftest.py -v         # 同时打印每条用例的实际告警

覆盖三类断言：
  1. 正常数据必须零告警（防止规则过严误伤）
  2. 坏数据必须被报出（防止规则失效漏检）
  3. 阻断类问题必须 exit != 0 且不产出文件（防止半成品出稿）
"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import build_testcase_workbook as B


def base_data() -> dict:
    """最小可用数据：2 条测试要点、3 条用例；数量提示与质量问题分别报告。"""
    return {
        "schema_version": 1,
        "meta": {"requirement": "自检需求", "version": "selftest"},
        "requirements": [
            {
                "需求编号": "REQ-001",
                "需求条目": "订单金额达到门槛时按券面额抵扣",
                "所属模块": "优惠券",
                "优先级": "P1",
            },
            {
                "需求编号": "REQ-002",
                "需求条目": "过期券与已用券均被拦截并提示原因",
                "所属模块": "优惠券",
                "优先级": "P1",
            },
        ],
        "tmps": [
            {
                "要点编号": "TMP-001",
                "测试要点": "订单金额达到门槛时按券面额抵扣",
                "所属模块": "优惠券",
                "校验方向": "正向",
                "设计方法": "边界值",
                "优先级": "P1",
                "关联需求": "REQ-001",
                "关联用例": ["TC-001", "TC-002"],
                "归并说明": "门槛等值与高于门槛各派一条",
            },
            {
                "要点编号": "TMP-002",
                "测试要点": "已过期券与已使用券均被拦截且提示原因",
                "所属模块": "优惠券",
                "校验方向": "负向",
                "设计方法": "等价类",
                "优先级": "P1",
                "关联需求": "REQ-002",
                "关联用例": ["TC-003"],
                "归并说明": "两点同入口同判定，可聚合为一条",
            },
        ],
        "cases": [
            {
                "用例编号": "TC-001",
                "用例标题": "订单金额等于门槛时抵扣 10 元",
                "所属模块": "优惠券",
                "优先级": "P1",
                "用例类型": "功能用例",
                "_polarity": "正向",
                "_testpoints": ["TMP-001"],
                "preconditions": [
                    "已登录虚构账号 sample-user-001",
                    "账户内有一张满 100 减 10 的券",
                ],
                "steps": [
                    {
                        "step": "加入一件 100.00 元商品并进入结算页",
                        "expected": "优惠券显示可用",
                    },
                    {"step": "选用该券并提交订单", "expected": "应付金额变为 90.00 元"},
                ],
            },
            {
                "用例编号": "TC-002",
                "用例标题": "订单金额高于门槛时抵扣 10 元",
                "所属模块": "优惠券",
                "优先级": "P1",
                "用例类型": "功能用例",
                "_polarity": "正向",
                "_testpoints": ["TMP-001"],
                "preconditions": ["已登录虚构账号 sample-user-001"],
                "steps": [
                    {
                        "step": "加入一件 150.00 元商品并选用该券",
                        "expected": "应付金额变为 140.00 元",
                    }
                ],
            },
            {
                "用例编号": "TC-003",
                "用例标题": "过期券与已用券均被拦截并提示原因",
                "所属模块": "优惠券",
                "优先级": "P1",
                "用例类型": "功能用例",
                "_polarity": "负向",
                "_testpoints": ["TMP-002"],
                "preconditions": ["已登录虚构账号 sample-user-001"],
                "steps": [
                    {"step": "选择已过期券", "expected": "提示「优惠券已过期」"},
                    {"step": "查看应付金额", "expected": "应付金额保持 100.00 元"},
                    {"step": "切换到已使用券", "expected": "提示「优惠券已使用」"},
                    {"step": "再次查看应付金额", "expected": "应付金额保持 100.00 元"},
                ],
            },
        ],
        "reviews": [],
        "rework": [],
        "open_questions": [],
    }


def legacy_data() -> dict:
    """Pre-v1 payload with old multi-line steps and TMP links."""
    return {
        "meta": {"requirement": "旧版券流程", "version": "legacy"},
        "cases": [
            {
                "用例编号": "TC-014",
                "用例标题": "订单达门槛可用优惠券",
                "所属模块": "优惠券",
                "优先级": "P1",
                "用例类型": "功能用例",
                "_testpoint": "TMP-003",
                "前提条件": "1. 已登录账号\n2. 有一张有效券",
                "测试步骤": "1. 打开结算页\n2. 选择优惠券",
                "预期结果": "1. 金额显示正确\n2. 应付金额扣减 10 元",
            }
        ],
    }


def combo_data() -> dict:
    """基线 + 判定表要素 + 需求清单 + 红队差集，且全部自洽：作为零告警正向控制。

    显式二值条件域与四组映射 → 4/4；两条需求各有 TMP 与用例；
    红队差集只写一条真实缺口（弱网环境造不出来），不涉及任何未覆盖组合，
    所以既不该报「组合未写理由」，也不该报「未在差集交代」。
    """
    d = base_data()
    d["tmps"][0].update(
        {
            "设计方法": "判定表",
            "条件桩数": 2,
            "动作桩数": 3,
            "组合模型": {
                "条件域": {"门槛": [False, True], "券可用": [False, True]},
                "用例组合": [
                    {
                        "用例编号": "TC-001" if a else "TC-002",
                        "取值": {"门槛": a, "券可用": b},
                    }
                    for a in (False, True)
                    for b in (False, True)
                ],
            },
        }
    )
    d["requirements"] = [
        {
            "需求编号": "REQ-001",
            "需求条目": "订单金额达到门槛时按券面额抵扣",
            "所属模块": "优惠券",
            "优先级": "P1",
        },
        {
            "需求编号": "REQ-002",
            "需求条目": "过期券与已用券均被拦截并提示原因",
            "所属模块": "优惠券",
            "优先级": "P1",
        },
    ]
    d["red_team"] = [
        {
            "编号": "RT-001",
            "场景描述": "2G 弱网下支付回调延迟超过 30 秒",
            "所属模块": "支付",
            "未测原因": "环境不可构造",
            "关联需求": "REQ-002",
            "风险等级": "中",
            "判定依据": "测试环境无法模拟 2G 抖动，需要真机配合弱网仪",
            "处置建议": "转性能专项覆盖，本轮不出用例",
        }
    ]
    return d


def run(data: dict) -> dict:
    """跑一次完整生成，返回摘要；不关心落盘路径。"""
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        return B.build(copy.deepcopy(data), tmp_path, None)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def run_keep(data: dict) -> tuple:
    """跑一次生成并保留文件，返回 (摘要, 路径)；调用方负责清理。"""
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
        tmp_path = tmp.name
    return B.build(copy.deepcopy(data), tmp_path, None), tmp_path


def sheet_xml(path: str, index: int) -> str:
    with zipfile.ZipFile(path) as zf:
        return zf.read(f"xl/worksheets/sheet{index}.xml").decode("utf-8")


def run_blocked(data: dict) -> tuple[bool, str]:
    """跑一次，期望被阻断；返回是否阻断，以及错误文案。"""
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        try:
            B.build(copy.deepcopy(data), tmp_path, None)
            return False, ""
        except ValueError as exc:
            # 阻断后不应留下半成品：文件要么本来就不存在，要么没被写入内容
            size = os.path.getsize(tmp_path) if os.path.exists(tmp_path) else 0
            if size > 0:
                return False, f"阻断后仍写出 {size} 字节文件"
            return True, str(exc)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def mutate(**kw) -> dict:
    d = base_data()
    for path, value in kw.items():
        target = d
        keys = path.split(".")
        for key in keys[:-1]:
            target = target[int(key)] if isinstance(target, list) else target[key]
        last = keys[-1]
        if isinstance(target, list):
            target[int(last)] = value
        else:
            target[last] = value
    return d


class Runner:
    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.passed = 0
        self.failed = 0

    def ok(self, name: str, data: dict, expect_warn: str | None = None):
        try:
            info = run(data)
        except Exception as exc:  # noqa: BLE001
            self._fail(name, f"不该抛错却抛了：{type(exc).__name__}: {exc}")
            return
        warnings = info.get("warnings") or []
        if self.verbose:
            print(f"      warnings={warnings}")
        if expect_warn is None:
            if warnings:
                self._fail(name, f"应为零告警，实际 {len(warnings)} 条：{warnings[:3]}")
            else:
                self.passed += 1
                print(f"  PASS  {name}")
            return
        hit = [w for w in warnings if expect_warn in w]
        if hit:
            self.passed += 1
            print(f"  PASS  {name}  →  {hit[0][:60]}")
        else:
            self._fail(name, f"应报出含「{expect_warn}」的告警，实际：{warnings[:3]}")

    def blocked(self, name: str, data: dict):
        done, msg = run_blocked(data)
        if done:
            self.passed += 1
            print(f"  PASS  {name}  →  {msg.splitlines()[0][:56]}")
        else:
            self._fail(name, msg or "应阻断却通过")

    def expect(self, name: str, condition: bool, why: str = ""):
        """结构类断言：直接检查摘要 / 单元格文本 / 页签顺序。"""
        if condition:
            self.passed += 1
            print(f"  PASS  {name}")
        else:
            self._fail(name, why or "断言不成立")

    def _fail(self, name: str, why: str):
        self.failed += 1
        print(f"  FAIL  {name}\n        {why}")


def main() -> int:
    verbose = "-v" in sys.argv or "--verbose" in sys.argv
    r = Runner(verbose)

    print("\n[1/9] 正常数据必须零告警")
    r.ok("最小合规数据集", base_data())
    # 同一观测对象的多个属性用「且」压成一句，属于一个预期，不应误报
    r.ok(
        "同一对象用「且」压成一句",
        mutate(
            **{
                "cases.0.steps": [
                    {
                        "step": "加入一件 100.00 元商品并进入结算页",
                        "expected": "应付金额显示「¥100.00」且保留两位小数",
                    },
                    {
                        "step": "选用该券并提交订单",
                        "expected": "应付金额显示「¥90.00」",
                    },
                ]
            }
        ),
    )

    print("\n[2/9] 结构问题必须报出")
    r.blocked("用例标题为空", mutate(**{"cases.1.用例标题": ""}))
    r.blocked("所属模块为空", mutate(**{"cases.1.所属模块": ""}))
    r.blocked("优先级为空", mutate(**{"cases.1.优先级": ""}))
    r.ok("模块带分级符号", mutate(**{"cases.0.所属模块": "优惠券/满减券"}), "分级符号")
    r.ok(
        "编号跳号但追溯同步",
        mutate(**{"cases.2.用例编号": "TC-009", "tmps.1.关联用例": ["TC-009"]}),
        "编号不连续",
    )
    r.ok(
        "标题重复",
        mutate(**{"cases.1.用例标题": "订单金额等于门槛时抵扣 10 元"}),
        "用例标题重复",
    )
    r.ok(
        "标题以任务名开头",
        mutate(**{"cases.0.用例标题": "测试优惠券功能"}),
        "任务名开头",
    )

    print("\n[3/9] 内容质量必须报出")
    # 一步一判：一个动作看到多个结果，必须拆成多个步骤
    r.ok(
        "一个步骤堆了多个预期",
        mutate(
            **{
                "cases.0.steps": [
                    {
                        "step": "点击提交订单",
                        "expected": "提示下单成功，订单状态为待支付",
                    },
                    {"step": "查看订单列表", "expected": "列表出现该笔订单"},
                ]
            }
        ),
        "一步只能判一个结果",
    )
    r.ok(
        "三个结论塞进一格",
        mutate(
            **{
                "cases.0.steps": [
                    {
                        "step": "点击零库存商品加入购物车",
                        "expected": "按钮置灰，提示已售罄，角标数量不变",
                    },
                ]
            }
        ),
        "一步只能判一个结果",
    )
    # 非法执行结果必须报出，不能静默回落成 NOT RUN
    r.blocked(
        "执行结果写成中文「通过」",
        mutate(
            **{
                "cases.0.steps": [
                    {
                        "step": "提交订单",
                        "expected": "订单状态显示为待支付",
                        "result": "通过",
                    },
                ],
                "cases.0.result": "",
            }
        ),
    )
    # 单格超长既不可读也不可执行，属于排版事故
    r.ok(
        "步骤写到 300 字",
        mutate(
            **{
                "cases.0.steps": [
                    {"step": "打开页面" * 75, "expected": "订单状态显示为待支付"},
                    {"step": "查看订单", "expected": "订单列表出现该笔订单"},
                ]
            }
        ),
        "超过",
    )
    r.ok(
        "预期结果只写「正常」",
        mutate(
            **{
                "cases.0.steps": [
                    {"step": "提交订单", "expected": "正常"},
                    {"step": "查看详情", "expected": "应付 90 元"},
                ]
            }
        ),
        "不可判定",
    )
    r.blocked(
        "预期结果留空",
        mutate(
            **{
                "cases.1.steps": [
                    {"step": "提交订单", "expected": ""},
                ]
            }
        ),
    )
    r.blocked("steps 为空数组（曾把 [] 写进单元格）", mutate(**{"cases.1.steps": []}))
    r.blocked(
        "steps 缺 step 字段",
        mutate(**{"cases.1.steps": [{"expected": "有结果没步骤"}]}),
    )
    r.ok(
        "测试要点写成功能名",
        mutate(**{"tmps.0.测试要点": "优惠券功能"}),
        "测试要点过短",
    )

    print("\n[4/9] 粒度与追溯必须报出")
    r.ok(
        "完整长场景超过参考 10 步仍可交付",
        mutate(
            **{
                "cases.0.steps": [
                    {"step": f"第 {i} 步", "expected": f"第 {i} 个结果"}
                    for i in range(1, 13)
                ]
            }
        ),
    )
    r.ok(
        "正向一例挂多个要点",
        mutate(
            **{
                "cases.0._testpoints": ["TMP-001", "TMP-002"],
                "tmps.1.关联用例": ["TC-001", "TC-003"],
            }
        ),
        "正向必须一用例一测试点",
    )
    r.blocked(
        "用例未挂要点",
        mutate(**{"cases.0._testpoints": [], "tmps.0.关联用例": ["TC-002"]}),
    )
    orphan = base_data()
    orphan["tmps"].append(
        {
            "要点编号": "TMP-003",
            "测试要点": "优惠券不可与积分同时使用且给出提示",
            "所属模块": "优惠券",
            "校验方向": "负向",
            "设计方法": "判定表",
            "优先级": "P2",
            "关联需求": "REQ-003",
            "关联用例": [],
            "归并说明": "",
        }
    )
    r.blocked("要点无承接", orphan)
    r.blocked(
        "要点关联不存在的用例", mutate(**{"tmps.0.关联用例": ["TC-001", "TC-999"]})
    )
    r.ok(
        "数量比不作为结构错误",
        mutate(
            **{
                "cases": base_data()["cases"][:1],
                "tmps.0.关联用例": ["TC-001"],
                "cases.0._polarity": "负向",
                "cases.0._testpoints": ["TMP-001", "TMP-002"],
                "tmps.1.关联用例": ["TC-001"],
            }
        ),
    )
    r.ok(
        "高风险需求允许全为 P0",
        mutate(
            **{"cases.0.优先级": "P0", "cases.1.优先级": "P0", "cases.2.优先级": "P0"}
        ),
    )
    r.ok(
        "端到端顺序错位",
        mutate(
            **{
                "cases.0.用例类型": "端到端用例",
                "cases.1.用例类型": "功能用例",
            }
        ),
        "设计顺序错误",
    )

    print("\n[5/9] 组合覆盖与需求追溯必须报出")
    r.ok("判定表要点 + 需求清单 + 红队差集齐备", combo_data())
    # 判定表却不填条件桩数：答不出「组合覆盖多少」
    no_stub = combo_data()
    del no_stub["tmps"][0]["条件桩数"]
    r.ok("条件域完整时允许省略冗余条件桩数", no_stub)
    # 12/16 覆盖了 12 种，剩下 4 种为什么不需要——不写就必然被评审问
    gap_note = combo_data()
    gap_note["tmps"][0]["组合模型"]["用例组合"].pop()
    r.ok("组合覆盖 3/4 未写理由", gap_note, "未覆盖的 1 种未写理由")
    big = combo_data()
    import itertools

    big["tmps"][0].update(
        {
            "条件桩数": 7,
            "组合模型": {
                "条件域": {str(k): [False, True] for k in range(7)},
                "用例组合": [
                    {
                        "用例编号": "TC-001",
                        "取值": dict(zip(map(str, range(7)), values)),
                    }
                    for values in itertools.product((False, True), repeat=7)
                ],
            },
        }
    )
    r.ok("128 种组合完整设计不因数量判错", big)
    over = combo_data()
    over["tmps"][0]["组合模型"]["用例组合"][0]["取值"]["门槛"] = "未知"
    r.blocked("组合取值超出条件域", over)
    orphan_req = combo_data()
    orphan_req["requirements"].append(
        {
            "需求编号": "REQ-003",
            "需求条目": "订单导出为 Excel",
            "所属模块": "订单",
            "优先级": "P2",
        }
    )
    r.blocked("需求未派生任何 TMP", orphan_req)
    thin = combo_data()
    for k in range(4, 8):
        thin["requirements"].append(
            {
                "需求编号": f"REQ-00{k}",
                "需求条目": f"需求条目 {k}",
                "所属模块": "订单",
                "优先级": "P2",
            }
        )
    r.blocked("阻断实际未承接需求而非百分比门槛", thin)
    undeclared = combo_data()
    undeclared["tmps"][1]["关联需求"] = "REQ-099"
    r.blocked("TMP 关联需求清单外的编号", undeclared)

    print("\n[6/9] 红队差集必须自圆其说")
    no_rt = combo_data()
    no_rt["tmps"][0]["组合模型"]["用例组合"].pop()
    no_rt["tmps"][0].update({"未覆盖说明": "4 种非法状态搭配已化简为无关项"})
    no_rt["red_team"] = []
    r.ok("有缺口但红队差集为空", no_rt, "红队差集为空")
    bad_rt = combo_data()
    bad_rt["red_team"][0]["判定依据"] = ""
    r.ok("红队条目只写不测不说原因", bad_rt, "缺少判定依据")
    bad_reason = combo_data()
    bad_reason["red_team"][0]["未测原因"] = "时间不够"
    r.ok("未测原因不在枚举内", bad_reason, "未测原因不在枚举内")
    bad_risk = combo_data()
    bad_risk["red_team"][0]["风险等级"] = "严重"
    r.ok("风险等级非法", bad_risk, "风险等级非法")
    bad_ref = combo_data()
    bad_ref["red_team"][0]["关联需求"] = "REQ-404"
    r.blocked("红队条目引用不存在的需求", bad_ref)
    partial_rt = combo_data()
    partial_rt["tmps"][0]["组合模型"]["用例组合"].pop()
    partial_rt["tmps"][0].update({"未覆盖说明": "4 种非法状态搭配已化简为无关项"})
    r.ok("已有红队差集却漏了组合缺口", partial_rt, "未在红队差集交代")

    print("\n[7/9] 工作簿结构与两种覆盖率口径")
    info, path = run_keep(combo_data())
    try:
        sheets = info["sheets"]
        r.expect(
            "含需求、TMP 和差集的工作簿只交付测试用例页签",
            sheets == ["测试用例"],
            f"实际 {sheets}",
        )
        with zipfile.ZipFile(path) as zf:
            workbook = B.ET.fromstring(zf.read("xl/workbook.xml"))
            names = [s.get("name") for s in workbook.iter(f"{{{B.MAIN_NS}}}sheet")]
            worksheet_files = [
                n
                for n in zf.namelist()
                if n.startswith("xl/worksheets/") and n.endswith(".xml")
            ]
        r.expect(
            "实际 XLSX 不保留隐藏或多余辅助页签",
            names == ["测试用例"] and worksheet_files == ["xl/worksheets/sheet1.xml"],
            str(names),
        )
        cov = info["coverage"]
        r.expect(
            "要点覆盖率 100%（2/2）",
            cov["requirements"]["rate"] == 100.0,
            str(cov["requirements"]),
        )
        r.expect(
            "需求覆盖率 100%（2/2 条需求）",
            cov["requirements"]["requirement_rate"] == 100.0,
            str(cov["requirements"]),
        )
        r.expect(
            "组合覆盖 4/4",
            cov["combos"]["covered"] == 4 and cov["combos"]["total"] == 4,
            str(cov["combos"]),
        )
        r.expect(
            "红队差集 1 项且按原因归档",
            info["red_team"]["total"] == 1
            and info["red_team"]["by_reason"]["环境不可构造"] == 1,
            str(info["red_team"]),
        )
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass

    print("\n[8/9] 阻断类问题必须不产出文件")
    bad_proof = mutate(**{"cases.0.用例标题": "优惠" + "卷" + "抵扣金额正确"})
    r.blocked("错别字", bad_proof)
    bad_ph = mutate(**{"cases.0.用例标题": "订单金额为<金额>时的抵扣"})
    r.blocked("尖括号占位符", bad_ph)
    bad_todo = mutate(**{"tmps.0.测试要点": "TODO 待补测试要点"})
    r.blocked("TODO 未完成标记", bad_todo)

    print("\n[9/9] 设计承接、数量参考、模板与校对范围回归")
    import export_feishu_rows as E
    import proofread as P

    one = base_data()
    one["cases"] = one["cases"][:1]
    one["tmps"] = one["tmps"][:1]
    one["requirements"] = one["requirements"][:1]
    one["tmps"][0]["关联用例"] = ["TC-001"]
    one["cases"][0]["优先级"] = "P0"
    one["meta"]["requirement_pages"] = 1
    one["cases"][0]["steps"] = [
        {"step": f"查看订单第 {i} 个状态记录", "expected": f"状态记录编号为 {i}"}
        for i in range(1, 13)
    ]
    info = run(one)
    r.expect(
        "一对一、P0 高占比和完整长场景均不产生质量告警",
        not info["warnings"]
        and info["main_rows"] == 13
        and len(info["advisories"]) >= 3,
        str(info),
    )
    r.expect(
        "数量提示不会重写用例与优先级",
        B.normalize_case(one["cases"][0])["priority"] == "P0"
        and len(one["cases"][0]["steps"]) == 12,
    )

    pending = combo_data()
    pending["red_team"] = []
    pending["cases"] = pending["cases"][:2]
    pending["tmps"][1].update(
        {"关联用例": [], "设计状态": "待确认", "关联疑点": ["Q001"]}
    )
    pending["open_questions"] = [
        {
            "id": "Q001",
            "question": "失效券与会员折扣的互斥规则是否一致",
            "impact": "REQ-002 / TMP-002",
            "owner": "产品",
        }
    ]
    info = run(pending)
    cov = info["coverage"]["requirements"]
    r.expect(
        "待确认 TMP 不必虚构用例或差集记录",
        not info["warnings"] and info["cases"] == 2,
        str(info["warnings"]),
    )
    r.expect(
        "待确认保留分母并单列，承接率为 50%",
        cov["rate"] == 50
        and cov["requirement_rate"] == 50
        and cov["pending_tmps"] == 1
        and cov["pending_requirements"] == 1,
        str(cov),
    )
    exported = E.build(pending, None, "")
    r.expect(
        "本地与在线行数据的设计统计一致", exported["coverage"]["requirements"] == cov
    )
    r.expect(
        "存在待确认事项时本地和在线仍只输出测试用例",
        info["sheets"] == ["测试用例"]
        and [s["name"] for s in exported["sheets"]] == ["测试用例"],
    )
    bad_pending = copy.deepcopy(pending)
    bad_pending["tmps"][1]["关联疑点"] = ["Q404"]
    r.blocked("待确认不允许引用不存在的疑点", bad_pending)

    only_pending = {
        "schema_version": 1,
        "tmps": [],
        "requirements": [
            {
                "需求编号": "REQ-001",
                "需求条目": "券与会员折扣的叠加顺序",
                "设计状态": "待确认",
                "关联疑点": ["Q001"],
            }
        ],
        "cases": [],
        "open_questions": pending["open_questions"],
    }
    info = run(only_pending)
    r.expect(
        "规则全部未定时交付真实疑点与零用例，不造场景",
        info["cases"] == 0
        and not info["warnings"]
        and info["coverage"]["requirements"]["requirement_rate"] == 0
        and info["sheets"] == ["测试用例"],
        str(info),
    )

    process_records = combo_data()
    process_records["reviews"] = [
        {
            "意见ID": "R001",
            "来源": "QA",
            "关联用例": "TC-001",
            "问题描述": "补充订单数据准备说明",
            "修改建议": "说明独立券数据",
        }
    ]
    process_records["rework"] = [
        {
            "意见ID": "R001",
            "处置": "采纳",
            "涉及用例": "TC-001",
            "改动前": "未说明券数据",
            "改动后": "增加独立券数据",
        }
    ]
    info = run(process_records)
    exported = E.build(process_records, None, "")
    r.expect(
        "实际评审和修订记录不会追加本地或在线辅助页签",
        info["sheets"] == ["测试用例"]
        and [s["name"] for s in exported["sheets"]] == ["测试用例"],
    )

    duplicate_link = combo_data()
    duplicate_link["tmps"][0]["关联需求"] = "REQ-001、REQ-002"
    info = run(duplicate_link)
    r.expect(
        "共享 TMP 的总体设计覆盖统计按唯一要点计数",
        info["coverage"]["requirements"]["tmps"] == 2,
        str(info["coverage"]),
    )

    with tempfile.TemporaryDirectory() as folder:
        template = os.path.join(folder, "template.csv")
        headers = ["Case ID", "用例名称", "操作步骤", "期望结果", "测试结果", "备注"]
        with open(template, "w", encoding="utf-8") as handle:
            handle.write(",".join(headers) + "\n")
        path = os.path.join(folder, "wide.xlsx")
        info = B.build(base_data(), path, template)
        xml = sheet_xml(path, 1)
        tree = B.ET.fromstring(xml)
        values = {
            c.get("r"): "".join(t.text or "" for t in c.iter(f"{{{B.MAIN_NS}}}t"))
            for c in tree.iter(f"{{{B.MAIN_NS}}}c")
        }
        r.expect(
            "用户主表列顺序保留且执行状态默认为 NOT RUN",
            info["fields"] == headers
            and values.get("A2") == "TC-001"
            and values.get("E2") == "NOT RUN"
            and not info["warnings"],
            str(values),
        )
        r.expect(
            "wide 状态下拉统一四状态且不再生成中文两状态",
            "NOT RUN,PASS,FAIL,BLOCK" in xml and "通过,不通过" not in xml,
        )
        online = E.build(base_data(), template, "")
        r.expect(
            "wide 在线数据与本地状态一致",
            online["sheets"][0]["rows"][1][4] == values.get("E2"),
        )
        with zipfile.ZipFile(path) as zf:
            workbook = B.ET.fromstring(zf.read("xl/workbook.xml"))
            names = [s.get("name") for s in workbook.iter(f"{{{B.MAIN_NS}}}sheet")]
        r.expect(
            "用户模板 wide 布局本地与在线均仅含测试用例页签",
            info["sheets"] == names == ["测试用例"]
            and [s["name"] for s in online["sheets"]] == ["测试用例"],
        )
        r.expect(
            "模板支持边界随生成摘要返回",
            info["template_support"]["mode"] == "main_table_headers_only"
            and "公式" in info["template_support"]["not_copied"],
        )
        with open(template, "w", encoding="utf-8") as handle:
            handle.write("用例编号,,测试步骤,预期结果\n")
        try:
            B.build(base_data(), os.path.join(folder, "invalid.xlsx"), template)
        except ValueError:
            r.expect(
                "空表头不静默删列或写出文件",
                not os.path.exists(os.path.join(folder, "invalid.xlsx")),
            )
        else:
            r.expect("空表头必须报告支持差异", False)
        with open(template, "w", encoding="utf-8") as handle:
            handle.write("用例编号,标识,用例内容,预期结果\n")
        try:
            B.build(base_data(), os.path.join(folder, "step-template.xlsx"), template)
        except ValueError:
            r.expect(
                "逐步骤行模板不被静默转为 wide",
                not os.path.exists(os.path.join(folder, "step-template.xlsx")),
            )
        else:
            r.expect("逐步骤行模板须先报告差异", False)

    r.expect(
        "校对报告明确能力边界",
        P.proofread_data(base_data())["guarantees_zero_errors"] is False,
    )
    bad_requirement = combo_data()
    bad_requirement["requirements"][0]["需求条目"] = "TODO"
    r.blocked("需求条目也在实际校对扫描范围内", bad_requirement)
    bad_redteam = combo_data()
    bad_redteam["red_team"][0]["判定依据"] = "TODO"
    r.blocked("差集依据也在实际校对扫描范围内", bad_redteam)

    reliability_checks(r)

    print("\n" + "=" * 56)
    total = r.passed + r.failed
    if r.failed:
        print(f"❌ {r.failed}/{total} 项失败，请修复后再交付")
    else:
        print(f"✅ 全部 {total} 项通过")
    print("=" * 56)
    return 1 if r.failed else 0


def reliability_checks(r):
    """Observable preflight, graph and metric behavior, plus all output CLIs."""
    import subprocess
    import xml.etree.ElementTree as ET

    import export_feishu_rows as F
    import proofread as P

    print("\n[可靠性交付] 字面量、追溯、组合与写入阻断")
    for version in (None, 0, 2, "1", True):
        r.blocked(
            "版本号必须是整数 1: " + repr(version), mutate(schema_version=version)
        )
    r.blocked("旧步骤文本不能直接出稿", mutate(**{"cases.0.steps": "1. 提交订单"}))
    r.blocked("旧 TMP 文本不能直接出稿", mutate(**{"cases.0._testpoints": "TMP-001"}))
    missing_preconditions = base_data()
    missing_preconditions["cases"][0].pop("preconditions")
    r.blocked("前提条件数组不能省略或用旧字段代替", missing_preconditions)
    legacy_no_version = base_data()
    legacy_no_version.pop("schema_version")
    r.blocked("旧格式无版本号拒绝直接导出", legacy_no_version)
    missing_manifest = base_data()
    del missing_manifest["tmps"]
    r.blocked("缺 TMP 清单拒绝直接导出", missing_manifest)
    missing_manifest = base_data()
    del missing_manifest["requirements"]
    r.blocked("缺需求清单拒绝直接导出", missing_manifest)
    missing_manifest = base_data()
    missing_manifest["requirements"].clear()
    r.blocked("空需求清单拒绝直接导出", missing_manifest)
    missing_manifest = base_data()
    missing_manifest["cases"][0].pop("_testpoints")
    missing_manifest["tmps"][0]["关联用例"] = ["TC-002"]
    r.blocked("用例无 TMP 关联拒绝直接导出", missing_manifest)
    missing_manifest = base_data()
    missing_manifest["cases"] = missing_manifest["cases"][2:]
    missing_manifest["tmps"][0]["关联用例"] = []
    r.blocked("无承接 TMP 拒绝直接导出", missing_manifest)
    missing_manifest = base_data()
    missing_manifest["requirements"][0]["关联TMP"] = ["TMP-002"]
    r.blocked("无承接需求拒绝直接导出", missing_manifest)
    missing_manifest = base_data()
    missing_manifest["requirements"][0]["关联TMP"] = []
    missing_manifest["requirements"][0]["设计状态"] = "待确认"
    missing_manifest["requirements"][0]["关联疑点"] = ["Q001"]
    missing_manifest["open_questions"] = [{"id": "Q001", "question": "券的规则待明确"}]
    missing_manifest["tmps"][0]["关联需求"] = "REQ-002"
    r.ok("有真实疑点的待确认需求可无 TMP 交付", missing_manifest)
    missing_tmp_req = base_data()
    missing_tmp_req["tmps"][0].pop("关联需求")
    r.blocked("TMP 不能缺少真实需求关联", missing_tmp_req)

    import migrate_legacy_json as M

    legacy = legacy_data()
    migrated, migration_report = M.migrate(legacy)
    r.expect(
        "迁移保留原始用例且不创建虚构 REQ/TMP",
        migrated["cases"][0]["用例编号"] == "TC-014"
        and migrated["_migration_original"] == legacy
        and migrated["requirements"] == []
        and migrated["tmps"] == []
        and migration_report["inferred_tmp_rows"] == 0
        and migration_report["status"] == "draft_requires_completion",
    )
    r.expect(
        "只拆编号而不改写原用例正文",
        migrated["cases"][0]["preconditions"] == ["已登录账号", "有一张有效券"]
        and [x["step"] for x in migrated["cases"][0]["steps"]]
        == ["打开结算页", "选择优惠券"]
        and len(migrated["cases"][0]["steps"]) == 2,
    )
    ambiguous = legacy_data()
    ambiguous["cases"][0]["预期结果"] = "金额正确且扣减 10 元"
    migrated, migration_report = M.migrate(ambiguous)
    r.expect(
        "步骤预期配对含糊时不转换且报告阻断项",
        "steps" not in migrated["cases"][0]
        and any(e["code"] == "migration_pairing" for e in migration_report["errors"]),
    )
    original = base_data()
    try:
        M.migrate(original)
        r.expect("已是新 schema 的文件拒绝重复迁移", False)
    except ValueError:
        r.expect("已是新 schema 的文件拒绝重复迁移", True)
    valid_redteam_req = copy.deepcopy(original)
    valid_redteam_req["requirements"].append(
        {
            "需求编号": "REQ-003",
            "需求条目": "不支持的场景",
            "所属模块": "优惠券",
            "优先级": "P2",
        }
    )
    valid_redteam_req["red_team"] = [
        {
            "编号": "RT-002",
            "场景描述": "该场景不在需求范围",
            "未测原因": "范围外",
            "关联需求": "REQ-003",
            "风险等级": "低",
            "判定依据": "原始需求明确限定为券的核销流程",
            "处置建议": "不纳入本次",
        }
    ]
    r.ok("有完整不测依据的需求允许不派生 TMP", valid_redteam_req)
    valid_redteam_req["red_team"][0]["判定依据"] = ""
    r.blocked("空不测依据不能豁免缺失追溯", valid_redteam_req)
    manifest_shape = base_data()
    manifest_shape.pop("open_questions")
    r.blocked("无疑点也须显式空清单", manifest_shape)
    before = copy.deepcopy(legacy)
    M.migrate(legacy)
    r.expect("迁移函数不改调用方原始数据", legacy == before)
    textpoints = base_data()
    textpoints["cases"] = []
    for tmp in textpoints["tmps"]:
        tmp.pop("关联用例")
    cases, tmps = [], B.collect_tmps(textpoints, [])
    reqs = B.collect_requirements(textpoints, tmps, [])
    from design_validation import validate_design, validate_shape

    try:
        validate_shape(textpoints)
        validate_design(textpoints, cases, tmps, reqs, scope="testpoints")
        r.expect("仅 TMP 分支仍校验完整清单但不伪造用例", True)
    except ValueError as exc:
        r.expect("仅 TMP 分支仍校验完整清单但不伪造用例", False, str(exc))
    with tempfile.TemporaryDirectory() as folder:
        source = os.path.join(folder, "legacy.json")
        output = os.path.join(folder, "migrated.json")
        report_path = output + ".migration-report.json"
        with open(source, "w", encoding="utf-8") as handle:
            json.dump(legacy, handle, ensure_ascii=False)
        command = [
            sys.executable,
            "-X",
            "utf8",
            os.path.join(HERE, "migrate_legacy_json.py"),
            "--input",
            source,
            "--output",
            output,
        ]
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", check=False
        )
        r.expect(
            "迁移 CLI 返回待补齐状态并写草稿和报告",
            result.returncode == 2
            and os.path.exists(output)
            and os.path.exists(report_path),
            result.stderr,
        )
        migrated_disk = json.loads(Path(output).read_text(encoding="utf-8"))
        r.expect(
            "迁移 CLI 不覆盖源文件",
            json.loads(Path(source).read_text(encoding="utf-8")) == legacy
            and migrated_disk["_migration_original"] == legacy,
        )
        old = Path(output).read_bytes()
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", check=False
        )
        r.expect(
            "迁移 CLI 不覆盖已存在目标",
            result.returncode != 0 and Path(output).read_bytes() == old,
        )
        collided = [
            sys.executable,
            "-X",
            "utf8",
            os.path.join(HERE, "migrate_legacy_json.py"),
            "--input",
            source,
            "--output",
            source,
        ]
        result = subprocess.run(
            collided, capture_output=True, text=True, encoding="utf-8", check=False
        )
        r.expect("迁移 CLI 禁止源目标相同", result.returncode != 0)
        valid_legacy = base_data()
        valid_legacy.pop("schema_version")
        source2 = os.path.join(folder, "complete-legacy.json")
        with open(source2, "w", encoding="utf-8") as handle:
            json.dump(valid_legacy, handle, ensure_ascii=False)
        repaired = os.path.join(folder, "complete-v1.json")
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                os.path.join(HERE, "migrate_legacy_json.py"),
                "--input",
                source2,
                "--output",
                repaired,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        r.expect(
            "旧数据清单完整时显式迁移通过同一套校验",
            result.returncode == 0
            and json.loads(result.stdout)["status"] == "validation_passed",
            result.stderr,
        )
        final = os.path.join(folder, "complete.xlsx")
        info = B.build(B.load_json(repaired), final, None)
        r.expect(
            "迁移补齐后走相同严格导出并保留所有用例",
            info["schema_version"] == 1
            and info["validation_mode"] == "strict"
            and info["cases"] == 3
            and info["tmps"] == 2,
        )
    literal_step = '请求体为 {"status":"active","amount":10}'
    literal_expected = '响应体为 `{"ok":true,"message":"TODO"}`'
    for text in (
        literal_step,
        literal_expected,
        "输入 <script> 检查文本显示",
        "发送 <item><name>原文</name></item>",
        "输入 `{amount}` 作为原样负向数据",
        '输入 `{"invalid":}` 检查格式提示',
        "输入 `TODO` 校验原样显示",
        '请求体为 ```json\n{"a":1,"b":2}\n```',
    ):
        r.expect("技术字面量不被误判: " + text[:25], not P.check_text(text, "literal"))
    for text in (
        "金额为 {amount}",
        "输入 <金额>",
        "TODO",
        '请求体为 {"a":1}，说明待补充',
        "输入 `<div>` 后点击按扭",
        '请求体为 {"amount":"{amount}"}',
        '响应体为 {"message":"TODO"}',
        '输入 <input value="TODO">',
        "发送 <item>待填写</item>",
    ):
        r.expect(
            "叙述占位或错字仍阻断: " + text[:25],
            any(e["severity"] == "error" for e in P.check_text(text, "narrative")),
        )
    literal = mutate(
        **{"cases.0.steps": [{"step": literal_step, "expected": literal_expected}]}
    )
    info, path = run_keep(literal)
    try:
        root = ET.fromstring(sheet_xml(path, 1))
        cells = [n.text for n in root.iter() if n.tag.endswith("}t")]
        r.expect(
            "XLSX 原样保留 JSON 测试输入和预期",
            literal_step in cells and literal_expected in cells,
        )
        online = F.build(literal, None, "")
        r.expect(
            "在线行数据原样保留 JSON 字面量",
            any(
                literal_step in row and literal_expected in row
                for row in online["sheets"][0]["rows"]
            ),
        )
        r.expect(
            "JSON 内标点不改变一步一判",
            not any("一步只能" in w for w in info["warnings"]),
        )
    finally:
        os.unlink(path)

    r.blocked("双向边冲突不再报 100%", mutate(**{"cases.0._testpoints": ["TMP-002"]}))
    r.blocked("显式空反向关联不能自动补成覆盖", mutate(**{"tmps.0.关联用例": []}))
    r.blocked("重复用例编号", mutate(**{"cases.1.用例编号": "TC-001"}))
    r.blocked("重复 TMP 编号", mutate(**{"tmps.1.要点编号": "TMP-001"}))
    r.blocked("重复关联边", mutate(**{"cases.0._testpoints": ["TMP-001", "TMP-001"]}))
    r.blocked("混入空动作不能静默丢弃", mutate(**{"cases.0.steps.1.step": ""}))
    r.blocked("结构数组类型错误", mutate(cases={"title": "错误结构"}))
    r.blocked("用例记录非对象", mutate(**{"cases.0": "错误结构"}))
    r.blocked("TMP 记录缺少编号", mutate(**{"tmps.0.要点编号": ""}))
    r.blocked("非法优先级", mutate(**{"cases.0.优先级": "P9"}))
    r.blocked("关联字段别名矛盾", mutate(**{"cases.0._testpoint": "TMP-002"}))
    r.blocked("编号别名矛盾", mutate(**{"cases.0.case_id": "TC-099"}))
    derived = base_data()
    for tmp in derived["tmps"]:
        del tmp["关联用例"]
    r.ok("未提供反向列表时从用例侧推导", derived)
    traced = combo_data()
    traced["requirements"][0]["关联TMP"] = ["TMP-002"]
    r.blocked("需求与 TMP 双向矛盾", traced)
    traced["requirements"][0]["关联TMP"] = []
    r.blocked("显式空需求关联不能自动补齐", traced)
    traced["requirements"][0]["关联TMP"] = ["TMP-001"]
    r.ok("完整一致的三层追溯", traced)
    traced["requirements"].append(copy.deepcopy(traced["requirements"][0]))
    r.blocked("重复需求编号", traced)
    direct = combo_data()
    direct["cases"][0]["_requirement_id"] = "REQ-002"
    r.blocked("用例直接需求与 TMP 路径不一致", direct)

    multi = combo_data()
    model = {
        "条件域": {"会员": ["普通", "银卡", "金卡"], "券": [False, True]},
        "排除组合": [
            {
                "取值": {"会员": "金卡", "券": False},
                "依据": "本需求规定金卡账户固定持券",
            }
        ],
        "用例组合": [
            {"用例编号": "TC-001", "取值": {"会员": "普通", "券": False}},
            {"用例编号": "TC-002", "取值": {"会员": "普通", "券": False}},
            {"用例编号": "TC-002", "取值": {"会员": "银卡", "券": True}},
        ],
    }
    multi["tmps"][0]["组合模型"] = model
    stats = run(multi)["coverage"]["combos"]
    r.expect(
        "三值与二值条件含约束按 2/5 核算，重复组合去重",
        stats["total"] == 5 and stats["covered"] == 2 and stats["rate"] == 40,
        str(stats),
    )
    bad = copy.deepcopy(multi)
    del bad["tmps"][0]["组合模型"]["排除组合"][0]["依据"]
    r.blocked("无依据不能扣减分母", bad)
    bad = copy.deepcopy(multi)
    bad["tmps"][0]["组合模型"]["用例组合"][0]["用例编号"] = "TC-003"
    r.blocked("组合映射到未承接该 TMP 的用例", bad)
    bad = copy.deepcopy(multi)
    bad["tmps"][0]["组合模型"]["用例组合"].append(copy.deepcopy(model["用例组合"][0]))
    r.blocked("同一组合边重复", bad)
    bad = copy.deepcopy(multi)
    bad["tmps"][0]["组合模型"]["用例组合"][0]["取值"] = {"会员": "金卡", "券": False}
    r.blocked("被排除组合不能计覆盖", bad)
    bad = copy.deepcopy(multi)
    del bad["tmps"][0]["组合模型"]["用例组合"][0]["取值"]["券"]
    r.blocked("不完整组合映射", bad)
    unknown = combo_data()
    del unknown["tmps"][0]["组合模型"]
    unknown["tmps"][0]["已覆盖组合"] = 4
    stats = run(unknown)["coverage"]["combos"]
    r.expect(
        "只有自报组合数和用例数时不猜比例",
        stats["rate"] is None and stats["unknown_tmps"] == 1 and stats["total"] == 0,
    )
    missing = combo_data()
    del missing["tmps"][0]["组合模型"]["用例组合"]
    r.expect("缺映射显示未核算", run(missing)["coverage"]["combos"]["rate"] is None)
    missing["tmps"][0]["组合模型"]["用例组合"] = []
    r.expect("显式空映射核算为 0/4", run(missing)["coverage"]["combos"]["rate"] == 0)
    partial_model = combo_data()
    del partial_model["tmps"][0]["组合模型"]["条件域"]
    r.expect(
        "缺条件域保留未核算",
        run(partial_model)["coverage"]["combos"]["unknown_tmps"] == 1,
    )
    bad = combo_data()
    bad["tmps"][0]["组合模型"]["用例组合"] = None
    r.blocked("显式 null 映射不伪装成未知", bad)
    bad = combo_data()
    bad["tmps"][0]["组合模型"]["用例组合"][0]["用例编号"] = []
    r.blocked("非法组合用例编号类型", bad)
    bad = combo_data()
    bad["tmps"][0]["组合模型"]["条件域"]["门槛"] = [1, 1.0]
    r.blocked("数字等值域不能重复增加分母", bad)
    literal_domain = combo_data()
    literal_domain["tmps"][0]["组合模型"] = {
        "条件域": {"数据": ["TODO", "<金额>"], "是否登录": [False, True]},
        "用例组合": [
            {"用例编号": "TC-001", "取值": {"数据": "TODO", "是否登录": True}}
        ],
    }
    r.expect(
        "结构化条件取值是测试数据，叙述依据仍校对",
        run(literal_domain)["coverage"]["combos"]["covered"] == 1,
    )
    mixed = combo_data()
    mixed["tmps"][1].update({"设计方法": "判定表", "条件桩数": 2})
    stats = run(mixed)["coverage"]["combos"]
    r.expect(
        "已核算子集 100% 不能冒充总体 100%",
        stats["known_rate"] == 100
        and stats["rate"] is None
        and stats["unknown_tmps"] == 1,
    )
    r.expect(
        "在线与本地组合统计一致",
        F.build(mixed, None, "")["coverage"]["combos"] == stats,
    )

    # Exercise the actual CLIs, checking both fresh paths and existing bytes.
    with tempfile.TemporaryDirectory() as folder:
        source = os.path.join(folder, "bad.json")
        bad = mutate(**{"cases.0.steps.0.expected": ""})
        for script, filename, arguments in (
            ("build_testcase_workbook.py", "result.xlsx", ["--output"]),
            ("export_feishu_rows.py", "result_飞书写入.json", ["--output-dir"]),
            ("render_mindmap.py", "result.mindmap.md", ["--output-dir"]),
        ):
            target = os.path.join(folder, filename)
            argvalue = target if arguments[0] == "--output" else folder
            command = (
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    os.path.join(HERE, script),
                    "--input",
                    source,
                ]
                + arguments
                + [argvalue]
            )
            if arguments[0] != "--output":
                command += ["--name", "result"]
            for label, sample in (("缺步骤预期", bad), ("旧格式缺清单", legacy_data())):
                with open(source, "w", encoding="utf-8") as handle:
                    json.dump(sample, handle, ensure_ascii=False)
                if os.path.exists(target):
                    os.unlink(target)
                result = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                )
                r.expect(
                    script + " " + label + "非零退出且不新建文件",
                    result.returncode != 0 and not os.path.exists(target),
                    result.stderr,
                )
                with open(target, "wb") as fh:
                    fh.write(b"existing-reviewed-content")
                result = subprocess.run(
                    command + ["--skip-proofread"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                )
                with open(target, "rb") as fh:
                    contents = fh.read()
                payload = json.loads(result.stderr)
                r.expect(
                    script + " " + label + "跳过校对仍阻断且保护旧文件",
                    result.returncode != 0
                    and contents == b"existing-reviewed-content"
                    and payload["errors"][0]["severity"] == "error",
                    result.stderr,
                )


if __name__ == "__main__":
    sys.exit(main())
