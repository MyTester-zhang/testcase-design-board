#!/usr/bin/env python3
"""Validate the distributable skill package without third-party dependencies."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []

    def require_file(relative: str) -> Path | None:
        path = ROOT / relative
        if not path.is_file():
            errors.append(f"missing_file: {relative}")
            return None
        return path

    skill = require_file("SKILL.md")
    require_file("README.md")
    manifest = require_file("RELEASE_FILES.txt")
    require_file("LICENSE.txt")
    require_file("agents/openai.yaml")

    if skill:
        source = skill.read_text(encoding="utf-8")
        match = re.match(r"^---\s*\n([\s\S]*?)\n---\s*\n", source)
        if not match:
            errors.append("frontmatter: SKILL.md must start with a YAML frontmatter block")
        else:
            frontmatter = match.group(1)
            name = re.search(r"(?m)^name:\s*['\"]?([^'\"\s]+)", frontmatter)
            description = re.search(r"(?m)^description:\s*(['\"])(.*?)\1\s*$", frontmatter)
            if not name or name.group(1) != "testcase-design-assistant":
                errors.append("frontmatter: name must be testcase-design-assistant")
            if not description or len(description.group(2)) > 1024:
                errors.append("frontmatter: description must be quoted and at most 1024 characters")
            elif not re.search(r"需求|测试用例", description.group(2)) or not re.search(
                r"设计|修订|评审", description.group(2)
            ):
                errors.append("frontmatter: description must identify the task and usage intent")

    # Validate local Markdown links in the human-facing docs and all reference docs.
    markdown_files = [p for p in ROOT.rglob("*.md") if ".git" not in p.parts]
    link_pattern = re.compile(r"!?(?:\[[^\]]*\])\(([^)]+)\)")
    for source_path in markdown_files:
        text = source_path.read_text(encoding="utf-8")
        for target in link_pattern.findall(text):
            target = target.strip().split()[0].strip("<>")
            if not target or target.startswith(("https://", "http://", "mailto:", "#")):
                continue
            target_path = target.split("#", 1)[0].split("?", 1)[0]
            if not target_path:
                continue
            resolved = (source_path.parent / target_path).resolve()
            try:
                resolved.relative_to(ROOT.resolve())
            except ValueError:
                errors.append(f"link_outside_package: {source_path.relative_to(ROOT)} -> {target}")
                continue
            if not resolved.exists():
                errors.append(f"broken_local_link: {source_path.relative_to(ROOT)} -> {target}")

    if manifest:
        entries = []
        for line in manifest.read_text(encoding="utf-8").splitlines():
            value = line.strip()
            if value and not value.startswith("#"):
                entries.append(value)
        if len(entries) != len(set(entries)):
            errors.append("release_manifest: duplicate paths")
        for entry in entries:
            if Path(entry).is_absolute() or ".." in Path(entry).parts:
                errors.append(f"release_manifest: unsafe path {entry}")
                continue
            require_file(entry)
        excluded_roots = {".git", "__pycache__", "outputs", "work"}
        actual_files = {
            path.relative_to(ROOT).as_posix()
            for path in ROOT.rglob("*")
            if path.is_file()
            and not any(part in excluded_roots for part in path.relative_to(ROOT).parts)
            and path.suffix != ".pyc"
        }
        unlisted = sorted(actual_files - set(entries))
        if unlisted:
            errors.append("release_manifest: unlisted files: " + ", ".join(unlisted))
        for required in (
            "references/agent-execution-contract.md",
            "references/requirement-intake-and-testability.md",
            "references/claude-code-runtime.md",
            "evals/README.md",
            "evals/scenarios.json",
            "scripts/validate_skill.py",
            "scripts/progress_contract.py",
            "scripts/selftest_progress.py",
            "scripts/intake_contract.py",
            "scripts/selftest_intake.py",
            "scripts/eval_runner.py",
            "scripts/selftest_eval.py",
        ):
            if required not in entries:
                errors.append(f"release_manifest: missing required entry {required}")

    for json_path in (ROOT / "examples/minimal.json", ROOT / "evals/scenarios.json"):
        if not json_path.is_file():
            errors.append(f"missing_file: {json_path.relative_to(ROOT)}")
            continue
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            errors.append(f"invalid_json: {json_path.relative_to(ROOT)}: {exc}")
            continue
        if json_path.name == "minimal.json":
            for key in ("requirements", "tmps", "cases", "open_questions"):
                if not isinstance(data.get(key), list):
                    errors.append(f"example_contract: {key} must be an array")
        else:
            scenarios = data.get("scenarios")
            if not isinstance(scenarios, list) or not scenarios:
                errors.append("eval_contract: scenarios must be a non-empty array")
            elif len({s.get("id") for s in scenarios if isinstance(s, dict)}) != len(scenarios):
                errors.append("eval_contract: scenario IDs must be unique")
            elif not {f"EVAL-{index:02d}" for index in range(1, 16)}.issubset({s.get("id") for s in scenarios if isinstance(s, dict)}):
                errors.append("eval_contract: scenarios EVAL-01 through EVAL-15 are required")
            else:
                for index, scenario in enumerate(scenarios, 1):
                    if not isinstance(scenario.get("user_prompt"), str) or not scenario["user_prompt"].strip():
                        errors.append(f"eval_contract: scenario {index} needs a reproducible user_prompt")
                    if not isinstance(scenario.get("expected"), list) or not scenario["expected"]:
                        errors.append(f"eval_contract: scenario {index} needs expected assertions")
                    if not isinstance(scenario.get("forbidden"), list) or not scenario["forbidden"]:
                        errors.append(f"eval_contract: scenario {index} needs forbidden behaviors")
                    if scenario.get("id") in {"EVAL-06", "EVAL-07", "EVAL-08"} and not isinstance(
                        scenario.get("materials"), dict
                    ):
                        errors.append(f"eval_contract: {scenario.get('id')} needs reproducible materials")

    # Compile sources without writing __pycache__ files.
    for py_path in (ROOT / "scripts").glob("*.py"):
        try:
            compile(py_path.read_text(encoding="utf-8"), str(py_path), "exec")
        except (UnicodeDecodeError, SyntaxError) as exc:
            errors.append(f"python_syntax: {py_path.relative_to(ROOT)}: {exc}")

    result = {
        "ok": not errors,
        "root": str(ROOT),
        "markdown_files_checked": len(markdown_files),
        "python_scripts_checked": len(list((ROOT / "scripts").glob("*.py"))),
        "errors": errors,
        "warnings": warnings,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
