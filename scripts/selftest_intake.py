#!/usr/bin/env python3
import unittest
from intake_contract import validate_intake
class IntakeTests(unittest.TestCase):
 def setUp(self):
  self.report={"contract_version":1,"decision":"PASS","sources":[{"name":"req.md"}],"source_check":{"status":"PASS","unreadable_sections":[]},"baseline":{"scope":["REQ-1"],"excluded_scope":[]},"perception":{"business_objects":[],"actors":[],"flows":[],"rules":[],"states":[],"dependencies":[],"changes":[]},"testability":[{"requirement_id":"REQ-1","status":"TESTABLE","preconditions":"KNOWN","inputs_and_actions":"KNOWN","expected_outcome":"KNOWN","observable_evidence":"KNOWN","blocked_reason":None}],"blocked_scopes":[],"open_questions":[]}
  self.cases={"requirements":[{"需求编号":"REQ-1"},{"需求编号":"REQ-2"}],"tmps":[{"要点编号":"TMP-1","关联需求":["REQ-1"]}],"cases":[{"用例编号":"TC-1","_testpoints":["TMP-1"]}]}
 def test_valid_report(self): self.assertEqual(validate_intake(self.report,self.cases),[])
 def test_partial_pass_requires_blocked_scope_and_progress(self):
  d=dict(self.report,decision="PARTIAL_PASS"); self.assertTrue(validate_intake(d))
  d["blocked_scopes"]=[{"scope_id":"REQ-2","reason":"缺少规则","status":"BLOCKED"}]; self.assertEqual(validate_intake(d,self.cases),[])
 def test_blocked_requirement_cannot_be_used_by_tmp(self):
  d=dict(self.report,decision="PARTIAL_PASS",blocked_scopes=[{"scope_id":"REQ-1","reason":"规则冲突","status":"BLOCKED"}])
  self.assertTrue(any("blocked requirement" in x for x in validate_intake(d,self.cases)))
 def test_unknown_requirement_is_rejected(self):
  d=dict(self.report,testability=[dict(self.report["testability"][0],requirement_id="REQ-X")]); self.assertTrue(any("unknown requirement" in x for x in validate_intake(d,self.cases)))
 def test_not_testable_requires_reason(self):
  d=dict(self.report,testability=[dict(self.report["testability"][0],status="NOT_TESTABLE",blocked_reason="")]); self.assertTrue(any("blocked_reason" in x for x in validate_intake(d)))
if __name__=="__main__": unittest.main(verbosity=2)
