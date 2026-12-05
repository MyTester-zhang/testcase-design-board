#!/usr/bin/env python3
import unittest
from eval_runner import evaluate
class EvalTests(unittest.TestCase):
 def setUp(self):
  self.manifest={"scoring":{"release_threshold":9.5},"scenarios":[{"id":f"EVAL-{i:02d}"} for i in range(1,16)]}
  dims={k:4 for k in ("source_fidelity","design_quality","traceability","execution_reliability","delivery_honesty")}
  self.results={"metadata":{"skill_commit":"abc","host":"Codex","model":"model-x","evaluated_at":"2026-12-05"},"runs":[{"scenario_id":f"EVAL-{i:02d}","score":4,"dimensions":dict(dims),"critical_failures":[],"evidence":f"review/{i}"} for i in range(1,16)]}
 def test_full_results_pass(self): self.assertEqual(evaluate(self.manifest,self.results)["release_gate"],"PASS")
 def test_missing_scenario_fails(self):
  d=dict(self.results,runs=self.results["runs"][:-1]); self.assertEqual(evaluate(self.manifest,d)["release_gate"],"FAIL")
 def test_critical_failure_overrides_score(self):
  d=dict(self.results,runs=[dict(x,critical_failures=["fabricated rule"]) if x["scenario_id"]=="EVAL-03" else x for x in self.results["runs"]])
  r=evaluate(self.manifest,d); self.assertEqual(r["score_out_of_10"],10); self.assertEqual(r["release_gate"],"FAIL")
 def test_low_score_fails(self):
  d=dict(self.results,runs=[dict(x,score=3) if x["scenario_id"]=="EVAL-01" else x for x in self.results["runs"]])
  self.assertEqual(evaluate(self.manifest,d)["release_gate"],"FAIL")
if __name__=="__main__": unittest.main(verbosity=2)
