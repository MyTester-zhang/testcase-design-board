#!/usr/bin/env python3
"""Validate intake_report.json and its links to cases.json (stdlib only)."""
from __future__ import annotations
import argparse, json
from pathlib import Path

DECISIONS={"PASS","PARTIAL_PASS","BLOCKED"}
TESTABILITY={"TESTABLE","PARTIALLY_TESTABLE","NOT_TESTABLE"}
KNOWLEDGE={"KNOWN","UNKNOWN","CONFLICT","NOT_APPLICABLE"}

def _items(value,label,errors):
    if not isinstance(value,list):
        errors.append(f"{label} must be an array"); return []
    for i,item in enumerate(value,1):
        if not isinstance(item,dict): errors.append(f"{label}[{i}] must be an object")
    return [x for x in value if isinstance(x,dict)]

def validate_intake(report,cases=None):
    errors=[]
    if not isinstance(report,dict): return ["intake report must be a JSON object"]
    if report.get("contract_version")!=1 or isinstance(report.get("contract_version"),bool): errors.append("contract_version must be integer 1")
    decision=report.get("decision")
    if not isinstance(decision,str) or decision not in DECISIONS: errors.append("decision must be PASS, PARTIAL_PASS or BLOCKED")
    sources=_items(report.get("sources"),"sources",errors)
    for i,x in enumerate(sources,1):
        if not any(isinstance(x.get(k),str) and x[k].strip() for k in ("name","path","uri","source")): errors.append(f"sources[{i}] needs name/path/uri/source")
    check=report.get("source_check")
    if not isinstance(check,dict): errors.append("source_check must be an object")
    else:
        if not isinstance(check.get("status"),str) or check.get("status") not in {"PASS","PARTIAL","BLOCKED"}: errors.append("source_check.status must be PASS, PARTIAL or BLOCKED")
        if not isinstance(check.get("unreadable_sections",[]),list): errors.append("source_check.unreadable_sections must be an array")
    baseline=report.get("baseline")
    if not isinstance(baseline,dict): errors.append("baseline must be an object")
    else:
        for k in ("scope","excluded_scope"):
            if k in baseline and not isinstance(baseline[k],list): errors.append(f"baseline.{k} must be an array")
    perception=report.get("perception")
    if not isinstance(perception,dict): errors.append("perception must be an object")
    else:
        for k in ("business_objects","actors","flows","rules","states","dependencies","changes"):
            if k in perception and not isinstance(perception[k],list): errors.append(f"perception.{k} must be an array")
    testability=_items(report.get("testability"),"testability",errors); test_ids=set()
    for i,x in enumerate(testability,1):
        rid=x.get("requirement_id"); state=x.get("status")
        if not isinstance(rid,str) or not rid.strip(): errors.append(f"testability[{i}].requirement_id must be non-empty")
        elif rid in test_ids: errors.append(f"duplicate testability requirement_id: {rid}")
        else: test_ids.add(rid)
        if not isinstance(state,str) or state not in TESTABILITY: errors.append(f"testability[{i}].status is invalid")
        for k in ("preconditions","inputs_and_actions","expected_outcome","observable_evidence"):
            if not isinstance(x.get(k),str) or x.get(k) not in KNOWLEDGE: errors.append(f"testability[{i}].{k} must be a knowledge status")
        if state=="NOT_TESTABLE" and not (isinstance(x.get("blocked_reason"),str) and x["blocked_reason"].strip()):
            errors.append(f"testability[{i}] NOT_TESTABLE requires blocked_reason")
    blocked=_items(report.get("blocked_scopes"),"blocked_scopes",errors); blocked_ids=set()
    for i,x in enumerate(blocked,1):
        sid=x.get("scope_id")
        if not isinstance(sid,str) or not sid.strip(): errors.append(f"blocked_scopes[{i}].scope_id must be non-empty")
        elif sid in blocked_ids: errors.append(f"duplicate blocked scope: {sid}")
        else: blocked_ids.add(sid)
        for k in ("reason","status"):
            if not isinstance(x.get(k),str) or not x[k].strip(): errors.append(f"blocked_scopes[{i}].{k} must be non-empty")
        if x.get("status")!="BLOCKED": errors.append(f"blocked_scopes[{i}].status must be BLOCKED")
        for k in ("blocked_by","dependencies"):
            if k in x and not isinstance(x[k],list): errors.append(f"blocked_scopes[{i}].{k} must be an array")
    _items(report.get("open_questions"),"open_questions",errors)
    if decision=="PASS" and blocked: errors.append("PASS cannot contain blocked_scopes")
    if decision=="PARTIAL_PASS":
        if not blocked: errors.append("PARTIAL_PASS requires blocked_scopes")
        if not any(x.get("status") in {"TESTABLE","PARTIALLY_TESTABLE"} for x in testability): errors.append("PARTIAL_PASS requires an independently designable requirement")
    if decision=="BLOCKED" and any(x.get("status") in {"TESTABLE","PARTIALLY_TESTABLE"} for x in testability): errors.append("BLOCKED cannot contain an independently designable requirement")
    if cases is not None:
        if not isinstance(cases,dict): errors.append("cases data must be a JSON object")
        else:
            reqs=_items(cases.get("requirements"),"cases.requirements",errors)
            req_ids={x.get("需求编号") for x in reqs if isinstance(x.get("需求编号"),str)}
            for rid in test_ids-req_ids: errors.append(f"testability references unknown requirement: {rid}")
            blocked_reqs={x.get("scope_id") for x in blocked if isinstance(x.get("scope_id"),str) and x["scope_id"].startswith("REQ-")}
            for rid in blocked_reqs-req_ids: errors.append(f"blocked scope references unknown requirement: {rid}")
            tmps=_items(cases.get("tmps"),"cases.tmps",errors); tmp_ids={x.get("要点编号") for x in tmps if isinstance(x.get("要点编号"),str)}
            for i,tmp in enumerate(tmps,1):
                links=tmp.get("关联需求",[])
                if not isinstance(links,list): errors.append(f"cases.tmps[{i}].关联需求 must be an array"); continue
                for rid in links:
                    if rid not in req_ids: errors.append(f"TMP references unknown requirement: {rid}")
                    if rid in blocked_reqs: errors.append(f"TMP {tmp.get('要点编号')} references blocked requirement {rid}")
            for i,case in enumerate(_items(cases.get("cases"),"cases.cases",errors),1):
                links=case.get("_testpoints",[])
                if not isinstance(links,list): errors.append(f"cases.cases[{i}]._testpoints must be an array"); continue
                for tid in links:
                    if tid not in tmp_ids: errors.append(f"case {case.get('用例编号')} references unknown TMP: {tid}")
    return errors

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--input",required=True); p.add_argument("--cases"); a=p.parse_args()
    try:
        report=json.loads(Path(a.input).read_text(encoding="utf-8")); cases=json.loads(Path(a.cases).read_text(encoding="utf-8")) if a.cases else None
    except (OSError,UnicodeDecodeError,json.JSONDecodeError) as exc:
        print(json.dumps({"ok":False,"errors":[f"cannot_read_input: {exc}"]},ensure_ascii=False,indent=2)); return 1
    errors=validate_intake(report,cases); print(json.dumps({"ok":not errors,"errors":errors},ensure_ascii=False,indent=2)); return 0 if not errors else 1
if __name__=="__main__": raise SystemExit(main())
