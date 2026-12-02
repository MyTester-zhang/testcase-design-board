#!/usr/bin/env python3
"""Validate resumable Agent task progress without mutating task files."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

STAGES = (
    "SOURCE_READY",
    "ANALYSIS_READY",
    "DESIGN_READY",
    "VALIDATED",
    "EXPORTED",
    "DELIVERED",
)
STAGE_INDEX = {stage: index for index, stage in enumerate(STAGES)}


def validate_progress(data: Any, root: str | Path) -> list[str]:
    errors: list[str] = []
    base = Path(root).resolve()

    if not isinstance(data, dict):
        return ["progress must be a JSON object"]
    if data.get("contract_version") != 1 or isinstance(data.get("contract_version"), bool):
        errors.append("contract_version must be integer 1")
    if not isinstance(data.get("task_id"), str) or not data["task_id"].strip():
        errors.append("task_id must be a non-empty string")

    status = data.get("status")
    checkpoint = data.get("last_valid_checkpoint")
    if status != "BLOCKED" and status not in STAGES:
        errors.append(f"status must be one of {', '.join(STAGES)} or BLOCKED")
    if checkpoint not in STAGES:
        errors.append(f"last_valid_checkpoint must be one of {', '.join(STAGES)}")

    if status == "BLOCKED":
        resume_status = data.get("resume_status")
        blocked = data.get("blocked_items")
        if resume_status not in STAGES:
            errors.append("BLOCKED progress requires a valid resume_status")
        if not isinstance(blocked, list) or not blocked:
            errors.append("BLOCKED progress requires at least one blocked_items entry")
        else:
            for index, item in enumerate(blocked, 1):
                if not isinstance(item, dict):
                    errors.append(f"blocked_items[{index}] must be an object")
                    continue
                for field in ("reason", "scope"):
                    if not isinstance(item.get(field), str) or not item[field].strip():
                        errors.append(f"blocked_items[{index}].{field} must be non-empty")
        if (
            isinstance(resume_status, str)
            and resume_status in STAGE_INDEX
            and isinstance(checkpoint, str)
            and checkpoint in STAGE_INDEX
        ):
            if STAGE_INDEX[checkpoint] > STAGE_INDEX[resume_status]:
                errors.append("last_valid_checkpoint cannot be later than resume_status")
    elif isinstance(status, str) and status in STAGE_INDEX and isinstance(checkpoint, str) and checkpoint in STAGE_INDEX:
        distance = STAGE_INDEX[status] - STAGE_INDEX[checkpoint]
        if distance not in (0, 1):
            errors.append("status may be at most one stage ahead of last_valid_checkpoint")

    artifacts = data.get("artifacts")
    if not isinstance(artifacts, dict):
        errors.append("artifacts must be an object of named relative paths")
    else:
        for name, value in artifacts.items():
            if not isinstance(name, str) or not name.strip():
                errors.append("artifact names must be non-empty strings")
                continue
            if not isinstance(value, str) or not value.strip():
                errors.append(f"artifact {name} must have a non-empty relative path")
                continue
            path = Path(value)
            if path.is_absolute() or ".." in path.parts:
                errors.append(f"artifact {name} path must stay inside task root")
                continue
            resolved = (base / path).resolve()
            try:
                resolved.relative_to(base)
            except ValueError:
                errors.append(f"artifact {name} resolves outside task root")
                continue
            if not resolved.exists():
                errors.append(f"artifact {name} does not exist: {value}")

    gates = data.get("completed_gates")
    if not isinstance(gates, list) or any(not isinstance(g, str) or not g.strip() for g in gates):
        errors.append("completed_gates must be an array of non-empty strings")
    elif len(gates) != len(set(gates)):
        errors.append("completed_gates must not contain duplicates")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Path to work/progress.json")
    parser.add_argument("--root", default=".", help="Task root used to resolve artifact paths")
    args = parser.parse_args()

    source = Path(args.input)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        result = {"ok": False, "errors": [f"cannot_read_progress: {exc}"]}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1

    errors = validate_progress(data, args.root)
    result = {"ok": not errors, "errors": errors}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
