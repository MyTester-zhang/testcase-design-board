#!/usr/bin/env python3
"""Validate resumable Agent progress, stage gates and referenced artifacts."""
from __future__ import annotations
import argparse,json,zipfile
from pathlib import Path
from intake_contract import validate_intake
STAGES=("SOURCE_READY","ANALYSIS_READY","DESIGN_READY","VALIDATED","EXPORTED","DELIVERED")
STAGE_INDEX={s:i for i,s in enumerate(STAGES)}
GATES={"SOURCE_READY":{"source_read","requirement_perception","business_testability"},"ANALYSIS_READY":{"requirements_and_tmp"},"DESIGN_READY":{"case_design","coverage_traceability"},"VALIDATED":{"structural_validation","semantic_review"},"EXPORTED":{"export_verified"},"DELIVERED":{"delivery_confirmed"}}
def _json_artifact(base,artifacts,name,errors):
 rel=artifacts.get(name)
 if not isinstance(rel,str) or not rel.strip(): errors.append(f"stage requires artifacts.{name}"); return None
 path=(base/rel).resolve()
 try: path.relative_to(base)
 except ValueError: errors.append(f"artifact {name} resolves outside task root"); return None
 if not path.is_file(): errors.append(f"artifact {name} must be a file: {rel}"); return None
 try: return json.loads(path.read_text(encoding="utf-8"))
 except (OSError,UnicodeDecodeError,json.JSONDecodeError) as exc: errors.append(f"artifact {name} is not valid JSON: {exc}"); return None
def validate_progress(data,root):
 errors=[]; base=Path(root).resolve()
 if not isinstance(data,dict): return ["progress must be a JSON object"]
 if data.get("contract_version")!=1 or isinstance(data.get("contract_version"),bool): errors.append("contract_version must be integer 1")
 if not isinstance(data.get("task_id"),str) or not data["task_id"].strip(): errors.append("task_id must be a non-empty string")
 status=data.get("status"); checkpoint=data.get("last_valid_checkpoint")
 if status!="BLOCKED" and (not isinstance(status,str) or status not in STAGES): errors.append(f"status must be one of {', '.join(STAGES)} or BLOCKED")
 if not isinstance(checkpoint,str) or checkpoint not in STAGES: errors.append(f"last_valid_checkpoint must be one of {', '.join(STAGES)}")
 if status=="BLOCKED":
  resume=data.get("resume_status"); blocked=data.get("blocked_items")
  if not isinstance(resume,str) or resume not in STAGES: errors.append("BLOCKED progress requires a valid resume_status")
  if not isinstance(blocked,list) or not blocked: errors.append("BLOCKED progress requires at least one blocked_items entry")
  else:
   for i,item in enumerate(blocked,1):
    if not isinstance(item,dict): errors.append(f"blocked_items[{i}] must be an object"); continue
    for key in ("reason","scope"):
     if not isinstance(item.get(key),str) or not item[key].strip(): errors.append(f"blocked_items[{i}].{key} must be non-empty")
  if isinstance(resume,str) and resume in STAGE_INDEX and isinstance(checkpoint,str) and checkpoint in STAGE_INDEX and STAGE_INDEX[checkpoint]>STAGE_INDEX[resume]: errors.append("last_valid_checkpoint cannot be later than resume_status")
 elif isinstance(status,str) and status in STAGE_INDEX and isinstance(checkpoint,str) and checkpoint in STAGE_INDEX and STAGE_INDEX[status]-STAGE_INDEX[checkpoint] not in (0,1): errors.append("status may be at most one stage ahead of last_valid_checkpoint")
 artifacts=data.get("artifacts")
 if not isinstance(artifacts,dict): errors.append("artifacts must be an object of named relative paths"); artifacts={}
 for name,value in artifacts.items():
  if not isinstance(name,str) or not name.strip(): errors.append("artifact names must be non-empty strings"); continue
  if not isinstance(value,str) or not value.strip(): errors.append(f"artifact {name} must have a non-empty relative path"); continue
  rel=Path(value)
  if rel.is_absolute() or ".." in rel.parts: errors.append(f"artifact {name} path must stay inside task root"); continue
  resolved=(base/rel).resolve()
  try: resolved.relative_to(base)
  except ValueError: errors.append(f"artifact {name} resolves outside task root"); continue
  if not resolved.exists(): errors.append(f"artifact {name} does not exist: {value}")
 gates=data.get("completed_gates")
 if not isinstance(gates,list) or any(not isinstance(g,str) or not g.strip() for g in gates): errors.append("completed_gates must be an array of non-empty strings"); gates=[]
 elif len(gates)!=len(set(gates)): errors.append("completed_gates must not contain duplicates")
 effective=STAGE_INDEX.get(status,-1) if isinstance(status,str) else -1
 if status=="BLOCKED" and isinstance(data.get("resume_status"),str): effective=STAGE_INDEX.get(data["resume_status"],-1)
 if effective>=0:
  source_path=artifacts.get("sources")
  if not isinstance(source_path,str) or not source_path.strip(): errors.append("SOURCE_READY requires artifacts.sources")
  else:
   candidate=(base/source_path).resolve()
   try: candidate.relative_to(base)
   except ValueError: errors.append("sources resolves outside task root")
   else:
    if not candidate.exists(): errors.append("SOURCE_READY sources artifact does not exist")
  for stage in STAGES[:effective+1]:
   missing=GATES[stage]-set(gates)
   if missing: errors.append(f"{stage} requires completed_gates: {', '.join(sorted(missing))}")
  intake=_json_artifact(base,artifacts,"intake_report",errors)
  cases=_json_artifact(base,artifacts,"cases",errors) if effective>=1 else None
  if intake is not None:
   errors.extend("intake_report: "+e for e in validate_intake(intake,cases))
   gate={"PASS":"intake_pass","PARTIAL_PASS":"intake_partial_pass","BLOCKED":"intake_blocked"}.get(intake.get("decision"))
   if gate and gate not in gates: errors.append(f"intake decision requires completed_gates: {gate}")\n   if effective>=1 and intake.get("decision")=="BLOCKED": errors.append("BLOCKED intake cannot advance to ANALYSIS_READY")
  if effective>=1 and isinstance(cases,dict):
   for key in ("requirements","tmps","cases","open_questions"):
    if not isinstance(cases.get(key),list): errors.append(f"ANALYSIS_READY requires cases.{key} array")
   if not cases.get("requirements") or not cases.get("tmps"): errors.append("ANALYSIS_READY requires non-empty requirements and tmps")
  if effective>=2 and isinstance(cases,dict) and not all(cases.get(k) for k in ("requirements","tmps","cases")): errors.append("DESIGN_READY requires non-empty requirements, tmps and cases")
  if effective>=3:
   summary=_json_artifact(base,artifacts,"validation_summary",errors)
   if isinstance(summary,dict) and summary.get("ok") is not True: errors.append("validation_summary.ok must be true")
  if effective>=4:
   output=artifacts.get("output")
   if not isinstance(output,str): errors.append("EXPORTED requires artifacts.output")
   else:
    path=(base/output).resolve()
    try: path.relative_to(base)
    except ValueError: errors.append("output resolves outside task root")
    else:
     if not path.is_file(): errors.append("EXPORTED output file does not exist")
     elif path.suffix.lower()==".xlsx":
      try:
       with zipfile.ZipFile(path) as z:
        if z.testzip(): errors.append("EXPORTED workbook contains a corrupt ZIP member")
        if "xl/workbook.xml" not in z.namelist(): errors.append("EXPORTED output is not a valid workbook")
      except (OSError,zipfile.BadZipFile): errors.append("EXPORTED output is not a readable xlsx")
  if effective>=5:
   delivery=_json_artifact(base,artifacts,"delivery_summary",errors)
   if isinstance(delivery,dict) and delivery.get("confirmed") is not True: errors.append("DELIVERED requires delivery_summary.confirmed=true")
 return errors
def main():
 p=argparse.ArgumentParser(description=__doc__); p.add_argument("--input",required=True); p.add_argument("--root",default="."); a=p.parse_args()
 try: data=json.loads(Path(a.input).read_text(encoding="utf-8"))
 except (OSError,UnicodeDecodeError,json.JSONDecodeError) as exc: print(json.dumps({"ok":False,"errors":[f"cannot_read_progress: {exc}"]},ensure_ascii=False,indent=2)); return 1
 errors=validate_progress(data,a.root); print(json.dumps({"ok":not errors,"errors":errors},ensure_ascii=False,indent=2)); return 0 if not errors else 1
if __name__=="__main__": raise SystemExit(main())
