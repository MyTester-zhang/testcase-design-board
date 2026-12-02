#!/usr/bin/env python3
"""Regression tests for progress_contract.py."""

import json
import tempfile
import unittest
from pathlib import Path

from progress_contract import validate_progress


class ProgressContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "work").mkdir()
        (self.root / "work" / "sources.md").write_text("# source", encoding="utf-8")
        (self.root / "work" / "cases.json").write_text("{}", encoding="utf-8")
        self.valid = {
            "contract_version": 1,
            "task_id": "progress-test",
            "status": "ANALYSIS_READY",
            "last_valid_checkpoint": "SOURCE_READY",
            "artifacts": {
                "sources": "work/sources.md",
                "cases": "work/cases.json"
            },
            "blocked_items": [],
            "completed_gates": ["source_read"]
        }

    def tearDown(self):
        self.temp.cleanup()

    def test_valid_progress(self):
        self.assertEqual(validate_progress(self.valid, self.root), [])

    def test_stale_status_cannot_skip_checkpoints(self):
        data = dict(self.valid, status="VALIDATED")
        errors = validate_progress(data, self.root)
        self.assertTrue(any("one stage ahead" in error for error in errors))

    def test_missing_artifact_is_detected(self):
        data = dict(self.valid, artifacts={"output": "work/missing.xlsx"})
        errors = validate_progress(data, self.root)
        self.assertTrue(any("does not exist" in error for error in errors))

    def test_artifact_path_cannot_escape_task_root(self):
        data = dict(self.valid, artifacts={"secret": "../outside.txt"})
        errors = validate_progress(data, self.root)
        self.assertTrue(any("inside task root" in error for error in errors))

    def test_blocked_state_requires_reason_and_resume_point(self):
        data = dict(self.valid, status="BLOCKED", resume_status="ANALYSIS_READY",
                    blocked_items=[{"reason": "source conflict", "scope": "REQ-002"}])
        self.assertEqual(validate_progress(data, self.root), [])
        data["blocked_items"] = []
        self.assertTrue(any("blocked_items" in error for error in validate_progress(data, self.root)))

    def test_duplicate_gates_are_rejected(self):
        data = dict(self.valid, completed_gates=["source_read", "source_read"])
        errors = validate_progress(data, self.root)
        self.assertTrue(any("duplicates" in error for error in errors))

    def test_boolean_contract_version_is_rejected(self):
        data = dict(self.valid, contract_version=True)
        errors = validate_progress(data, self.root)
        self.assertTrue(any("contract_version" in error for error in errors))

    def test_malformed_state_types_return_errors_not_exceptions(self):
        data = dict(self.valid, status=[], last_valid_checkpoint={})
        self.assertTrue(validate_progress(data, self.root))
        blocked = dict(self.valid, status="BLOCKED", resume_status=[], blocked_items=[])
        self.assertTrue(validate_progress(blocked, self.root))


if __name__ == "__main__":
    unittest.main(verbosity=2)
