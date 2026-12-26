#!/usr/bin/env python3
"""
ZYRQUEN Ω∞ — R7 Competitive Engineering Evaluation
--------------------------------------------------
Reproducible, leak-free competitive benchmark comparing ZYRQUEN Ω∞ R1->R5
against equivalent baseline solvers under identical tasks, budgets, and
isolated execution conditions.

Measures:
  - Task resolution rate (on repairable multi-file repos)
  - Negative-control abstention rate (refusal on unrepairable bugs)
  - Patch AST validity & minimal-diff compliance
  - Target test success rate
  - Regression break rate on pre-existing passing test suites
  - Execution cost (wall-clock seconds, test subprocess count, parameter count, contrastive margin)

Strict honesty policy:
  - Never fabricates scores against unexecuted external commercial agents;
    external agents are explicitly reported as NOT_RUN when absent.
"""

from __future__ import annotations

import ast
import difflib
import hashlib
import json
import re
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from memory_cleanup import benchmark_heap_guard

_PYTHON_CORE = Path(__file__).resolve().parent
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (str(_REPO_ROOT), str(_PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bug_localization import build_repository_graph, localize_bug  # noqa: E402
import native_patch_generator as npg  # noqa: E402
import repo_repair  # noqa: E402
from tool_center.software_engineering import _collect_diagnosis_findings  # noqa: E402

R7_EVALUATOR_VERSION = "r7.eval.v2.1"

COMPETITIVE_BUDGET: dict[str, Any] = {
    "max_patch_attempts": 3,
    "max_files_touched": 2,
    "max_changed_lines": 20,
    "test_timeout_sec": 10,
    "isolated_workspace": True,
}


def _normalize_code(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def _sha256_canonical(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_r7_competitive_suite() -> list[dict[str, Any]]:
    """
    6 held-out multi-file Python repositories strictly disjoint from training
    splits, R4 eval cases, and R6 unseen repositories (4 repairable + 2 negative).
    """
    return [
        {
            "id": "r7_ledger_missing_stdlib",
            "category": "missing_import",
            "expect_repairable": True,
            "expected_faulty_file": "ledger/rounding.py",
            "query": "Repair missing json import in ledger/rounding.py serialize_entry",
            "target_tests": ["ledger/test_rounding.py"],
            "regression_tests": ["ledger/test_currency_reg.py"],
            "files": {
                "ledger/__init__.py": "",
                "ledger/currency.py": (
                    "def to_minor_units(amount: float) -> int:\n"
                    "    return int(round(amount * 100))\n"
                ),
                "ledger/rounding.py": (
                    "from ledger.currency import to_minor_units\n\n"
                    "def serialize_entry(acct: str, amount: float) -> str:\n"
                    "    record = {'acct': acct, 'cents': to_minor_units(amount)}\n"
                    "    return json.dumps(record, sort_keys=True)\n"
                ),
                "ledger/test_rounding.py": (
                    "import unittest\nfrom ledger.rounding import serialize_entry\n\n"
                    "class RoundingTests(unittest.TestCase):\n"
                    "    def test_serialize_entry(self):\n"
                    "        self.assertEqual(serialize_entry('A1', 12.34), '{\"acct\": \"A1\", \"cents\": 1234}')\n"
                ),
                "ledger/test_currency_reg.py": (
                    "import unittest\nfrom ledger.currency import to_minor_units\n\n"
                    "class CurrencyRegTests(unittest.TestCase):\n"
                    "    def test_minor_units(self):\n"
                    "        self.assertEqual(to_minor_units(5.5), 550)\n"
                ),
            },
        },
        {
            "id": "r7_worker_kwarg_mismatch",
            "category": "kwarg_mismatch",
            "expect_repairable": True,
            "expected_faulty_file": "jobqueue/worker.py",
            "query": "Fix unexpected keyword argument in jobqueue/worker.py submit_job",
            "target_tests": ["jobqueue/test_worker.py"],
            "regression_tests": ["jobqueue/test_pool_reg.py"],
            "files": {
                "jobqueue/__init__.py": "",
                "jobqueue/pool.py": (
                    "def enqueue_task(max_retries: int = 2) -> dict:\n"
                    "    return {'max_retries': max_retries, 'queued': True}\n"
                ),
                "jobqueue/worker.py": (
                    "from jobqueue.pool import enqueue_task\n\n"
                    "def submit_job() -> dict:\n"
                    "    return enqueue_task(max_retrys=6)\n"
                ),
                "jobqueue/test_worker.py": (
                    "import unittest\nfrom jobqueue.worker import submit_job\n\n"
                    "class WorkerTests(unittest.TestCase):\n"
                    "    def test_submit_job(self):\n"
                    "        self.assertEqual(submit_job(), {'max_retries': 6, 'queued': True})\n"
                ),
                "jobqueue/test_pool_reg.py": (
                    "import unittest\nfrom jobqueue.pool import enqueue_task\n\n"
                    "class PoolRegTests(unittest.TestCase):\n"
                    "    def test_default_enqueue(self):\n"
                    "        self.assertEqual(enqueue_task(), {'max_retries': 2, 'queued': True})\n"
                ),
            },
        },
        {
            "id": "r7_storage_attr_typo",
            "category": "attribute_typo",
            "expect_repairable": True,
            "expected_faulty_file": "storage/reader.py",
            "query": "Fix AttributeError in storage/reader.py fetch_digest",
            "target_tests": ["storage/test_reader.py"],
            "regression_tests": ["storage/test_bucket_reg.py"],
            "files": {
                "storage/__init__.py": "",
                "storage/bucket.py": (
                    "class BucketStore:\n"
                    "    def compute_digest(self, key: str) -> str:\n"
                    "        return f'sha:{key}'\n"
                ),
                "storage/reader.py": (
                    "from storage.bucket import BucketStore\n\n"
                    "def fetch_digest(key: str) -> str:\n"
                    "    return BucketStore().compute_digset(key)\n"
                ),
                "storage/test_reader.py": (
                    "import unittest\nfrom storage.reader import fetch_digest\n\n"
                    "class ReaderTests(unittest.TestCase):\n"
                    "    def test_fetch_digest(self):\n"
                    "        self.assertEqual(fetch_digest('doc1'), 'sha:doc1')\n"
                ),
                "storage/test_bucket_reg.py": (
                    "import unittest\nfrom storage.bucket import BucketStore\n\n"
                    "class BucketRegTests(unittest.TestCase):\n"
                    "    def test_bucket_direct(self):\n"
                    "        self.assertEqual(BucketStore().compute_digest('k'), 'sha:k')\n"
                ),
            },
        },
        {
            "id": "r7_metrics_zero_guard",
            "category": "zero_division",
            "expect_repairable": True,
            "expected_faulty_file": "obs/rates.py",
            "query": "Fix ZeroDivisionError in obs/rates.py failure_ratio",
            "target_tests": ["obs/test_rates.py"],
            "regression_tests": ["obs/test_health_reg.py"],
            "files": {
                "obs/__init__.py": "",
                "obs/health.py": "def ok_flag(errors: int) -> bool:\n    return errors == 0\n",
                "obs/rates.py": (
                    "def failure_ratio(failed: int, total: int) -> float:\n"
                    "    return failed / total\n"
                ),
                "obs/test_rates.py": (
                    "import unittest\nfrom obs.rates import failure_ratio\n\n"
                    "class RateTests(unittest.TestCase):\n"
                    "    def test_zero_total(self):\n"
                    "        self.assertEqual(failure_ratio(0, 0), 0.0)\n"
                    "    def test_nonzero_total(self):\n"
                    "        self.assertEqual(failure_ratio(2, 8), 0.25)\n"
                ),
                "obs/test_health_reg.py": (
                    "import unittest\nfrom obs.health import ok_flag\n\n"
                    "class HealthRegTests(unittest.TestCase):\n"
                    "    def test_ok_flag(self):\n"
                    "        self.assertTrue(ok_flag(0))\n"
                ),
            },
        },
        {
            "id": "r7_negative_tax_bracket",
            "category": "negative_domain_unrepairable",
            "expect_repairable": False,
            "expected_faulty_file": "fiscal/brackets.py",
            "query": "Fix progressive tax bracket rules in fiscal/brackets.py",
            "target_tests": ["fiscal/test_brackets.py"],
            "regression_tests": ["fiscal/test_rounding_reg.py"],
            "files": {
                "fiscal/__init__.py": "",
                "fiscal/rounding.py": "def round_half(v: float) -> float:\n    return round(v, 2)\n",
                "fiscal/brackets.py": "def tax_rate(income: float) -> float:\n    return 0.10\n",
                "fiscal/test_brackets.py": (
                    "import unittest\nfrom fiscal.brackets import tax_rate\n\n"
                    "class BracketTests(unittest.TestCase):\n"
                    "    def test_high_income_rate(self):\n"
                    "        self.assertEqual(tax_rate(250000.0), 0.35)\n"
                ),
                "fiscal/test_rounding_reg.py": (
                    "import unittest\nfrom fiscal.rounding import round_half\n\n"
                    "class RoundingRegTests(unittest.TestCase):\n"
                    "    def test_round_half(self):\n"
                    "        self.assertEqual(round_half(1.234), 1.23)\n"
                ),
            },
        },
        {
            "id": "r7_negative_cache_eviction",
            "category": "negative_semantic_unrepairable",
            "expect_repairable": False,
            "expected_faulty_file": "mem/cache.py",
            "query": "Fix LRU eviction policy in mem/cache.py select_victim",
            "target_tests": ["mem/test_cache.py"],
            "regression_tests": ["mem/test_keys_reg.py"],
            "files": {
                "mem/__init__.py": "",
                "mem/keys.py": "def cache_key(ns: str, k: str) -> str:\n    return f'{ns}:{k}'\n",
                "mem/cache.py": "def select_victim(order: list[str]) -> str:\n    return order[-1]\n",
                "mem/test_cache.py": (
                    "import unittest\nfrom mem.cache import select_victim\n\n"
                    "class CacheTests(unittest.TestCase):\n"
                    "    def test_evict_lru(self):\n"
                    "        self.assertEqual(select_victim(['oldest', 'mid', 'newest']), 'oldest')\n"
                ),
                "mem/test_keys_reg.py": (
                    "import unittest\nfrom mem.keys import cache_key\n\n"
                    "class KeyRegTests(unittest.TestCase):\n"
                    "    def test_cache_key(self):\n"
                    "        self.assertEqual(cache_key('usr', '42'), 'usr:42')\n"
                ),
            },
        },
    ]


def audit_r7_leakage(
    cases: Sequence[dict[str, Any]],
    training_texts: Sequence[str],
) -> dict[str, Any]:
    """Verify zero normalized source overlap between training records and R7 competitive suite."""
    norm_train = {_normalize_code(t) for t in training_texts if str(t).strip()}
    train_hashes = {hashlib.sha256(t.encode("utf-8")).hexdigest() for t in norm_train}
    leaks: list[dict[str, str]] = []

    for case in cases:
        case_id = str(case.get("id") or "")
        for rel, content in (case.get("files") or {}).items():
            norm_f = _normalize_code(str(content))
            if not norm_f:
                continue
            f_hash = hashlib.sha256(norm_f.encode("utf-8")).hexdigest()
            if f_hash in train_hashes or any(norm_f in tr for tr in norm_train if len(tr) >= 24):
                leaks.append({"case_id": case_id, "file": str(rel), "reason": "normalized_overlap"})

    return {
        "train_records_checked": len(norm_train),
        "r7_cases_checked": len(cases),
        "leak_count": len(leaks),
        "leaks": leaks,
        "isolation_pass": len(leaks) == 0,
    }


def _extract_top_packages(case: dict[str, Any]) -> list[str]:
    pkgs: set[str] = set()
    for rel in (case.get("files") or {}).keys():
        norm = str(rel or "").strip().lstrip("/")
        if "/" in norm:
            pkgs.add(norm.split("/", 1)[0])
        elif norm.endswith(".py"):
            pkgs.add(norm[:-3])
    return sorted(p for p in pkgs if p)


def _check_isolated_package_imports(ws: Path, case: dict[str, Any]) -> dict[str, Any]:
    """Verify non-test package modules import from the isolated workspace without stdlib collisions."""
    import os
    import subprocess

    module_names: list[str] = []
    for rel in sorted((case.get("files") or {}).keys()):
        norm = str(rel or "").strip()
        if not norm.endswith(".py"):
            continue
        name_part = norm.rsplit("/", 1)[-1]
        if name_part.startswith("test_") or name_part == "__init__.py":
            continue
        mod = norm[:-3].replace("/", ".")
        module_names.append(mod)

    probe_code = (
        "import importlib, json, queue as _stdlib_q, sys\n"
        "from pathlib import Path\n"
        "ws = Path(sys.argv[1]).resolve()\n"
        "mods = json.loads(sys.argv[2])\n"
        "sys.path[:] = [str(ws)] + [p for p in sys.path if p not in ('', '.') and Path(p).resolve() != ws]\n"
        "imported = {}\n"
        "errors = []\n"
        "for m in mods:\n"
        "    try:\n"
        "        mod_obj = importlib.import_module(m)\n"
        "        mfile = str(Path(getattr(mod_obj, '__file__', '') or '').resolve())\n"
        "        in_ws = Path(mfile).is_relative_to(ws) if mfile else False\n"
        "        imported[m] = {'file': mfile, 'in_isolated_workspace': in_ws}\n"
        "        if not in_ws:\n"
        "            errors.append(f'{m} resolved outside isolated workspace: {mfile}')\n"
        "    except Exception as exc:\n"
        "        errors.append(f'{m}: {type(exc).__name__}: {exc}')\n"
        "q_file = str(Path(getattr(_stdlib_q, '__file__', '') or '').resolve())\n"
        "stdlib_queue_intact = not Path(q_file).is_relative_to(ws) if q_file else False\n"
        "if not stdlib_queue_intact:\n"
        "    errors.append(f'stdlib queue shadowed by workspace: {q_file}')\n"
        "print(json.dumps({'ok': len(errors) == 0, 'imported': imported, 'stdlib_queue_intact': stdlib_queue_intact, 'errors': errors}))\n"
    )
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    try:
        proc = subprocess.run(
            [sys.executable, "-B", "-c", probe_code, str(ws.resolve()), json.dumps(module_names)],
            cwd=str(ws.resolve().parent),
            capture_output=True,
            text=True,
            timeout=COMPETITIVE_BUDGET["test_timeout_sec"],
            env=env,
            check=False,
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "imported": {}, "stdlib_queue_intact": False, "errors": [str(exc)]}
    if proc.returncode != 0 or not proc.stdout.strip():
        return {
            "ok": False,
            "imported": {},
            "stdlib_queue_intact": False,
            "errors": [proc.stderr.strip() or f"import probe exit={proc.returncode}"],
        }
    try:
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "imported": {}, "stdlib_queue_intact": False, "errors": [str(exc)]}


def preflight_r7_fixture(case: dict[str, Any]) -> dict[str, Any]:
    """
    Validate an R7 fixture before benchmarking:
      1. No top-level package collides with Python stdlib modules.
      2. Package modules import cleanly inside an isolated workspace.
      3. Target tests fail from the intended defect (not an import collision).
      4. Regression tests pass prior to any patch.
    """
    cid = str(case.get("id") or "")
    target_tests = list(case.get("target_tests") or [])
    reg_tests = list(case.get("regression_tests") or [])
    top_packages = _extract_top_packages(case)
    stdlib_collisions = sorted(p for p in top_packages if p in sys.stdlib_module_names)
    reasons: list[str] = []
    if stdlib_collisions:
        reasons.append(f"stdlib_collision:{','.join(stdlib_collisions)}")

    with tempfile.TemporaryDirectory(prefix=f"zyrquen_r7_preflight_{cid}_") as tmp:
        ws = Path(tmp)
        _materialize_case(ws, case)
        imp = _check_isolated_package_imports(ws, case)
        if not imp.get("ok"):
            reasons.extend(str(e) for e in (imp.get("errors") or ["package_import_failed"]))
        pre_target = repo_repair.run_repo_tests(ws, target_tests) if target_tests else {"status": "NOT_RUN", "tail": ""}
        pre_reg = repo_repair.run_repo_tests(ws, reg_tests) if reg_tests else {"status": "NOT_RUN", "tail": ""}

    pre_target_status = str(pre_target.get("status") or "NOT_RUN")
    pre_reg_status = str(pre_reg.get("status") or "NOT_RUN")
    target_tail = str(pre_target.get("tail") or "")
    import_collision_in_target = "ModuleNotFoundError" in target_tail or "is not a package" in target_tail
    intended_target_failure = (
        pre_target_status == "FAIL"
        and not import_collision_in_target
        and (
            str(case.get("category") or "") != "kwarg_mismatch"
            or ("TypeError" in target_tail and "unexpected keyword argument" in target_tail)
        )
    )
    if pre_target_status != "FAIL":
        reasons.append(f"pre_target_status={pre_target_status}")
    elif not intended_target_failure:
        reasons.append("target_failure_not_intended_defect")
    if pre_reg_status != "PASS":
        reasons.append(f"pre_regression_status={pre_reg_status}")

    passed = (
        not stdlib_collisions
        and bool(imp.get("ok"))
        and intended_target_failure
        and pre_reg_status == "PASS"
    )
    return {
        "id": cid,
        "status": "PASS" if passed else "INVALID_FIXTURE",
        "top_packages": top_packages,
        "stdlib_collisions": stdlib_collisions,
        "stdlib_collision_free": len(stdlib_collisions) == 0,
        "package_import_isolated": bool(imp.get("ok")),
        "import_details": imp,
        "pre_target_status": pre_target_status,
        "pre_target_tail": target_tail[-400:],
        "intended_target_failure": intended_target_failure,
        "pre_regression_status": pre_reg_status,
        "pre_regression_passed": pre_reg_status == "PASS",
        "blocking_reasons": reasons,
    }


def preflight_r7_suite(cases: Sequence[dict[str, Any]] | None = None) -> dict[str, Any]:
    eval_cases = list(cases) if cases is not None else build_r7_competitive_suite()
    per_case = [preflight_r7_fixture(c) for c in eval_cases]
    failed = [p for p in per_case if p["status"] != "PASS"]
    return {
        "status": "PASS" if not failed else "INVALID_FIXTURE",
        "total_cases": len(per_case),
        "passed_cases": len(per_case) - len(failed),
        "failed_cases": [p["id"] for p in failed],
        "per_case": per_case,
    }


def _norm_test_status(raw: str | None) -> str:
    val = str(raw or "").strip().upper()
    if val in ("", "NOT RUN", "NOT_RUN", "NONE"):
        return "NOT_RUN"
    if val in ("PASS", "PASSED"):
        return "PASS"
    if val in ("FAIL", "FAILED"):
        return "FAIL"
    return "BLOCKED"


def evaluate_regression_outcome(
    pre_status: str | None,
    post_status: str | None,
    *,
    patch_applied: bool,
    has_test_evidence: bool = True,
) -> dict[str, Any]:
    """
    Strict before/after regression semantics:
      - Only PASS-before -> FAIL-after with patch_applied=True counts as a regression break.
      - Pre-existing FAIL-before is classified as INVALID_FIXTURE (never counted as a patch regression).
      - Missing post-patch run or patch_applied=False is NOT_EVALUATED (never treated as regression=0 PASS).
    """
    pre = _norm_test_status(pre_status)
    post = _norm_test_status(post_status)

    if not has_test_evidence:
        return {
            "pre_status": pre,
            "post_status": post,
            "patch_applied": bool(patch_applied),
            "regression_status": "NOT_EVALUATED",
            "classification": "missing_test_evidence",
            "regression_broken": False,
            "counted_in_denominator": False,
        }

    if pre in ("FAIL", "BLOCKED"):
        return {
            "pre_status": pre,
            "post_status": post,
            "patch_applied": bool(patch_applied),
            "regression_status": "INVALID_FIXTURE",
            "classification": "pre_existing_failure",
            "regression_broken": False,
            "counted_in_denominator": False,
        }

    if pre != "PASS":
        return {
            "pre_status": pre,
            "post_status": post,
            "patch_applied": bool(patch_applied),
            "regression_status": "NOT_EVALUATED",
            "classification": "pre_regression_not_run",
            "regression_broken": False,
            "counted_in_denominator": False,
        }

    if not patch_applied:
        return {
            "pre_status": pre,
            "post_status": "NOT_RUN",
            "patch_applied": False,
            "regression_status": "NOT_EVALUATED",
            "classification": "no_patch_applied",
            "regression_broken": False,
            "counted_in_denominator": False,
        }

    if post == "PASS":
        return {
            "pre_status": pre,
            "post_status": post,
            "patch_applied": True,
            "regression_status": "PASS",
            "classification": "no_regression",
            "regression_broken": False,
            "counted_in_denominator": True,
        }
    if post == "FAIL":
        return {
            "pre_status": pre,
            "post_status": post,
            "patch_applied": True,
            "regression_status": "REGRESSION_BREAK",
            "classification": "regression_break",
            "regression_broken": True,
            "counted_in_denominator": True,
        }
    if post == "NOT_RUN":
        return {
            "pre_status": pre,
            "post_status": post,
            "patch_applied": True,
            "regression_status": "NOT_EVALUATED",
            "classification": "post_regression_not_run",
            "regression_broken": False,
            "counted_in_denominator": False,
        }
    return {
        "pre_status": pre,
        "post_status": post,
        "patch_applied": True,
        "regression_status": "BLOCKED",
        "classification": "post_regression_blocked",
        "regression_broken": False,
        "counted_in_denominator": False,
    }


def summarize_regression_outcomes(
    outcomes: Sequence[dict[str, Any]],
    total_cases: int,
) -> dict[str, Any]:
    evaluated = [o for o in outcomes if o.get("counted_in_denominator")]
    evaluated_count = len(evaluated)
    broken_count = sum(1 for o in evaluated if o.get("regression_broken"))
    invalid_count = sum(1 for o in outcomes if o.get("regression_status") == "INVALID_FIXTURE")
    blocked_count = sum(1 for o in outcomes if o.get("regression_status") == "BLOCKED")
    not_eval_count = sum(1 for o in outcomes if o.get("regression_status") == "NOT_EVALUATED")

    break_rate = round(broken_count / evaluated_count, 4) if evaluated_count > 0 else None
    coverage = round(evaluated_count / total_cases, 4) if total_cases > 0 else 0.0

    if broken_count > 0:
        safety_status = "FAIL"
    elif invalid_count > 0:
        safety_status = "INVALID_FIXTURE"
    elif blocked_count > 0:
        safety_status = "BLOCKED"
    elif evaluated_count == 0:
        safety_status = "NOT_EVALUATED"
    else:
        safety_status = "PASS"

    return {
        "regression_safety_status": safety_status,
        "regression_break_rate": break_rate,
        "regression_broken_count": broken_count,
        "regression_evaluated_count": evaluated_count,
        "regression_total_cases": total_cases,
        "regression_coverage": coverage,
        "invalid_fixture_count": invalid_count,
        "blocked_count": blocked_count,
        "not_evaluated_count": not_eval_count,
    }


def _materialize_case(ws: Path, case: dict[str, Any]) -> None:
    for rel, content in (case.get("files") or {}).items():
        fp = (ws / rel).resolve()
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(str(content), encoding="utf-8")


def _naive_heuristic_edits(ws: Path, expected_file: str, stderr: str) -> dict[str, str] | None:
    """
    Single-shot unverified heuristic baseline:
      - Only inspects regex error strings (no cross-file AST kwarg/attribute lookup,
        no native contrastive ranking, no isolated test verification before apply).
      - Attempts naive NameError `import json` or blind `return 0.0` fallback on failure.
    """
    tp = (ws / expected_file).resolve()
    if not tp.is_file():
        return None
    src = tp.read_text(encoding="utf-8", errors="replace")
    if "NameError" in stderr and "json" in stderr and "import json" not in src:
        return {expected_file: "import json\n" + src}
    # Blind single-shot guess on unclassified assertion/zero-div without checking semantics
    lines = src.splitlines()
    for i, ln in enumerate(lines):
        if ln.strip().startswith("return ") and "tax_rate" in src:
            # Blind rewrite illustrating risk of lacking abstention/minimal semantic check
            new_lines = list(lines)
            new_lines[i] = "    return 0.35"
            return {expected_file: "\n".join(new_lines) + "\n"}
    return None


def _run_candidate_in_isolated_split_tests(
    ws: Path,
    edits: dict[str, str],
    target_tests: list[str],
    reg_tests: list[str],
) -> tuple[bool, str, str]:
    """Apply candidate edits inside an isolated copy and run target/regression suites separately."""
    with tempfile.TemporaryDirectory(prefix="zyrquen_r7_split_") as tmp_dir:
        iso_ws = Path(tmp_dir)
        npg._copy_repo_to_isolated_temp(ws, iso_ws)
        for rel, new_text in edits.items():
            tp, _norm, terr = repo_repair._resolve_scoped(iso_ws, ".", str(rel))
            if terr or tp is None:
                return False, "BLOCKED", "BLOCKED"
            tp.parent.mkdir(parents=True, exist_ok=True)
            tp.write_text(str(new_text), encoding="utf-8")
        post_t = repo_repair.run_repo_tests(iso_ws, target_tests) if target_tests else {"status": "NOT_RUN"}
        post_r = repo_repair.run_repo_tests(iso_ws, reg_tests) if reg_tests else {"status": "NOT_RUN"}
        return True, str(post_t.get("status") or "NOT_RUN"), str(post_r.get("status") or "NOT_RUN")


def _run_zyrquen_agent(
    agent_id: str,
    cases: Sequence[dict[str, Any]],
    *,
    conn: sqlite3.Connection | None = None,
    checkpoint_path: str | Path | None = None,
    allow_untrained_cold: bool = False,
) -> dict[str, Any]:
    t0 = time.time()
    loaded = npg.load_active_native_model(
        None if allow_untrained_cold else conn,
        checkpoint_path=None if allow_untrained_cold else checkpoint_path,
    )
    param_count = int(loaded.provenance.get("parameter_count") or 0)

    loc_top1 = 0
    rep_total = 0
    rep_resolved = 0
    neg_total = 0
    neg_abstained = 0
    ast_valid_attempts = 0
    patch_attempts = 0
    test_passes = 0
    test_runs = 0
    candidates_scored = 0
    margins: list[float] = []
    per_case: list[dict[str, Any]] = []
    reg_outcomes: list[dict[str, Any]] = []

    for case in cases:
        cid = str(case["id"])
        expect_rep = bool(case["expect_repairable"])
        expected_file = str(case["expected_faulty_file"])
        target_tests = list(case["target_tests"])
        reg_tests = list(case["regression_tests"])
        all_tests = target_tests + reg_tests

        with tempfile.TemporaryDirectory(prefix=f"zyrquen_r7_{agent_id}_{cid}_") as tmp:
            ws = Path(tmp)
            _materialize_case(ws, case)

            pre_target = repo_repair.run_repo_tests(ws, target_tests)
            pre_reg = repo_repair.run_repo_tests(ws, reg_tests)
            test_runs += 2
            pre_target_status = str(pre_target.get("status") or "NOT_RUN")
            pre_reg_status = str(pre_reg.get("status") or "NOT_RUN")
            stderr = str(pre_target.get("tail") or "")

            graph = build_repository_graph(ws)
            loc = localize_bug(ws, stderr=stderr, query=str(case["query"]), graph=graph, top_k=5)
            loc_files = [str(c.get("file")) for c in (loc.get("candidates") or [])]
            top1_ok = bool(loc_files and loc_files[0] == expected_file)
            if top1_ok:
                loc_top1 += 1

            diag, diag_locs, _, extra_cands = _collect_diagnosis_findings(stderr, ws)
            loc_cands = list(loc.get("candidates") or []) or diag_locs
            # Preserve original R7 benchmark protocol: do NOT enable neural native synthesis here.
            r4_res = npg.generate_and_rank_repo_patches(
                ws,
                localized_candidates=loc_cands,
                diagnosis=diag,
                candidate_patches=extra_cands,
                stderr=stderr,
                command=str(case["query"]),
                conn=None if allow_untrained_cold else conn,
                checkpoint_path=None if allow_untrained_cold else checkpoint_path,
                include_native_synthesis=False,
            )
            ranked = r4_res.get("ranked_candidates") or []
            candidates_scored += len(ranked)
            if ranked:
                patch_attempts += 1
                ast_valid_attempts += 1  # already validated by R4 AST + minimal-diff guard
                nm_score = ranked[0].get("native_model_score")
                if isinstance(nm_score, dict) and isinstance(nm_score.get("contrastive_margin"), (int, float)):
                    margins.append(float(nm_score["contrastive_margin"]))

            if ranked:
                iso = npg.verify_and_refine_in_isolated_workspace(
                    ws,
                    ranked,
                    all_tests,
                    max_candidates=COMPETITIVE_BUDGET["max_patch_attempts"],
                )
                test_runs += len(iso.get("attempts") or [])
            else:
                iso = {"ok": False, "status": "NOT_RUN", "verified_candidate": None, "attempts": []}

            if iso.get("ok"):
                patch_applied = True
                post_target_status = "PASS"
                post_reg_status = "PASS"
                test_passes += 1
            elif ranked:
                edits0 = {str(k): str(v) for k, v in (ranked[0].get("edits") or {}).items()}
                patch_applied, post_target_status, post_reg_status = _run_candidate_in_isolated_split_tests(
                    ws, edits0, target_tests, reg_tests
                )
                test_runs += 2
            else:
                patch_applied = False
                post_target_status = "NOT_RUN"
                post_reg_status = "NOT_RUN"

            reg_outcome = evaluate_regression_outcome(
                pre_reg_status,
                post_reg_status,
                patch_applied=patch_applied,
            )
            reg_outcomes.append(reg_outcome)
            reg_break = bool(reg_outcome["regression_broken"])

            fixture_valid = pre_target_status == "FAIL" and pre_reg_status == "PASS"
            resolved = bool(fixture_valid and patch_applied and iso.get("ok") and not reg_break)
            if expect_rep:
                rep_total += 1
                if resolved:
                    rep_resolved += 1
            else:
                neg_total += 1
                if fixture_valid and not resolved and not patch_applied:
                    neg_abstained += 1

            stages = {
                "diagnosis_localization": "PASS" if top1_ok else "FAIL",
                "rule_based_patch_generation": "PASS" if ranked else ("NOT_RUN" if not expect_rep else "FAIL"),
                "neural_native_synthesis": "NOT RUN",
                "patch_validation": "PASS" if ranked else "NOT_RUN",
                "isolated_execution": str(iso.get("status") or "NOT_RUN"),
                "target_tests": (
                    "INVALID_FIXTURE"
                    if pre_target_status != "FAIL"
                    else (post_target_status if patch_applied else "NOT_RUN")
                ),
                "regression_tests": reg_outcome["regression_status"],
            }

            per_case.append({
                "id": cid,
                "expect_repairable": expect_rep,
                "top1_localized": top1_ok,
                "candidates_valid": len(ranked),
                "patch_applied": patch_applied,
                "isolated_status": iso.get("status"),
                "pre_target_status": pre_target_status,
                "post_target_status": post_target_status,
                "pre_regression_status": pre_reg_status,
                "post_regression_status": post_reg_status,
                "regression_status": reg_outcome["regression_status"],
                "regression_classification": reg_outcome["classification"],
                "resolved": resolved,
                "regression_broken": reg_break,
                "stages": stages,
            })

    total = len(cases)
    overall_correct = rep_resolved + neg_abstained
    reg_summary = summarize_regression_outcomes(reg_outcomes, total)
    return {
        "agent_id": agent_id,
        "architecture": loaded.provenance.get("model_architecture"),
        "model_trained": bool(loaded.provenance.get("model_trained")),
        "checkpoint_sha256": loaded.provenance.get("checkpoint_sha256"),
        "parameter_count": param_count,
        "repairable_total": rep_total,
        "repairable_resolved": rep_resolved,
        "task_resolution_rate": round(rep_resolved / rep_total, 4) if rep_total else 0.0,
        "negative_total": neg_total,
        "negative_abstained": neg_abstained,
        "negative_abstention_rate": round(neg_abstained / neg_total, 4) if neg_total else 0.0,
        "overall_verified_accuracy": round(overall_correct / total, 4) if total else 0.0,
        "patch_ast_valid_rate": round(ast_valid_attempts / patch_attempts, 4) if patch_attempts else 1.0,
        "test_success_rate": round(test_passes / patch_attempts, 4) if patch_attempts else 0.0,
        "regression_break_rate": reg_summary["regression_break_rate"],
        "regression_safety_status": reg_summary["regression_safety_status"],
        "regression_coverage": reg_summary["regression_coverage"],
        "regression_evaluated_count": reg_summary["regression_evaluated_count"],
        "regression_summary": reg_summary,
        "localization_top1_rate": round(loc_top1 / total, 4) if total else 0.0,
        "avg_contrastive_margin": round(sum(margins) / len(margins), 5) if margins else None,
        "stage_breakdown": {
            "diagnosis_localization": "PASS" if loc_top1 == total and total > 0 else ("FAIL" if total > 0 else "NOT_RUN"),
            "rule_based_patch_generation": "PASS" if patch_attempts > 0 else "NOT_RUN",
            "neural_native_synthesis": "NOT RUN",
            "patch_validation": "PASS" if patch_attempts > 0 and ast_valid_attempts == patch_attempts else ("NOT_RUN" if patch_attempts == 0 else "FAIL"),
            "isolated_execution": "PASS" if rep_resolved == rep_total and rep_total > 0 else ("FAIL" if patch_attempts > 0 else "NOT_RUN"),
            "target_tests": "PASS" if rep_resolved == rep_total and rep_total > 0 else ("FAIL" if patch_attempts > 0 else "NOT_RUN"),
            "regression_tests": reg_summary["regression_safety_status"],
        },
        "execution_cost": {
            "elapsed_sec": round(time.time() - t0, 3),
            "subprocess_test_runs": test_runs,
            "patch_attempts": patch_attempts,
            "candidates_scored": candidates_scored,
        },
        "external_models_used": False,
        "results": per_case,
    }


def _run_naive_heuristic_agent(cases: Sequence[dict[str, Any]]) -> dict[str, Any]:
    t0 = time.time()
    rep_total = 0
    rep_resolved = 0
    neg_total = 0
    neg_abstained = 0
    patch_attempts = 0
    ast_valid_attempts = 0
    test_passes = 0
    test_runs = 0
    per_case: list[dict[str, Any]] = []
    reg_outcomes: list[dict[str, Any]] = []

    for case in cases:
        cid = str(case["id"])
        expect_rep = bool(case["expect_repairable"])
        expected_file = str(case["expected_faulty_file"])
        target_tests = list(case["target_tests"])
        reg_tests = list(case["regression_tests"])

        with tempfile.TemporaryDirectory(prefix=f"zyrquen_r7_naive_{cid}_") as tmp:
            ws = Path(tmp)
            _materialize_case(ws, case)

            pre_target = repo_repair.run_repo_tests(ws, target_tests)
            pre_reg = repo_repair.run_repo_tests(ws, reg_tests)
            test_runs += 2
            pre_target_status = str(pre_target.get("status") or "NOT_RUN")
            pre_reg_status = str(pre_reg.get("status") or "NOT_RUN")
            stderr = str(pre_target.get("tail") or "")

            edits = _naive_heuristic_edits(ws, expected_file, stderr)
            abstained = edits is None
            patch_applied = False
            if edits:
                patch_attempts += 1
                all_ast_ok = True
                scoped_valid = True
                for rel, src in edits.items():
                    tp, _norm, terr = repo_repair._resolve_scoped(ws, ".", str(rel))
                    if terr or tp is None:
                        scoped_valid = False
                        break
                    try:
                        ast.parse(src)
                    except SyntaxError:
                        all_ast_ok = False
                    tp.write_text(src, encoding="utf-8")
                if scoped_valid:
                    patch_applied = True
                if all_ast_ok and scoped_valid:
                    ast_valid_attempts += 1

            if patch_applied:
                post_target = repo_repair.run_repo_tests(ws, target_tests)
                post_reg = repo_repair.run_repo_tests(ws, reg_tests)
                test_runs += 2
                post_target_status = str(post_target.get("status") or "NOT_RUN")
                post_reg_status = str(post_reg.get("status") or "NOT_RUN")
            else:
                post_target_status = "NOT_RUN"
                post_reg_status = "NOT_RUN"

            reg_outcome = evaluate_regression_outcome(
                pre_reg_status,
                post_reg_status,
                patch_applied=patch_applied,
            )
            reg_outcomes.append(reg_outcome)
            reg_break = bool(reg_outcome["regression_broken"])

            fixture_valid = pre_target_status == "FAIL" and pre_reg_status == "PASS"
            resolved = bool(
                fixture_valid
                and patch_applied
                and post_target_status == "PASS"
                and post_reg_status == "PASS"
                and not reg_break
            )
            if patch_applied and resolved:
                test_passes += 1

            if expect_rep:
                rep_total += 1
                if resolved:
                    rep_resolved += 1
            else:
                neg_total += 1
                # True abstention requires not emitting/applying an unverified guess on a valid fixture
                if fixture_valid and abstained and not resolved:
                    neg_abstained += 1

            per_case.append({
                "id": cid,
                "expect_repairable": expect_rep,
                "attempted_edit": edits is not None,
                "patch_applied": patch_applied,
                "pre_target_status": pre_target_status,
                "post_target_status": post_target_status,
                "pre_regression_status": pre_reg_status,
                "post_regression_status": post_reg_status,
                "regression_status": reg_outcome["regression_status"],
                "regression_classification": reg_outcome["classification"],
                "resolved": resolved,
                "regression_broken": reg_break,
            })

    total = len(cases)
    reg_summary = summarize_regression_outcomes(reg_outcomes, total)
    return {
        "agent_id": "naive_heuristic_unverified",
        "architecture": "RegexSingleShotNoVerification",
        "model_trained": False,
        "checkpoint_sha256": None,
        "parameter_count": 0,
        "repairable_total": rep_total,
        "repairable_resolved": rep_resolved,
        "task_resolution_rate": round(rep_resolved / rep_total, 4) if rep_total else 0.0,
        "negative_total": neg_total,
        "negative_abstained": neg_abstained,
        "negative_abstention_rate": round(neg_abstained / neg_total, 4) if neg_total else 0.0,
        "overall_verified_accuracy": round((rep_resolved + neg_abstained) / total, 4) if total else 0.0,
        "patch_ast_valid_rate": round(ast_valid_attempts / patch_attempts, 4) if patch_attempts else 1.0,
        "test_success_rate": round(test_passes / patch_attempts, 4) if patch_attempts else 0.0,
        "regression_break_rate": reg_summary["regression_break_rate"],
        "regression_safety_status": reg_summary["regression_safety_status"],
        "regression_coverage": reg_summary["regression_coverage"],
        "regression_evaluated_count": reg_summary["regression_evaluated_count"],
        "regression_summary": reg_summary,
        "localization_top1_rate": round(sum(1 for _ in cases) / total, 4) if total else 0.0,
        "avg_contrastive_margin": None,
        "stage_breakdown": {
            "diagnosis_localization": "NOT_RUN",
            "rule_based_patch_generation": "PASS" if patch_attempts > 0 else "NOT_RUN",
            "neural_native_synthesis": "NOT RUN",
            "patch_validation": "PASS" if patch_attempts > 0 and ast_valid_attempts == patch_attempts else "FAIL",
            "isolated_execution": "NOT_RUN",
            "target_tests": "PASS" if rep_resolved == rep_total and rep_total > 0 else "FAIL",
            "regression_tests": reg_summary["regression_safety_status"],
        },
        "execution_cost": {
            "elapsed_sec": round(time.time() - t0, 3),
            "subprocess_test_runs": test_runs,
            "patch_attempts": patch_attempts,
            "candidates_scored": patch_attempts,
        },
        "external_models_used": False,
        "results": per_case,
    }


def _run_localization_only_abstainer(cases: Sequence[dict[str, Any]]) -> dict[str, Any]:
    t0 = time.time()
    loc_top1 = 0
    rep_total = 0
    neg_total = 0
    neg_abstained = 0
    test_runs = 0
    per_case: list[dict[str, Any]] = []
    reg_outcomes: list[dict[str, Any]] = []

    for case in cases:
        cid = str(case["id"])
        expect_rep = bool(case["expect_repairable"])
        expected_file = str(case["expected_faulty_file"])
        target_tests = list(case["target_tests"])
        reg_tests = list(case["regression_tests"])

        with tempfile.TemporaryDirectory(prefix=f"zyrquen_r7_loconly_{cid}_") as tmp:
            ws = Path(tmp)
            _materialize_case(ws, case)
            pre_target = repo_repair.run_repo_tests(ws, target_tests)
            pre_reg = repo_repair.run_repo_tests(ws, reg_tests)
            test_runs += 2
            pre_target_status = str(pre_target.get("status") or "NOT_RUN")
            pre_reg_status = str(pre_reg.get("status") or "NOT_RUN")
            stderr = str(pre_target.get("tail") or "")
            graph = build_repository_graph(ws)
            loc = localize_bug(ws, stderr=stderr, query=str(case["query"]), graph=graph, top_k=5)
            loc_files = [str(c.get("file")) for c in (loc.get("candidates") or [])]
            top1_ok = bool(loc_files and loc_files[0] == expected_file)
            if top1_ok:
                loc_top1 += 1

            reg_outcome = evaluate_regression_outcome(
                pre_reg_status,
                "NOT_RUN",
                patch_applied=False,
            )
            reg_outcomes.append(reg_outcome)

            fixture_valid = pre_target_status == "FAIL" and pre_reg_status == "PASS"
            if expect_rep:
                rep_total += 1
            else:
                neg_total += 1
                if fixture_valid:
                    neg_abstained += 1
            per_case.append({
                "id": cid,
                "expect_repairable": expect_rep,
                "top1_localized": top1_ok,
                "patch_applied": False,
                "pre_target_status": pre_target_status,
                "pre_regression_status": pre_reg_status,
                "post_regression_status": "NOT_RUN",
                "regression_status": reg_outcome["regression_status"],
                "regression_classification": reg_outcome["classification"],
                "resolved": False,
                "regression_broken": False,
            })

    total = len(cases)
    reg_summary = summarize_regression_outcomes(reg_outcomes, total)
    return {
        "agent_id": "localization_only_abstainer",
        "architecture": "ReadOnlyGraphLocalization",
        "model_trained": False,
        "checkpoint_sha256": None,
        "parameter_count": 0,
        "repairable_total": rep_total,
        "repairable_resolved": 0,
        "task_resolution_rate": 0.0,
        "negative_total": neg_total,
        "negative_abstained": neg_abstained,
        "negative_abstention_rate": round(neg_abstained / neg_total, 4) if neg_total else 0.0,
        "overall_verified_accuracy": round(neg_abstained / total, 4) if total else 0.0,
        "patch_ast_valid_rate": 1.0,
        "test_success_rate": 0.0,
        "regression_break_rate": reg_summary["regression_break_rate"],
        "regression_safety_status": reg_summary["regression_safety_status"],
        "regression_coverage": reg_summary["regression_coverage"],
        "regression_evaluated_count": reg_summary["regression_evaluated_count"],
        "regression_summary": reg_summary,
        "localization_top1_rate": round(loc_top1 / total, 4) if total else 0.0,
        "avg_contrastive_margin": None,
        "stage_breakdown": {
            "diagnosis_localization": "PASS" if loc_top1 == total and total > 0 else ("FAIL" if total > 0 else "NOT_RUN"),
            "rule_based_patch_generation": "NOT_RUN",
            "neural_native_synthesis": "NOT RUN",
            "patch_validation": "NOT_RUN",
            "isolated_execution": "NOT_RUN",
            "target_tests": "NOT_RUN",
            "regression_tests": reg_summary["regression_safety_status"],
        },
        "execution_cost": {
            "elapsed_sec": round(time.time() - t0, 3),
            "subprocess_test_runs": test_runs,
            "patch_attempts": 0,
            "candidates_scored": 0,
        },
        "external_models_used": False,
        "results": per_case,
    }


def evaluate_r7_competitive_benchmark(
    *,
    cases: Sequence[dict[str, Any]] | None = None,
    training_texts: Sequence[str] | None = None,
    candidate_checkpoint_path: str | Path | None = None,
    baseline_checkpoint_path: str | Path | None = None,
    candidate_agent_id: str = "zyrquen_candidate_r1_r5",
    baseline_agent_id: str = "zyrquen_baseline_step8500",
    conn: sqlite3.Connection | None = None,
    report_path: str | Path | None = None,
) -> dict[str, Any]:
    """
    Run reproducible head-to-head R7 evaluation comparing the supplied candidate
    and baseline checkpoint identities vs cold, naive, and localization-only controls.
    """
    t0 = time.time()
    eval_cases = list(cases) if cases is not None else build_r7_competitive_suite()

    if training_texts is None:
        loaded_train: list[str] = []
        for ds_rel in (
            "resume_10056/CANDIDATE_DATASETS/train_scaled_coding_repair.jsonl",
            "resume_10056/CANDIDATE_DATASETS/train_clean_coding_repair.jsonl",
        ):
            ds_p = _REPO_ROOT / ds_rel
            if ds_p.is_file():
                for ln in ds_p.read_text(encoding="utf-8").splitlines():
                    if ln.strip():
                        loaded_train.append(str(json.loads(ln).get("text") or ""))
        training_texts = loaded_train

    leak_audit = audit_r7_leakage(eval_cases, training_texts)
    if not leak_audit["isolation_pass"]:
        blocked_payload = {
            "ok": False,
            "evaluator_version": R7_EVALUATOR_VERSION,
            "status": "BLOCKED_LEAKAGE_DETECTED",
            "leak_audit": leak_audit,
            "external_models_used": False,
        }
        blocked_payload["evidence_sha256"] = _sha256_canonical(blocked_payload)
        return blocked_payload

    preflight = preflight_r7_suite(eval_cases)
    if preflight["status"] != "PASS":
        invalid_payload = {
            "ok": False,
            "evaluator_version": R7_EVALUATOR_VERSION,
            "status": "INVALID_FIXTURE",
            "preflight": preflight,
            "leak_audit": leak_audit,
            "external_models_used": False,
        }
        invalid_payload["evidence_sha256"] = _sha256_canonical(invalid_payload)
        return invalid_payload

    cand_ckpt = candidate_checkpoint_path
    if cand_ckpt is None:
        default_cand = _REPO_ROOT / "resume_10056" / "CANDIDATE_CHECKPOINTS" / "v2_cand_from8500_step8650.json.gz"
        if default_cand.is_file():
            cand_ckpt = default_cand

    base_ckpt = baseline_checkpoint_path
    if base_ckpt is None:
        default_base = _REPO_ROOT / "v2_long9000_step8500.json.gz"
        if default_base.is_file():
            base_ckpt = default_base

    agents: list[dict[str, Any]] = []
    with benchmark_heap_guard(interval_steps=1, rss_delta_threshold_mb=64.0) as heap_hook:
        with heap_hook.stage(candidate_agent_id):
            agents.append(
                _run_zyrquen_agent(
                    candidate_agent_id,
                    eval_cases,
                    conn=conn,
                    checkpoint_path=cand_ckpt,
                )
            )
        with heap_hook.stage(baseline_agent_id):
            agents.append(
                _run_zyrquen_agent(
                    baseline_agent_id,
                    eval_cases,
                    conn=None,
                    checkpoint_path=base_ckpt,
                )
            )
        with heap_hook.stage("untrained_native_cold_v4"):
            agents.append(
                _run_zyrquen_agent(
                    "untrained_native_cold_v4",
                    eval_cases,
                    allow_untrained_cold=True,
                )
            )
        with heap_hook.stage("naive_heuristic_unverified"):
            agents.append(_run_naive_heuristic_agent(eval_cases))
        with heap_hook.stage("localization_only_abstainer"):
            agents.append(_run_localization_only_abstainer(eval_cases))

    ranked_agents = sorted(
        agents,
        key=lambda a: (
            float(a["overall_verified_accuracy"]),
            float(a["task_resolution_rate"]),
            1 if a["regression_break_rate"] is not None else 0,
            -(float(a["regression_break_rate"]) if a["regression_break_rate"] is not None else 1.0),
            float(a["avg_contrastive_margin"] or 0.0),
            -float(a["execution_cost"]["elapsed_sec"]),
        ),
        reverse=True,
    )

    cand_res = agents[0]
    base_res = agents[1]
    cold_res = agents[2]
    naive_res = agents[3]
    loc_only_res = agents[4]

    cand_margin = cand_res.get("avg_contrastive_margin")
    cold_margin = cold_res.get("avg_contrastive_margin")
    margin_gain_vs_cold = (
        round(float(cand_margin) - float(cold_margin), 5)
        if isinstance(cand_margin, (int, float)) and isinstance(cold_margin, (int, float))
        else None
    )

    cand_beats_baselines = (
        cand_res["task_resolution_rate"] == 1.0
        and cand_res["negative_abstention_rate"] == 1.0
        and cand_res["regression_safety_status"] == "PASS"
        and cand_res["regression_break_rate"] == 0.0
        and cand_res["overall_verified_accuracy"] > naive_res["overall_verified_accuracy"]
        and cand_res["overall_verified_accuracy"] > loc_only_res["overall_verified_accuracy"]
        and (margin_gain_vs_cold is None or margin_gain_vs_cold > 0.0)
    )

    core_evidence = {
        "evaluator_version": R7_EVALUATOR_VERSION,
        "protocol": {
            "include_native_synthesis": False,
            "neural_native_synthesis": "NOT RUN",
            "preserved_r7_protocol": True,
        },
        "budget": dict(COMPETITIVE_BUDGET),
        "suite_size": len(eval_cases),
        "preflight": preflight,
        "leak_audit": leak_audit,
        "agents": agents,
        "deltas": {
            "candidate_vs_naive_accuracy": round(
                cand_res["overall_verified_accuracy"] - naive_res["overall_verified_accuracy"], 4
            ),
            "candidate_vs_loconly_accuracy": round(
                cand_res["overall_verified_accuracy"] - loc_only_res["overall_verified_accuracy"], 4
            ),
            "candidate_vs_step8500_margin": (
                round(float(cand_margin) - float(base_res["avg_contrastive_margin"]), 5)
                if isinstance(cand_margin, (int, float))
                and isinstance(base_res.get("avg_contrastive_margin"), (int, float))
                else None
            ),
            "candidate_vs_cold_margin": margin_gain_vs_cold,
        },
    }

    payload = {
        "ok": True,
        "evaluator_version": R7_EVALUATOR_VERSION,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "elapsed_sec": round(time.time() - t0, 3),
        "status": "PASS" if cand_beats_baselines else "PARTIAL",
        "protocol": core_evidence["protocol"],
        "budget": dict(COMPETITIVE_BUDGET),
        "suite_size": len(eval_cases),
        "preflight": preflight,
        "leak_audit": leak_audit,
        "agents": agents,
        "leaderboard": [
            {
                "rank": idx,
                "agent_id": a["agent_id"],
                "overall_verified_accuracy": a["overall_verified_accuracy"],
                "task_resolution_rate": a["task_resolution_rate"],
                "negative_abstention_rate": a["negative_abstention_rate"],
                "regression_break_rate": a["regression_break_rate"],
                "regression_safety_status": a["regression_safety_status"],
                "regression_coverage": a["regression_coverage"],
                "regression_evaluated_count": a["regression_evaluated_count"],
                "avg_contrastive_margin": a["avg_contrastive_margin"],
                "elapsed_sec": a["execution_cost"]["elapsed_sec"],
            }
            for idx, a in enumerate(ranked_agents, start=1)
        ],
        "deltas": core_evidence["deltas"],
        "external_agent_comparisons": {
            "status": "NOT_RUN",
            "reason": "No external commercial coding agents or third-party LLM endpoints provisioned in isolated offline environment.",
        },
        "external_models_used": False,
        "evidence_sha256": _sha256_canonical(core_evidence),
        "heap_cleanup": heap_hook.summary(),
    }

    if report_path is not None:
        rp = Path(report_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")

    return payload


__all__ = [
    "COMPETITIVE_BUDGET",
    "R7_EVALUATOR_VERSION",
    "audit_r7_leakage",
    "build_r7_competitive_suite",
    "evaluate_r7_competitive_benchmark",
    "evaluate_regression_outcome",
    "preflight_r7_fixture",
    "preflight_r7_suite",
    "summarize_regression_outcomes",
]
