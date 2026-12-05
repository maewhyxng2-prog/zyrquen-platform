#!/usr/bin/env python3
"""Report test suites that cannot run because they depend on removed legacy modules.

These suites are NOT part of the maintained Python Core gate. They are never deleted and never
reported as PASS: each is probed with a real `pytest --collect-only` and reported as BLOCKED with the
actual missing module names taken from pytest's own output. Exit code is always 0 (report only);
a suite that unexpectedly becomes collectable is flagged so it can be promoted into the gate.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

LEGACY_MODULES = {"apps", "phases", "realitycheck", "scripts", "fastapi", "tests.benchmark"}
TARGETS = [
    "tests_phases",
    "tests",
    "python_core/tests/test_registry_sha256_verification.py",
]


# Files whose legacy imports were stubbed out (`pass # legacy removed`) still collect, so they must be
# actually run: they are BLOCKED only if every failure is a NameError / a removed `apps/` path.
RUN_TARGETS = {"python_core/tests/test_registry_sha256_verification.py"}


def run_probe(target: str) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", target, "-q", "-p", "no:cacheprovider"],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHON_DOTENV_DISABLED": "1"},
    )
    out = proc.stdout + proc.stderr
    errs = re.findall(r"^E\s+(\w+Error:.*)$", out, re.MULTILINE)
    legacy = [e for e in errs if e.startswith("NameError") or "apps/" in e]
    if proc.returncode == 0:
        status = "COLLECTABLE"  # actually passes: promote into the gate
    elif errs and len(legacy) == len(errs):
        status = "BLOCKED"
    else:
        status = "FAILED_UNEXPECTED"
    m = re.search(r"(\d+) failed", out)
    return {
        "target": target,
        "status": status,
        "collected_without_error": 0,
        "files_with_collection_errors": int(m.group(1)) if m else 0,
        "missing_modules": sorted({e.split(":", 1)[1].strip() for e in legacy}),
    }


def probe(target: str) -> dict:
    if not Path(target).exists():
        return {"target": target, "status": "NOT_PRESENT"}
    if target in RUN_TARGETS:
        return run_probe(target)
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", target, "--collect-only", "-q", "-p", "no:cacheprovider"],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHON_DOTENV_DISABLED": "1"},
    )
    out = proc.stdout + proc.stderr
    missing = sorted(set(re.findall(r"No module named '([^']+)'", out)))
    errors = len(re.findall(r"^ERROR ", out, re.MULTILINE))
    m = re.search(r"(\d+) tests? collected", out)
    collected = int(m.group(1)) if m else 0
    legacy_missing = [x for x in missing if x.split(".")[0] in {l.split(".")[0] for l in LEGACY_MODULES}]
    if errors and legacy_missing:
        status = "BLOCKED"
    elif errors or proc.returncode != 0:
        status = "COLLECTION_ERROR"
    else:
        status = "COLLECTABLE"
    return {
        "target": target,
        "status": status,
        "collected_without_error": collected,
        "files_with_collection_errors": errors,
        "missing_modules": missing,
    }


def main() -> int:
    results = [probe(t) for t in TARGETS]
    lines = ["### Legacy-dependent suites (not part of the maintained Python Core gate)", "",
             "| Suite | Status | Collectable tests | Files blocked | Missing modules |", "|---|---|---|---|---|"]
    for r in results:
        lines.append(
            f"| `{r['target']}` | **{r['status']}** | {r.get('collected_without_error', '-')} | "
            f"{r.get('files_with_collection_errors', '-')} | {', '.join(r.get('missing_modules', [])) or '-'} |"
        )
    lines += ["", "BLOCKED = needs modules removed with legacy `apps/`/`phases/`; tests are kept, not run, not PASS.",
              "Not executed here (NOT RUN): the collectable tests inside these suites are outside the maintained gate."]
    text = "\n".join(lines)
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    for r in results:
        if r["status"] == "BLOCKED":
            print(f"::warning title=BLOCKED legacy suite::{r['target']} blocked by missing {r['missing_modules']}")
        elif r["status"] == "COLLECTABLE":
            print(f"::warning title=Suite now collectable::{r['target']} no longer needs legacy modules; promote it into the gate")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
