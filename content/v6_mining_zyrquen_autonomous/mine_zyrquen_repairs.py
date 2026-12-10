#!/usr/bin/env python3
"""ZYRQUEN V6 Autonomous Internal Repair Miner.

Strictly read-only over `/content/zyrquen-platform`.
- Scans non-merge commits across the repository with 2-6 source files changed.
- Supports checkpoint/resume per candidate commit in `/content/v6_mining_zyrquen_autonomous/`.
- Executes real BEFORE (parent + test overlay) and AFTER (commit) tests in isolated
  temporary directories with `python3 -B` (no bytecode pollution).
- Distinguishes VERIFIED, FAILED, and UNVERIFIED with explicit failure linkage evidence.
- Exports VERIFIED repair pairs ONLY to `verified_repairs.jsonl` + SHA256 manifest.
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

DEFAULT_REPO = Path("/content/zyrquen-platform")
DEFAULT_OUT = Path("/content/v6_mining_zyrquen_autonomous")

# Embedded isolated test runner supporting unittest + pure-Python pytest-style def test_*(tmp_path)
ISOLATED_TEST_RUNNER = r"""
import importlib.util
import inspect
import json
import os
import re
import sys
import tempfile
import traceback
import unittest
from pathlib import Path

ws = Path.cwd()
for p in (str(ws), str(ws / "python_core")):
    if p not in sys.path:
        sys.path.insert(0, p)

test_files = json.loads(sys.argv[1])
results = []
total_passed = 0
total_failed = 0
total_errors = 0
failing_ids = []
passing_ids = []
error_types = []

for tf in test_files:
    fpath = (ws / tf).resolve()
    if not fpath.exists():
        total_errors += 1
        failing_ids.append(f"{tf}::MISSING_TEST_FILE")
        results.append({"file": tf, "status": "ERROR", "reason": "missing_file"})
        continue

    mod_name = "zyrq_mine_" + tf.replace("/", "_").replace(".", "_")
    try:
        spec = importlib.util.spec_from_file_location(mod_name, str(fpath))
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load spec for {tf}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
    except Exception as exc:
        tb = traceback.format_exc()
        total_errors += 1
        etype = type(exc).__name__
        error_types.append(etype)
        failing_ids.append(f"{tf}::IMPORT_ERROR::{etype}")
        results.append({
            "file": tf,
            "status": "ERROR",
            "error_type": etype,
            "error": str(exc),
            "traceback": tb[-4000:],
        })
        continue

    loader = unittest.TestLoader()
    suite = loader.loadTestsFromModule(mod)
    ut_count = suite.countTestCases()

    if ut_count > 0:
        class _CollectingResult(unittest.TestResult):
            def __init__(self):
                super().__init__()
                self.passed_tests = []
            def addSuccess(self, test):
                super().addSuccess(test)
                self.passed_tests.append(test.id())

        res = _CollectingResult()
        suite.run(res)
        total_passed += len(res.passed_tests)
        passing_ids.extend(res.passed_tests)

        file_fails = []
        for test, tb in res.failures:
            total_failed += 1
            tid = f"{tf}::{test.id()}"
            failing_ids.append(tid)
            error_types.append("AssertionError")
            file_fails.append({"test": test.id(), "kind": "FAIL", "traceback": tb[-4000:]})
        for test, tb in res.errors:
            total_errors += 1
            tid = f"{tf}::{test.id()}"
            failing_ids.append(tid)
            m = re.search(r"([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception)):", tb) if "re" in globals() else None
            error_types.append(m.group(1) if m else "Error")
            file_fails.append({"test": test.id(), "kind": "ERROR", "traceback": tb[-4000:]})

        results.append({
            "file": tf,
            "runner": "unittest",
            "tests_run": res.testsRun,
            "passed": len(res.passed_tests),
            "failed": len(res.failures),
            "errors": len(res.errors),
            "status": "PASS" if (len(res.failures) == 0 and len(res.errors) == 0) else "FAIL",
            "failures": file_fails,
        })

    # Also run any top-level pytest-style def test_* functions not inside a TestCase
    fn_ran = 0
    fn_fails = []
    fn_passes = 0
    for name, fn in inspect.getmembers(mod, inspect.isfunction):
        if not name.startswith("test_") or getattr(fn, "__module__", None) != mod.__name__:
            continue
        fn_ran += 1
        sig = inspect.signature(fn)
        unsupported_params = [
            p.name for p in sig.parameters.values()
            if p.name not in ("tmp_path",) and p.default is inspect.Parameter.empty
        ]
        if unsupported_params:
            total_errors += 1
            failing_ids.append(f"{tf}::{name}")
            error_types.append("UnsupportedFixtureError")
            fn_fails.append({
                "test": name,
                "kind": "ERROR",
                "traceback": f"Unsupported pytest fixture(s): {unsupported_params}",
            })
            continue
        with tempfile.TemporaryDirectory(prefix="zyrq_tmp_") as tdir:
            kwargs = {"tmp_path": Path(tdir)} if "tmp_path" in sig.parameters else {}
            try:
                fn(**kwargs)
                fn_passes += 1
                total_passed += 1
                passing_ids.append(f"{tf}::{name}")
            except AssertionError:
                tb = traceback.format_exc()
                total_failed += 1
                failing_ids.append(f"{tf}::{name}")
                error_types.append("AssertionError")
                fn_fails.append({"test": name, "kind": "FAIL", "traceback": tb[-4000:]})
            except Exception as exc:
                tb = traceback.format_exc()
                total_errors += 1
                etype = type(exc).__name__
                failing_ids.append(f"{tf}::{name}")
                error_types.append(etype)
                fn_fails.append({"test": name, "kind": "ERROR", "traceback": tb[-4000:]})

    if fn_ran > 0:
        results.append({
            "file": tf,
            "runner": "function_tests",
            "tests_run": fn_ran,
            "passed": fn_passes,
            "failed": sum(1 for x in fn_fails if x["kind"] == "FAIL"),
            "errors": sum(1 for x in fn_fails if x["kind"] == "ERROR"),
            "status": "PASS" if not fn_fails else "FAIL",
            "failures": fn_fails,
        })
    elif ut_count == 0:
        total_errors += 1
        failing_ids.append(f"{tf}::NO_TESTS_DISCOVERED")
        results.append({"file": tf, "status": "ERROR", "reason": "no_tests_discovered"})

overall = "PASS" if (total_failed == 0 and total_errors == 0 and total_passed > 0) else "FAIL"
print("__ZYRQUEN_RUNNER_JSON__" + json.dumps({
    "status": overall,
    "tests_run": total_passed + total_failed + total_errors,
    "passed": total_passed,
    "failed": total_failed,
    "errors": total_errors,
    "passing_ids": passing_ids,
    "failing_ids": failing_ids,
    "error_types": sorted(set(error_types)),
    "file_results": results,
}, ensure_ascii=False))
sys.exit(0 if overall == "PASS" else 1)
"""


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log_line(log_path: Path, msg: str) -> None:
    line = f"[{utc_now()}] {msg}"
    print(line, flush=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(repo), *args],
        text=True,
        errors="replace",
    )


def git_bytes(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def is_test_file(rel: str) -> bool:
    p = Path(rel)
    name = p.name
    parts = set(p.parts)
    return (
        name.startswith("test_")
        or name.endswith("_test.py")
        or ".test." in name
        or "tests" in parts
        or "tests_phases" in parts
        or rel.startswith("src/test/")
    )


def is_doc_or_non_code(rel: str) -> bool:
    p = Path(rel)
    ext = p.suffix.lower()
    if ext in {".md", ".txt", ".json", ".jsonl", ".yml", ".yaml", ".svg", ".jpg", ".png", ".ipynb", ".lock"}:
        return True
    if "docs" in p.parts or "evidence" in p.parts or "public" in p.parts:
        return True
    return False


def is_python_source_file(rel: str) -> bool:
    return rel.endswith(".py") and not is_test_file(rel) and not is_doc_or_non_code(rel)


def extract_diff_symbols(diff_text: str, src_files: Sequence[str]) -> List[str]:
    """Extract Python function/class names and file stems touched in source diffs."""
    symbols: Set[str] = set()
    for f in src_files:
        stem = Path(f).stem
        if stem and stem != "__init__":
            symbols.add(stem)
        symbols.add(f)

    # Also parse `@@ ... @@ def foo` hunk headers and changed `def/class` lines
    for line in diff_text.splitlines():
        m_hunk = re.search(r"@@[^@]*@@\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", line)
        if m_hunk:
            symbols.add(m_hunk.group(1))
        if line.startswith(("+", "-")) and not line.startswith(("+++", "---")):
            m_def = re.match(r"^[+-]\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", line)
            if m_def:
                symbols.add(m_def.group(1))
    return sorted(symbols)


def has_substantive_code_change(diff_text: str) -> bool:
    """Check if diff contains non-comment, non-docstring, non-whitespace code changes."""
    for line in diff_text.splitlines():
        if not line.startswith(("+", "-")) or line.startswith(("+++", "---")):
            continue
        body = line[1:].strip()
        if not body or body.startswith("#"):
            continue
        return True
    return False


def find_linked_existing_tests(
    repo: Path, ref: str, src_files: Sequence[str]
) -> List[str]:
    """For commits without changed test files, find existing repo tests referencing changed modules."""
    tree_files = git(repo, "ls-tree", "-r", "--name-only", ref).splitlines()
    test_candidates = [
        f for f in tree_files
        if f.endswith(".py") and is_test_file(f) and (f.startswith("python_core/tests/") or f.startswith("tests/"))
    ]
    stems = [Path(f).stem for f in src_files if Path(f).stem not in {"__init__", "models"}]
    matched: List[str] = []
    for tf in test_candidates:
        try:
            content = git(repo, "show", f"{ref}:{tf}")
        except subprocess.CalledProcessError:
            continue
        if any(re.search(rf"\b{re.escape(stem)}\b", content) for stem in stems):
            matched.append(tf)
    return sorted(matched)


def extract_tree_to_dir(repo: Path, ref: str, dest: Path) -> None:
    p1 = subprocess.Popen(
        ["git", "-C", str(repo), "archive", ref],
        stdout=subprocess.PIPE,
    )
    assert p1.stdout is not None
    subprocess.check_call(["tar", "-x", "-C", str(dest)], stdin=p1.stdout)
    rc = p1.wait()
    if rc != 0:
        raise RuntimeError(f"git archive {ref} failed with code {rc}")


def run_isolated_tests(
    repo: Path,
    ref: str,
    test_files: Sequence[str],
    overlay_from_ref: Optional[str] = None,
    overlay_files: Sequence[str] = (),
    timeout_sec: int = 120,
) -> Dict[str, Any]:
    if not test_files:
        return {
            "status": "NO_TESTS",
            "tests_run": 0,
            "passed": 0,
            "failed": 0,
            "errors": 0,
            "passing_ids": [],
            "failing_ids": [],
            "error_types": [],
            "file_results": [],
            "raw_tail": "",
        }

    with tempfile.TemporaryDirectory(prefix="zyrq_mine_ws_") as td:
        ws = Path(td)
        extract_tree_to_dir(repo, ref, ws)
        if overlay_from_ref and overlay_files:
            for rel in overlay_files:
                try:
                    data = git_bytes(repo, "show", f"{overlay_from_ref}:{rel}")
                except subprocess.CalledProcessError:
                    continue
                fp = ws / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_bytes(data)

        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["ZYRQUEN_DATA_DIR"] = str(ws / ".tmp_zyrquen_data")
        (ws / ".tmp_zyrquen_data").mkdir(parents=True, exist_ok=True)

        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, "-B", "-c", ISOLATED_TEST_RUNNER, json.dumps(list(test_files))],
                cwd=str(ws),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
            )
            elapsed = round(time.monotonic() - t0, 3)
        except subprocess.TimeoutExpired:
            return {
                "status": "TIMEOUT",
                "tests_run": 0,
                "passed": 0,
                "failed": 0,
                "errors": 1,
                "passing_ids": [],
                "failing_ids": [f"{tf}::TIMEOUT" for tf in test_files],
                "error_types": ["TimeoutExpired"],
                "file_results": [],
                "elapsed_sec": timeout_sec,
                "raw_tail": "Test execution timed out",
            }

        parsed: Optional[Dict[str, Any]] = None
        for line in reversed(proc.stdout.splitlines()):
            if line.startswith("__ZYRQUEN_RUNNER_JSON__"):
                parsed = json.loads(line[len("__ZYRQUEN_RUNNER_JSON__"):])
                break

        if parsed is None:
            return {
                "status": "ERROR",
                "tests_run": 0,
                "passed": 0,
                "failed": 0,
                "errors": 1,
                "passing_ids": [],
                "failing_ids": [f"{tf}::RUNNER_CRASH" for tf in test_files],
                "error_types": ["RunnerCrash"],
                "file_results": [],
                "elapsed_sec": elapsed,
                "raw_tail": (proc.stdout + "\n" + proc.stderr)[-2000:],
            }
        parsed["elapsed_sec"] = elapsed
        return parsed


def build_candidate_list(repo: Path, min_src: int, max_src: int) -> List[Dict[str, Any]]:
    raw = git(
        repo,
        "log",
        "--all",
        "--no-merges",
        "--date=iso-strict",
        "--pretty=format:%H|%P|%ad|%s",
    ).splitlines()

    seen: Set[str] = set()
    candidates: List[Dict[str, Any]] = []
    total_non_merge = 0

    for line in raw:
        parts = line.split("|", 3)
        if len(parts) < 4:
            continue
        sha, parents_raw, date_str, subject = parts
        if sha in seen:
            continue
        seen.add(sha)
        total_non_merge += 1
        parents = [p for p in parents_raw.split() if p]
        if not parents:
            continue
        parent = parents[0]
        changed = git(repo, "diff", "--name-only", parent, sha).splitlines()
        src_files = sorted(f for f in changed if is_python_source_file(f))
        tst_files = sorted(f for f in changed if f.endswith(".py") and is_test_file(f))
        other_files = sorted(f for f in changed if f not in src_files and f not in tst_files)

        if min_src <= len(src_files) <= max_src:
            candidates.append({
                "commit_sha": sha,
                "short_sha": sha[:8],
                "parent_sha": parent,
                "short_parent": parent[:8],
                "date": date_str,
                "subject": subject,
                "source_files": src_files,
                "test_files": tst_files,
                "other_files": other_files,
            })

    return candidates, total_non_merge  # type: ignore[return-value]


def classify_candidate(
    repo: Path,
    cand: Dict[str, Any],
    timeout_sec: int,
) -> Dict[str, Any]:
    sha = cand["commit_sha"]
    parent = cand["parent_sha"]
    subject = cand["subject"]
    src_files: List[str] = cand["source_files"]
    tst_files: List[str] = cand["test_files"]

    # Determine which files existed at parent vs were newly created in commit
    parent_tree = set(git(repo, "ls-tree", "-r", "--name-only", parent).splitlines())
    preexisting_src = [f for f in src_files if f in parent_tree]
    added_src = [f for f in src_files if f not in parent_tree]
    preexisting_tst = [f for f in tst_files if f in parent_tree]
    added_tst = [f for f in tst_files if f not in parent_tree]

    src_diff = git(repo, "diff", parent, sha, "--", *src_files)
    diff_symbols = extract_diff_symbols(src_diff, src_files)
    substantive_change = has_substantive_code_change(src_diff)

    subj_lower = subject.lower()
    is_pure_refactor_msg = subj_lower.startswith(("refactor:", "refactor(", "docs:", "docs(", "chore:", "chore("))

    # Choose evaluation tests: commit test files if present, else existing linked tests
    if tst_files:
        eval_tests = list(tst_files)
        test_selection_mode = "commit_test_files"
    else:
        eval_tests = find_linked_existing_tests(repo, sha, src_files)
        test_selection_mode = "existing_repo_tests_linked_to_src"

    rec: Dict[str, Any] = {
        "commit_sha": sha,
        "short_sha": sha[:8],
        "parent_sha": parent,
        "short_parent": parent[:8],
        "date": cand["date"],
        "subject": subject,
        "source_files": src_files,
        "preexisting_source_files": preexisting_src,
        "added_source_files": added_src,
        "test_files": tst_files,
        "preexisting_test_files": preexisting_tst,
        "added_test_files": added_tst,
        "other_files": cand["other_files"],
        "eval_tests": eval_tests,
        "test_selection_mode": test_selection_mode,
        "changed_source_symbols": diff_symbols,
        "substantive_code_change": substantive_change,
    }

    if not eval_tests:
        rec.update(
            status="UNVERIFIED",
            reason="no_eval_tests_found",
            before_test_results=None,
            after_test_results=None,
            failure_linkage_evidence=None,
        )
        return rec

    if not substantive_change:
        rec.update(
            status="UNVERIFIED",
            reason="no_substantive_source_change",
            before_test_results=None,
            after_test_results=None,
            failure_linkage_evidence=None,
        )
        return rec

    # Run BEFORE: parent tree + commit test files overlaid (if commit touched tests)
    before_res = run_isolated_tests(
        repo,
        parent,
        eval_tests,
        overlay_from_ref=sha if tst_files else None,
        overlay_files=tst_files if tst_files else (),
        timeout_sec=timeout_sec,
    )
    # Run pure parent tests as well when tests already existed at parent
    before_pure_parent = None
    if preexisting_tst:
        before_pure_parent = run_isolated_tests(
            repo,
            parent,
            preexisting_tst,
            timeout_sec=timeout_sec,
        )

    # Run AFTER: commit tree as-is
    after_res = run_isolated_tests(
        repo,
        sha,
        eval_tests,
        timeout_sec=timeout_sec,
    )

    rec["before_test_results"] = before_res
    rec["before_pure_parent_results"] = before_pure_parent
    rec["after_test_results"] = after_res

    # Collect failure tracebacks and error details
    before_tracebacks: List[str] = []
    for fr in before_res.get("file_results", []):
        if fr.get("traceback"):
            before_tracebacks.append(fr["traceback"])
        for fl in fr.get("failures", []):
            if fl.get("traceback"):
                before_tracebacks.append(fl["traceback"])
    before_text = "\n".join(before_tracebacks) + "\n" + str(before_res.get("raw_tail", ""))

    # Check missing third-party / environment dependencies
    missing_mods = re.findall(r"No module named ['\"]([^'\"]+)['\"]", before_text + "\n" + json.dumps(after_res))
    if missing_mods:
        # Distinguish third-party env deps (pytest, torch, fastapi) from repo-internal modules!
        repo_top_pkgs = {"apps", "python_core", "tools", "tests", "v2", "v4", "v5", "tool_center", "restoreproof_backend"}
        external_missing = [m for m in missing_mods if m.split(".")[0] not in repo_top_pkgs]
        if external_missing and after_res.get("status") != "PASS":
            rec.update(
                status="UNVERIFIED",
                reason=f"env_dependency_missing:{','.join(sorted(set(external_missing)))}",
                failure_linkage_evidence=None,
            )
            return rec

    # If AFTER fails, record FAILED
    if after_res.get("status") != "PASS":
        rec.update(
            status="FAILED",
            reason=f"after_tests_failed (passed={after_res.get('passed')}, failed={after_res.get('failed')}, errors={after_res.get('errors')})",
            failure_linkage_evidence=None,
        )
        return rec

    # AFTER passed — now verify BEFORE failed
    if before_res.get("status") != "FAIL":
        rec.update(
            status="UNVERIFIED",
            reason="before_tests_did_not_fail",
            failure_linkage_evidence=None,
        )
        return rec

    # Check if commit is a brand-new feature addition (where all failures are only missing newly added modules/APIs)
    failing_ids = before_res.get("failing_ids", [])
    test_stems = {Path(t).stem for t in eval_tests}
    linked_test_stems = sorted(
        stem for stem in test_stems if any(stem in tid for tid in failing_ids)
    )
    linked_source_symbols = sorted(
        sym for sym in diff_symbols if sym in before_text
    )

    # Check whether BEFORE failure is strictly due to a brand-new file/API introduced in a `feat:` commit
    only_import_errors_on_added_files = False
    if added_src and not preexisting_src:
        only_import_errors_on_added_files = True
    elif before_res.get("failed", 0) == 0 and before_res.get("errors", 0) > 0:
        # Check if every error is ImportError / ModuleNotFoundError / AttributeError for a newly added file or symbol
        added_stems = {Path(f).stem for f in added_src}
        all_missing_new_feat = True
        for fr in before_res.get("file_results", []):
            if fr.get("status") == "PASS":
                continue
            err_type = fr.get("error_type", "")
            err_msg = fr.get("error", "") + fr.get("traceback", "")
            if err_type in ("ModuleNotFoundError", "ImportError"):
                if not any(s in err_msg for s in added_stems) and not subj_lower.startswith("feat"):
                    all_missing_new_feat = False
            else:
                all_missing_new_feat = False
        if all_missing_new_feat and subj_lower.startswith("feat"):
            only_import_errors_on_added_files = True

    linkage = {
        "failing_ids": failing_ids,
        "error_types": before_res.get("error_types", []),
        "linked_source_symbols": linked_source_symbols,
        "linked_test_stems": linked_test_stems,
        "failure_source_linked": bool(linked_source_symbols),
        "failure_test_linked": bool(linked_test_stems),
        "before_pure_parent_failed": bool(
            before_pure_parent and before_pure_parent.get("status") == "FAIL"
        ),
        "only_import_errors_on_added_feature": only_import_errors_on_added_files,
    }
    rec["failure_linkage_evidence"] = linkage

    if is_pure_refactor_msg and not any(w in subj_lower for w in ("fix", "bug", "repair", "error", "fail")):
        rec.update(
            status="UNVERIFIED",
            reason="refactor_or_non_repair_commit",
        )
        return rec

    if only_import_errors_on_added_files:
        rec.update(
            status="UNVERIFIED",
            reason="new_feature_addition_not_bug_repair",
        )
        return rec

    if not (linkage["failure_source_linked"] or linkage["failure_test_linked"]):
        rec.update(
            status="UNVERIFIED",
            reason="failure_not_linked_to_diff",
        )
        return rec

    rec.update(
        status="VERIFIED",
        reason="verified_before_fail_after_pass_linked",
    )
    return rec


def build_verified_jsonl_record(repo: Path, rec: Dict[str, Any]) -> Dict[str, Any]:
    sha = rec["commit_sha"]
    parent = rec["parent_sha"]
    src_files = rec["source_files"]
    before_files: Dict[str, str] = {}
    after_files: Dict[str, str] = {}
    for f in src_files:
        try:
            before_files[f] = git(repo, "show", f"{parent}:{f}")
        except subprocess.CalledProcessError:
            before_files[f] = ""
        try:
            after_files[f] = git(repo, "show", f"{sha}:{f}")
        except subprocess.CalledProcessError:
            after_files[f] = ""

    diff_text = git(repo, "diff", parent, sha, "--", *src_files)
    return {
        "id": f"zyrquen_v6_{rec['short_sha']}",
        "provenance": "real_internal_git_history",
        "repo": "maewhyxng2-prog/zyrquen-platform",
        "commit_sha": sha,
        "parent_sha": parent,
        "date": rec["date"],
        "commit_message": rec["subject"],
        "source_files": src_files,
        "test_files": rec["eval_tests"],
        "test_selection_mode": rec["test_selection_mode"],
        "before_source": before_files,
        "after_source": after_files,
        "source_diff": diff_text,
        "before_test_summary": {
            "status": rec["before_test_results"]["status"],
            "tests_run": rec["before_test_results"]["tests_run"],
            "passed": rec["before_test_results"]["passed"],
            "failed": rec["before_test_results"]["failed"],
            "errors": rec["before_test_results"]["errors"],
            "failing_ids": rec["before_test_results"]["failing_ids"],
            "error_types": rec["before_test_results"]["error_types"],
        },
        "after_test_summary": {
            "status": rec["after_test_results"]["status"],
            "tests_run": rec["after_test_results"]["tests_run"],
            "passed": rec["after_test_results"]["passed"],
            "failed": rec["after_test_results"]["failed"],
            "errors": rec["after_test_results"]["errors"],
        },
        "failure_linkage_evidence": rec["failure_linkage_evidence"],
        "status": "VERIFIED",
    }


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="ZYRQUEN V6 Autonomous Internal Repair Miner")
    parser.add_argument("--repo", type=Path, default=DEFAULT_REPO)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--min-src", type=int, default=2)
    parser.add_argument("--max-src", type=int, default=6)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()

    repo = args.repo.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    cand_dir = out / "candidates"
    cand_dir.mkdir(parents=True, exist_ok=True)
    log_path = out / "execution.log"
    state_path = out / "progress_state.json"
    candidates_path = out / "candidates.json"

    log_line(log_path, f"Starting ZYRQUEN V6 autonomous internal repair mining on {repo}")
    candidates, total_non_merge = build_candidate_list(repo, args.min_src, args.max_src)
    candidates_path.write_text(
        json.dumps(
            {
                "repo": str(repo),
                "head_sha": git(repo, "rev-parse", "HEAD").strip(),
                "total_non_merge_commits": total_non_merge,
                "candidate_count": len(candidates),
                "min_src": args.min_src,
                "max_src": args.max_src,
                "candidates": candidates,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    log_line(
        log_path,
        f"Scanned {total_non_merge} unique non-merge commits; found {len(candidates)} candidate commits with {args.min_src}-{args.max_src} Python source files",
    )

    state: Dict[str, Any] = {"completed": {}}
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            state = {"completed": {}}

    completed: Dict[str, Dict[str, Any]] = state.get("completed", {})
    all_records: List[Dict[str, Any]] = []

    for idx, cand in enumerate(candidates, start=1):
        sha = cand["commit_sha"]
        per_file = cand_dir / f"{cand['short_sha']}.json"
        if sha in completed and per_file.exists():
            rec = json.loads(per_file.read_text(encoding="utf-8"))
            all_records.append(rec)
            log_line(log_path, f"[{idx}/{len(candidates)}] RESUME {cand['short_sha']} -> {rec['status']} ({rec['reason']})")
            continue

        log_line(log_path, f"[{idx}/{len(candidates)}] Evaluating {cand['short_sha']} | {cand['subject'][:72]}")
        rec = classify_candidate(repo, cand, timeout_sec=args.timeout)
        per_file.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
        completed[sha] = {"status": rec["status"], "reason": rec["reason"], "updated_at": utc_now()}
        state_path.write_text(
            json.dumps(
                {
                    "repo": str(repo),
                    "updated_at": utc_now(),
                    "completed": completed,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        all_records.append(rec)
        log_line(log_path, f"[{idx}/{len(candidates)}] RESULT {cand['short_sha']} -> {rec['status']} ({rec['reason']})")

    verified_recs = [r for r in all_records if r["status"] == "VERIFIED"]
    failed_recs = [r for r in all_records if r["status"] == "FAILED"]
    unverified_recs = [r for r in all_records if r["status"] == "UNVERIFIED"]

    dataset_path = out / "verified_repairs.jsonl"
    jsonl_lines = [
        json.dumps(build_verified_jsonl_record(repo, r), ensure_ascii=False)
        for r in verified_recs
    ]
    dataset_path.write_text("\n".join(jsonl_lines) + ("\n" if jsonl_lines else ""), encoding="utf-8")
    dataset_sha = sha256_file(dataset_path)

    summary = {
        "schema": "zyrquen.v6.autonomous_internal_mining_manifest",
        "created_at_utc": utc_now(),
        "repo_path": str(repo),
        "repo_head_sha": git(repo, "rev-parse", "HEAD").strip(),
        "read_only_repo": True,
        "external_repos_used": False,
        "synthetic_pairs_generated": False,
        "training_executed": False,
        "checkpoint_modified": False,
        "git_push_executed": False,
        "total_non_merge_commits_scanned": total_non_merge,
        "candidate_commits_evaluated": len(all_records),
        "counts": {
            "VERIFIED": len(verified_recs),
            "FAILED": len(failed_recs),
            "UNVERIFIED": len(unverified_recs),
        },
        "dataset_jsonl": str(dataset_path),
        "dataset_sha256": dataset_sha,
        "artifacts_sha256": {
            "candidates.json": sha256_file(candidates_path),
            "progress_state.json": sha256_file(state_path),
            "verified_repairs.jsonl": dataset_sha,
            "execution.log": sha256_file(log_path),
        },
        "verified_commits": [
            {
                "commit_sha": r["commit_sha"],
                "parent_sha": r["parent_sha"],
                "subject": r["subject"],
                "source_files": r["source_files"],
                "eval_tests": r["eval_tests"],
                "before_summary": {
                    "passed": r["before_test_results"]["passed"],
                    "failed": r["before_test_results"]["failed"],
                    "errors": r["before_test_results"]["errors"],
                    "failing_ids": r["before_test_results"]["failing_ids"],
                },
                "after_summary": {
                    "passed": r["after_test_results"]["passed"],
                    "failed": r["after_test_results"]["failed"],
                    "errors": r["after_test_results"]["errors"],
                },
                "failure_linkage_evidence": r["failure_linkage_evidence"],
            }
            for r in verified_recs
        ],
        "failed_commits": [
            {"commit_sha": r["commit_sha"], "subject": r["subject"], "reason": r["reason"]}
            for r in failed_recs
        ],
        "unverified_commits": [
            {"commit_sha": r["commit_sha"], "subject": r["subject"], "reason": r["reason"]}
            for r in unverified_recs
        ],
    }
    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    log_line(
        log_path,
        f"Mining complete: VERIFIED={len(verified_recs)}, FAILED={len(failed_recs)}, UNVERIFIED={len(unverified_recs)}, dataset_sha256={dataset_sha}",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
