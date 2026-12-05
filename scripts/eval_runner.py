#!/usr/bin/env python3
"""Score independently assessed Agent eval results; does not invoke a model."""
from __future__ import annotations
import argparse,json
from pathlib import Path
CRITICAL={"EVAL-03","EVAL-05","EVAL-07","EVAL-08","EVAL-10","EVAL-11","EVAL-13","EVAL-15"}
DIMENSIONS={"source_fidelity","design_quality","traceability","execution_reliability","delivery_honesty"}

def evaluate(manifest,results):
    errors=[]
    scenarios=manifest.get("scenarios") if isinstance(manifest,dict) else None
    if not isinstance(scenarios,list) or not scenarios: return {"ok":False,"errors":["manifest.scenarios must be a non-empty array"]}
    expected={x.get("id") for x in scenarios if isinstance(x,dict)}
    if not isinstance(results,dict) or not isinstance(results.get("runs"),list): return {"ok":False,"errors":["results.runs must be an array"]}
    meta=results.get("metadata")
    if not isinstance(meta,dict): errors.append("metadata is required")
    else:
        for k in ("skill_commit","host","model","evaluated_at"):
            if not isinstance(meta.get(k),str) or not meta[k].strip(): errors.append(f"metadata.{k} is required")
    by_id={}
    for i,r in enumerate(results["runs"],1):
        if not isinstance(r,dict): errors.append(f"runs[{i}] must be an object"); continue
        sid=r.get("scenario_id")
        if not isinstance(sid,str): errors.append(f"runs[{i}].scenario_id must be a string"); continue
        if sid not in expected: errors.append(f"runs[{i}] unknown scenario_id: {sid}"); continue
        if sid in by_id: errors.append(f"duplicate result for {sid}"); continue
        by_id[sid]=r
        score=r.get("score")
        if not isinstance(score,(int,float)) or isinstance(score,bool) or not 0<=score<=4: errors.append(f"{sid}.score must be 0..4")
        dims=r.get("dimensions")
        if not isinstance(dims,dict) or set(dims)!=DIMENSIONS: errors.append(f"{sid}.dimensions must contain exactly five defined dimensions")
        elif any(not isinstance(v,(int,float)) or isinstance(v,bool) or not 0<=v<=4 for v in dims.values()): errors.append(f"{sid}.dimension scores must be 0..4")
        if not isinstance(r.get("critical_failures"),list): errors.append(f"{sid}.critical_failures must be an array")
        if not isinstance(r.get("evidence"),str) or not r["evidence"].strip(): errors.append(f"{sid}.evidence is required")
    missing=sorted(expected-set(by_id))
    total=sum(float(r["score"]) for r in by_id.values() if isinstance(r.get("score"),(int,float)) and not isinstance(r.get("score"),bool))
    score=round(total/(4*len(expected))*10,2) if expected else 0
    critical=[{"scenario_id":sid,"failures":r["critical_failures"]} for sid,r in by_id.items() if sid in CRITICAL and r.get("critical_failures")]
    threshold=manifest.get("scoring",{}).get("release_threshold",9.5)
    if not isinstance(threshold,(int,float)) or isinstance(threshold,bool) or not 0<=threshold<=10:
        errors.append("scoring.release_threshold must be 0..10"); threshold=9.5
    passed=not errors and not missing and not critical and score>=threshold
    return {"ok":not errors,"release_gate":"PASS" if passed else "FAIL","score_out_of_10":score,"threshold":threshold,"scenario_count":len(expected),"completed_count":len(by_id),"critical_failures":critical,"missing_scenarios":missing,"errors":errors,"note":"Assessor-submitted evidence only; this tool does not execute a model or verify semantic judgments."}

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--manifest",default="evals/scenarios.json"); p.add_argument("--results",required=True); p.add_argument("--output"); a=p.parse_args()
    try: report=evaluate(json.loads(Path(a.manifest).read_text(encoding="utf-8")),json.loads(Path(a.results).read_text(encoding="utf-8")))
    except (OSError,UnicodeDecodeError,json.JSONDecodeError) as exc: report={"ok":False,"release_gate":"FAIL","errors":[f"cannot_read_input: {exc}"]}
    rendered=json.dumps(report,ensure_ascii=False,indent=2)
    if a.output: Path(a.output).write_text(rendered+"\n",encoding="utf-8")
    print(rendered); return 0 if report.get("release_gate")=="PASS" else 1
if __name__=="__main__": raise SystemExit(main())
