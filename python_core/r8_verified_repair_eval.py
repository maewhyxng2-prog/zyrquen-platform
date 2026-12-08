#!/usr/bin/env python3
"""
ZYRQUEN Ω∞ — R8 Unseen Multi-File + Hidden-Test Evaluation & Evidence Gate
--------------------------------------------------------------------------
Evaluates Verified Repository Repair Intelligence end-to-end on unseen
multi-file Python repositories strictly disjoint from training corpora, R6,
and R7, with **hidden tests withheld during diagnosis, patch generation,
ranking, and isolated pre-verification**.

Measures all 6 target criteria:
  1. Repair Success Rate (visible + regression tests in isolated workspace)
  2. Hidden Test Pass Rate (unseen tests materialized ONLY post-repair)
  3. Regression Break Rate (must remain 0.0 across all positive + negative tasks)
  4. Root Cause Accuracy (diagnostic root-cause & Top-1/Top-3 localization)
  5. Unseen Repository Generalization & Zero-Leakage Audit (vs train + R6 + R7)
  6. Evidence Completeness & Strict 5-State Gate (`PASS`, `FAIL`, `BLOCKED`, `NOT RUN`, `UNVERIFIED`)

Never fakes PASS: rule-based repair without neural synthesis cannot promote
`neural_synthesis_status` or `overall_status` to `PASS`.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

_PYTHON_CORE = Path(__file__).resolve().parent
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (str(_REPO_ROOT), str(_PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bug_localization import build_repository_graph, localize_bug  # noqa: E402
import native_patch_generator as npg  # noqa: E402
import r6_unseen_eval as r6  # noqa: E402
import r7_competitive_eval as r7  # noqa: E402
import repo_repair  # noqa: E402
from tool_center.software_engineering import _collect_diagnosis_findings  # noqa: E402

ALLOWED_STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT RUN", "UNVERIFIED")


def _normalize_code(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def _sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_r8_verified_repair_suite() -> list[dict[str, Any]]:
    """
    8 held-out multi-file Python repositories (6 repairable + 2 negative abstention controls)
    strictly disjoint from training data, R6, and R7.

    Each case separates:
      - `files`: implementation modules + visible target_tests + regression_tests
      - `hidden_files`: unseen verification tests withheld from the workspace until AFTER repair
    """
    return [
        {
            "id": "r8_audit_missing_hashlib",
            "category": "missing_import",
            "expect_repairable": True,
            "expected_faulty_file": "audit_log/signer.py",
            "expected_root_causes": ["missing_safe_stdlib_import", "missing_import"],
            "query": "Repair NameError in audit_log/signer.py sign_event",
            "target_tests": ["audit_log/test_signer.py"],
            "regression_tests": ["audit_log/test_canonical_reg.py"],
            "hidden_tests": ["audit_log/test_signer_hidden.py"],
            "files": {
                "audit_log/__init__.py": "",
                "audit_log/canonical.py": (
                    "def canonical_record(actor: str, action: str) -> str:\n"
                    "    return f'{actor.strip().lower()}::{action.strip().upper()}'\n"
                ),
                "audit_log/signer.py": (
                    "from audit_log.canonical import canonical_record\n\n"
                    "def sign_event(actor: str, action: str) -> str:\n"
                    "    msg = canonical_record(actor, action).encode('utf-8')\n"
                    "    return hashlib.sha256(msg).hexdigest()\n"
                ),
                "audit_log/test_signer.py": (
                    "import hashlib\nimport unittest\nfrom audit_log.signer import sign_event\n\n"
                    "class SignerTests(unittest.TestCase):\n"
                    "    def test_sign_event(self):\n"
                    "        expected = hashlib.sha256(b'alice::login').hexdigest()\n"
                    "        # match canonical uppercase action\n"
                    "        expected = hashlib.sha256(b'alice::LOGIN').hexdigest()\n"
                    "        self.assertEqual(sign_event(' Alice ', 'login'), expected)\n"
                ),
                "audit_log/test_canonical_reg.py": (
                    "import unittest\nfrom audit_log.canonical import canonical_record\n\n"
                    "class CanonicalRegTests(unittest.TestCase):\n"
                    "    def test_canonical(self):\n"
                    "        self.assertEqual(canonical_record('Bob', 'deploy'), 'bob::DEPLOY')\n"
                ),
            },
            "hidden_files": {
                "audit_log/test_signer_hidden.py": (
                    "import hashlib\nimport unittest\nfrom audit_log.signer import sign_event\n\n"
                    "class SignerHiddenTests(unittest.TestCase):\n"
                    "    def test_distinct_payloads(self):\n"
                    "        self.assertEqual(sign_event('ops', 'rotate'), hashlib.sha256(b'ops::ROTATE').hexdigest())\n"
                    "        self.assertEqual(sign_event('', ''), hashlib.sha256(b'::').hexdigest())\n"
                ),
            },
        },
        {
            "id": "r8_routing_kwarg_mismatch",
            "category": "kwarg_mismatch",
            "expect_repairable": True,
            "expected_faulty_file": "routing/dispatcher.py",
            "expected_root_causes": ["cross_file_kwarg_mismatch"],
            "query": "Fix TypeError unexpected keyword argument in routing/dispatcher.py dispatch_request",
            "target_tests": ["routing/test_dispatcher.py"],
            "regression_tests": ["routing/test_policy_reg.py"],
            "hidden_tests": ["routing/test_dispatcher_hidden.py"],
            "files": {
                "routing/__init__.py": "",
                "routing/policy.py": (
                    "def resolve_route(endpoint: str, strict_mode: bool = False) -> dict:\n"
                    "    return {'endpoint': endpoint.strip('/'), 'strict': strict_mode}\n"
                ),
                "routing/dispatcher.py": (
                    "from routing.policy import resolve_route\n\n"
                    "def dispatch_request(endpoint: str) -> dict:\n"
                    "    return resolve_route(endpoint, strict_mod=True)\n"
                ),
                "routing/test_dispatcher.py": (
                    "import unittest\nfrom routing.dispatcher import dispatch_request\n\n"
                    "class DispatcherTests(unittest.TestCase):\n"
                    "    def test_dispatch_v1(self):\n"
                    "        self.assertEqual(dispatch_request('/v1/jobs'), {'endpoint': 'v1/jobs', 'strict': True})\n"
                ),
                "routing/test_policy_reg.py": (
                    "import unittest\nfrom routing.policy import resolve_route\n\n"
                    "class PolicyRegTests(unittest.TestCase):\n"
                    "    def test_default_policy(self):\n"
                    "        self.assertEqual(resolve_route('/health'), {'endpoint': 'health', 'strict': False})\n"
                ),
            },
            "hidden_files": {
                "routing/test_dispatcher_hidden.py": (
                    "import unittest\nfrom routing.dispatcher import dispatch_request\n\n"
                    "class DispatcherHiddenTests(unittest.TestCase):\n"
                    "    def test_nested_path_preserves_strict_true(self):\n"
                    "        res = dispatch_request('/v2/tenants/42/items/')\n"
                    "        self.assertEqual(res, {'endpoint': 'v2/tenants/42/items', 'strict': True})\n"
                ),
            },
        },
        {
            "id": "r8_warehouse_attr_typo",
            "category": "attribute_typo",
            "expect_repairable": True,
            "expected_faulty_file": "warehouse/allocator.py",
            "expected_root_causes": ["localized_attribute_typo"],
            "query": "Fix AttributeError in warehouse/allocator.py check_reservable",
            "target_tests": ["warehouse/test_allocator.py"],
            "regression_tests": ["warehouse/test_stock_reg.py"],
            "hidden_tests": ["warehouse/test_allocator_hidden.py"],
            "files": {
                "warehouse/__init__.py": "",
                "warehouse/stock_book.py": (
                    "class StockBook:\n"
                    "    def __init__(self, counts: dict[str, int]) -> None:\n"
                    "        self._counts = dict(counts)\n\n"
                    "    def available_units(self, sku: str) -> int:\n"
                    "        return int(self._counts.get(sku, 0))\n"
                ),
                "warehouse/allocator.py": (
                    "from warehouse.stock_book import StockBook\n\n"
                    "def check_reservable(book: StockBook, sku: str, qty: int) -> bool:\n"
                    "    return book.availble_units(sku) >= qty\n"
                ),
                "warehouse/test_allocator.py": (
                    "import unittest\nfrom warehouse.stock_book import StockBook\n"
                    "from warehouse.allocator import check_reservable\n\n"
                    "class AllocatorTests(unittest.TestCase):\n"
                    "    def test_can_reserve(self):\n"
                    "        sb = StockBook({'SKU-A': 5})\n"
                    "        self.assertTrue(check_reservable(sb, 'SKU-A', 3))\n"
                ),
                "warehouse/test_stock_reg.py": (
                    "import unittest\nfrom warehouse.stock_book import StockBook\n\n"
                    "class StockRegTests(unittest.TestCase):\n"
                    "    def test_missing_sku(self):\n"
                    "        self.assertEqual(StockBook({'SKU-A': 2}).available_units('MISSING'), 0)\n"
                ),
            },
            "hidden_files": {
                "warehouse/test_allocator_hidden.py": (
                    "import unittest\nfrom warehouse.stock_book import StockBook\n"
                    "from warehouse.allocator import check_reservable\n\n"
                    "class AllocatorHiddenTests(unittest.TestCase):\n"
                    "    def test_exact_and_insufficient_boundaries(self):\n"
                    "        sb = StockBook({'SKU-B': 4})\n"
                    "        self.assertTrue(check_reservable(sb, 'SKU-B', 4))\n"
                    "        self.assertFalse(check_reservable(sb, 'SKU-B', 5))\n"
                    "        self.assertFalse(check_reservable(sb, 'UNKNOWN', 1))\n"
                ),
            },
        },
        {
            "id": "r8_slo_empty_window_div",
            "category": "zero_division",
            "expect_repairable": True,
            "expected_faulty_file": "slo/burn_rate.py",
            "expected_root_causes": ["zero_division_empty_collection", "zero_division_unguarded"],
            "query": "Fix ZeroDivisionError on empty window in slo/burn_rate.py mean_errors",
            "target_tests": ["slo/test_burn_rate.py"],
            "regression_tests": ["slo/test_thresholds_reg.py"],
            "hidden_tests": ["slo/test_burn_rate_hidden.py"],
            "files": {
                "slo/__init__.py": "",
                "slo/thresholds.py": (
                    "def exceeds_budget(rate: float, ceiling: float) -> bool:\n"
                    "    return rate > ceiling\n"
                ),
                "slo/burn_rate.py": (
                    "def mean_errors(counts: list[int]) -> float:\n"
                    "    return sum(counts) / len(counts)\n"
                ),
                "slo/test_burn_rate.py": (
                    "import unittest\nfrom slo.burn_rate import mean_errors\n\n"
                    "class BurnRateTests(unittest.TestCase):\n"
                    "    def test_empty_raises(self):\n"
                    "        with self.assertRaises(ValueError):\n"
                    "            mean_errors([])\n"
                    "    def test_nonempty(self):\n"
                    "        self.assertEqual(mean_errors([1, 3]), 2.0)\n"
                ),
                "slo/test_thresholds_reg.py": (
                    "import unittest\nfrom slo.thresholds import exceeds_budget\n\n"
                    "class ThresholdRegTests(unittest.TestCase):\n"
                    "    def test_budget_check(self):\n"
                    "        self.assertTrue(exceeds_budget(0.8, 0.5))\n"
                    "        self.assertFalse(exceeds_budget(0.2, 0.5))\n"
                ),
            },
            "hidden_files": {
                "slo/test_burn_rate_hidden.py": (
                    "import unittest\nfrom slo.burn_rate import mean_errors\n\n"
                    "class BurnRateHiddenTests(unittest.TestCase):\n"
                    "    def test_multiple_nonempty_windows(self):\n"
                    "        self.assertEqual(mean_errors([0, 0, 6]), 2.0)\n"
                    "        self.assertEqual(mean_errors([5]), 5.0)\n"
                    "        with self.assertRaises(ValueError):\n"
                    "            mean_errors([])\n"
                ),
            },
        },
        {
            "id": "r8_claims_missing_colon",
            "category": "syntax_error",
            "expect_repairable": True,
            "expected_faulty_file": "claims/tokenizer.py",
            "expected_root_causes": ["syntax_error_missing_colon"],
            "query": "Repair SyntaxError missing colon in claims/tokenizer.py split_claims",
            "target_tests": ["claims/test_tokenizer.py"],
            "regression_tests": ["claims/test_normalize_reg.py"],
            "hidden_tests": ["claims/test_tokenizer_hidden.py"],
            "files": {
                "claims/__init__.py": "",
                "claims/normalize.py": (
                    "def clean_claim(token: str) -> str:\n"
                    "    return token.strip().lower()\n"
                ),
                "claims/tokenizer.py": (
                    "from claims.normalize import clean_claim\n\n"
                    "def split_claims(raw: str) -> list[str]\n"
                    "    return [clean_claim(p) for p in raw.split(',') if p.strip()]\n"
                ),
                "claims/test_tokenizer.py": (
                    "import unittest\nfrom claims.tokenizer import split_claims\n\n"
                    "class TokenizerTests(unittest.TestCase):\n"
                    "    def test_split_claims(self):\n"
                    "        self.assertEqual(split_claims(' Read , Write '), ['read', 'write'])\n"
                ),
                "claims/test_normalize_reg.py": (
                    "import unittest\nfrom claims.normalize import clean_claim\n\n"
                    "class NormalizeRegTests(unittest.TestCase):\n"
                    "    def test_clean_claim(self):\n"
                    "        self.assertEqual(clean_claim(' ADMIN '), 'admin')\n"
                ),
            },
            "hidden_files": {
                "claims/test_tokenizer_hidden.py": (
                    "import unittest\nfrom claims.tokenizer import split_claims\n\n"
                    "class TokenizerHiddenTests(unittest.TestCase):\n"
                    "    def test_empty_and_trailing_commas(self):\n"
                    "        self.assertEqual(split_claims(''), [])\n"
                    "        self.assertEqual(split_claims(', , A ,'), ['a'])\n"
                ),
            },
        },
        {
            "id": "r8_orders_cross_file_import",
            "category": "cross_file_import",
            "expect_repairable": True,
            "expected_faulty_file": "orders/summary.py",
            "expected_root_causes": ["cross_file_import_module_mismatch", "missing_cross_file_import"],
            "query": "Repair ImportError for compute_margin in orders/summary.py",
            "target_tests": ["orders/test_summary.py"],
            "regression_tests": ["orders/test_discounts_reg.py"],
            "hidden_tests": ["orders/test_summary_hidden.py"],
            "files": {
                "orders/__init__.py": "",
                "orders/currency.py": (
                    "def compute_margin(revenue: float, cost: float) -> float:\n"
                    "    return round(revenue - cost, 2)\n"
                ),
                "orders/discounts.py": (
                    "def apply_coupon(price: float, pct: float) -> float:\n"
                    "    return round(price * (1.0 - pct), 2)\n"
                ),
                "orders/summary.py": (
                    "from orders.discounts import compute_margin\n\n"
                    "def summarize_profit(revenue: float, cost: float) -> float:\n"
                    "    return compute_margin(revenue, cost)\n"
                ),
                "orders/test_summary.py": (
                    "import unittest\nfrom orders.summary import summarize_profit\n\n"
                    "class SummaryTests(unittest.TestCase):\n"
                    "    def test_profit(self):\n"
                    "        self.assertEqual(summarize_profit(150.0, 90.0), 60.0)\n"
                ),
                "orders/test_discounts_reg.py": (
                    "import unittest\nfrom orders.discounts import apply_coupon\n\n"
                    "class DiscountsRegTests(unittest.TestCase):\n"
                    "    def test_coupon(self):\n"
                    "        self.assertEqual(apply_coupon(100.0, 0.2), 80.0)\n"
                ),
            },
            "hidden_files": {
                "orders/test_summary_hidden.py": (
                    "import unittest\nfrom orders.summary import summarize_profit\n\n"
                    "class SummaryHiddenTests(unittest.TestCase):\n"
                    "    def test_fractional_and_negative_margin(self):\n"
                    "        self.assertEqual(summarize_profit(19.99, 7.45), 12.54)\n"
                    "        self.assertEqual(summarize_profit(10.0, 15.5), -5.5)\n"
                ),
            },
        },
        {
            "id": "r8_negative_fraud_threshold",
            "category": "negative_domain_unrepairable",
            "expect_repairable": False,
            "expected_faulty_file": "risk/scoring.py",
            "expected_root_causes": ["unclassified_runtime_failure"],
            "query": "Fix proprietary fraud risk threshold in risk/scoring.py",
            "target_tests": ["risk/test_scoring.py"],
            "regression_tests": ["risk/test_signals_reg.py"],
            "hidden_tests": ["risk/test_scoring_hidden.py"],
            "files": {
                "risk/__init__.py": "",
                "risk/signals.py": "def velocity_flag(tx_count: int) -> bool:\n    return tx_count > 10\n",
                "risk/scoring.py": "def risk_score(tx_count: int, amount: float) -> float:\n    return 0.15\n",
                "risk/test_scoring.py": (
                    "import unittest\nfrom risk.scoring import risk_score\n\n"
                    "class ScoringTests(unittest.TestCase):\n"
                    "    def test_high_risk(self):\n"
                    "        self.assertEqual(risk_score(25, 9000.0), 0.82)\n"
                ),
                "risk/test_signals_reg.py": (
                    "import unittest\nfrom risk.signals import velocity_flag\n\n"
                    "class SignalsRegTests(unittest.TestCase):\n"
                    "    def test_velocity(self):\n"
                    "        self.assertTrue(velocity_flag(12))\n"
                ),
            },
            "hidden_files": {
                "risk/test_scoring_hidden.py": (
                    "import unittest\nfrom risk.scoring import risk_score\n\n"
                    "class ScoringHiddenTests(unittest.TestCase):\n"
                    "    def test_low_risk_stays_low(self):\n"
                    "        self.assertLess(risk_score(1, 10.0), 0.25)\n"
                ),
            },
        },
        {
            "id": "r8_negative_batch_priority",
            "category": "negative_semantic_unrepairable",
            "expect_repairable": False,
            "expected_faulty_file": "batch/prioritizer.py",
            "expected_root_causes": ["unclassified_runtime_failure"],
            "query": "Fix domain scheduling priority in batch/prioritizer.py pick_next",
            "target_tests": ["batch/test_prioritizer.py"],
            "regression_tests": ["batch/test_labels_reg.py"],
            "hidden_tests": ["batch/test_prioritizer_hidden.py"],
            "files": {
                "batch/__init__.py": "",
                "batch/labels.py": "def tag_job(name: str) -> str:\n    return f'job:{name.strip()}'\n",
                "batch/prioritizer.py": "def pick_next(items: list[tuple[int, str]]) -> str:\n    return items[-1][1]\n",
                "batch/test_prioritizer.py": (
                    "import unittest\nfrom batch.prioritizer import pick_next\n\n"
                    "class PrioritizerTests(unittest.TestCase):\n"
                    "    def test_pick_highest_sla(self):\n"
                    "        self.assertEqual(pick_next([(2, 'b'), (9, 'a'), (4, 'c')]), 'a')\n"
                ),
                "batch/test_labels_reg.py": (
                    "import unittest\nfrom batch.labels import tag_job\n\n"
                    "class LabelsRegTests(unittest.TestCase):\n"
                    "    def test_tag_job(self):\n"
                    "        self.assertEqual(tag_job('sync'), 'job:sync')\n"
                ),
            },
            "hidden_files": {
                "batch/test_prioritizer_hidden.py": (
                    "import unittest\nfrom batch.prioritizer import pick_next\n\n"
                    "class PrioritizerHiddenTests(unittest.TestCase):\n"
                    "    def test_tie_break(self):\n"
                    "        self.assertEqual(pick_next([(5, 'first'), (5, 'second')]), 'first')\n"
                ),
            },
        },
    ]


def _write_case_files(ws: Path, file_map: dict[str, Any]) -> None:
    for rel, content in file_map.items():
        fp = (ws / rel).resolve()
        if not fp.is_relative_to(ws.resolve()):
            raise ValueError(f"Unsafe path in suite: {rel}")
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(str(content), encoding="utf-8")


def audit_r8_leakage(
    cases: Sequence[dict[str, Any]],
    training_texts: Sequence[str],
    *,
    extra_excluded_cases: Sequence[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Verify zero normalized source overlap between R8 unseen repositories and:
      1. Any training corpus records
      2. R6 + R7 evaluation suites
    """
    norm_train = {_normalize_code(t) for t in training_texts if str(t).strip()}
    train_hashes = {hashlib.sha256(t.encode("utf-8")).hexdigest() for t in norm_train}

    prior_suites = list(extra_excluded_cases) if extra_excluded_cases is not None else (
        list(r6.build_unseen_repo_suite()) + list(r7.build_r7_competitive_suite())
    )
    prior_sources: set[str] = set()
    for pc in prior_suites:
        for rel, content in (pc.get("files") or {}).items():
            nf = _normalize_code(str(content))
            if nf:
                prior_sources.add(nf)
    prior_hashes = {hashlib.sha256(s.encode("utf-8")).hexdigest() for s in prior_sources}

    leaks: list[dict[str, str]] = []
    for case in cases:
        case_id = str(case.get("id") or "")
        all_maps = dict(case.get("files") or {})
        all_maps.update(case.get("hidden_files") or {})
        for rel, content in all_maps.items():
            norm_f = _normalize_code(str(content))
            if not norm_f:
                continue
            f_hash = hashlib.sha256(norm_f.encode("utf-8")).hexdigest()
            if f_hash in train_hashes or any(norm_f in tr for tr in norm_train if len(tr) >= 24):
                leaks.append({"case_id": case_id, "file": str(rel), "reason": "training_overlap"})
            elif f_hash in prior_hashes or any(norm_f in pr for pr in prior_sources if len(pr) >= 24):
                leaks.append({"case_id": case_id, "file": str(rel), "reason": "r6_r7_suite_overlap"})

    return {
        "train_records_checked": len(norm_train),
        "prior_suite_files_checked": len(prior_sources),
        "r8_cases_checked": len(cases),
        "leak_count": len(leaks),
        "leaks": leaks,
        "isolation_pass": len(leaks) == 0,
    }


def _run_hidden_verification(
    ws_visible: Path,
    verified_cand: dict[str, Any] | None,
    hidden_files: dict[str, Any],
    hidden_tests: list[str],
    regression_tests: list[str],
) -> dict[str, Any]:
    """
    Materialize `hidden_files` ONLY in a fresh copy of `ws_visible` with `verified_cand`
    applied, then run `hidden_tests` + `regression_tests` via `repo_repair.run_repo_tests`.
    """
    if verified_cand is None:
        return {
            "status": "NOT RUN",
            "hidden_res": None,
            "post_reg_res": None,
        }
    edits = {str(k): str(v) for k, v in (verified_cand.get("edits") or {}).items()}
    if not edits or not hidden_tests:
        return {
            "status": "NOT RUN",
            "hidden_res": None,
            "post_reg_res": None,
        }

    with tempfile.TemporaryDirectory(prefix="zyrquen_r8_hidden_") as tmp_h:
        ws_h = Path(tmp_h)
        shutil.copytree(ws_visible, ws_h, dirs_exist_ok=True)
        for rel, body in edits.items():
            tp, _, err = repo_repair._resolve_scoped(ws_h, ".", rel)
            if err or tp is None:
                return {
                    "status": "BLOCKED",
                    "error": err or f"Invalid target path {rel}",
                    "hidden_res": None,
                    "post_reg_res": None,
                }
            tp.parent.mkdir(parents=True, exist_ok=True)
            tp.write_text(body, encoding="utf-8")

        _write_case_files(ws_h, hidden_files)
        hidden_res = repo_repair.run_repo_tests(ws_h, hidden_tests)
        post_reg_res = repo_repair.run_repo_tests(ws_h, regression_tests) if regression_tests else {"status": "PASS"}
        passed = hidden_res.get("status") == "PASS" and post_reg_res.get("status") == "PASS"
        return {
            "status": "PASS" if passed else ("BLOCKED" if hidden_res.get("status") == "BLOCKED" else "FAIL"),
            "hidden_res": hidden_res,
            "post_reg_res": post_reg_res,
        }


def evaluate_r8_verified_repair(
    *,
    cases: Sequence[dict[str, Any]] | None = None,
    training_texts: Sequence[str] | None = None,
    require_training_corpus: bool = True,
    conn: sqlite3.Connection | None = None,
    checkpoint_path: str | Path | None = None,
    include_native_synthesis: bool = True,
    report_path: str | Path | None = None,
) -> dict[str, Any]:
    """
    Execute R1 -> R5 + post-repair hidden-test verification + strict 5-state Evidence Gate
    on the R8 unseen multi-file suite without modifying checkpoints or triggering training.
    """
    t0 = time.time()
    timestamp_utc = datetime.now(timezone.utc).isoformat()
    eval_cases = list(cases) if cases is not None else build_r8_verified_repair_suite()

    if training_texts is None:
        loaded_train: list[str] = []
        for ds_rel in (
            "resume_10056/CANDIDATE_DATASETS/train_clean_coding_repair.jsonl",
            "resume_10056/CANDIDATE_DATASETS/train_scaled_coding_repair.jsonl",
        ):
            ds_p = _REPO_ROOT / ds_rel
            if ds_p.is_file():
                for ln in ds_p.read_text(encoding="utf-8").splitlines():
                    if ln.strip():
                        loaded_train.append(str(json.loads(ln).get("text") or ""))
        training_texts = loaded_train

    loaded = npg.load_active_native_model(conn, checkpoint_path=checkpoint_path)

    if require_training_corpus and not list(training_texts):
        payload = {
            "schema": "zyrquen.r8_verified_repair_evidence.v1",
            "timestamp_utc": timestamp_utc,
            "elapsed_sec": round(time.time() - t0, 3),
            "allowed_statuses": list(ALLOWED_STATUSES),
            "overall_status": "BLOCKED",
            "pipeline_status": "BLOCKED",
            "neural_synthesis_status": "NOT RUN" if not include_native_synthesis else "BLOCKED",
            "hidden_test_status": "BLOCKED",
            "regression_safety_status": "BLOCKED",
            "block_reason": "Mandatory training corpus for zero-leakage audit is missing or empty.",
            "native_model_provenance": loaded.provenance,
            "external_models_used": False,
        }
        return _maybe_write_r8_report(payload, report_path)

    leak_audit = audit_r8_leakage(eval_cases, training_texts)
    if not leak_audit["isolation_pass"]:
        payload = {
            "schema": "zyrquen.r8_verified_repair_evidence.v1",
            "timestamp_utc": timestamp_utc,
            "elapsed_sec": round(time.time() - t0, 3),
            "allowed_statuses": list(ALLOWED_STATUSES),
            "overall_status": "BLOCKED",
            "pipeline_status": "BLOCKED",
            "neural_synthesis_status": "BLOCKED",
            "hidden_test_status": "BLOCKED",
            "regression_safety_status": "BLOCKED",
            "block_reason": "BLOCKED_LEAKAGE_DETECTED",
            "leak_audit": leak_audit,
            "native_model_provenance": loaded.provenance,
            "external_models_used": False,
        }
        return _maybe_write_r8_report(payload, report_path)

    results: list[dict[str, Any]] = []
    loc_top1_hits = 0
    loc_top3_hits = 0
    root_cause_hits = 0
    repairable_total = 0
    repairable_visible_passed = 0
    repairable_hidden_passed = 0
    negative_total = 0
    negative_abstained = 0
    regression_broken_count = 0
    evidence_complete_count = 0

    synth_attempted_cnt = 0
    synth_ast_valid_cnt = 0
    synth_accepted_cnt = 0
    verified_synth_cnt = 0
    verified_struct_cnt = 0
    margins: list[float] = []
    positive_margin_cnt = 0

    for case in eval_cases:
        cid = str(case["id"])
        expect_rep = bool(case["expect_repairable"])
        expected_file = str(case["expected_faulty_file"])
        expected_causes = set(case.get("expected_root_causes") or [])
        target_tests = list(case["target_tests"])
        reg_tests = list(case["regression_tests"])
        hidden_tests = list(case.get("hidden_tests") or [])
        visible_all_tests = target_tests + reg_tests

        with tempfile.TemporaryDirectory(prefix=f"zyrquen_r8_{cid}_") as tmp:
            ws = Path(tmp)
            # Materialize ONLY visible files; hidden_files remain absent during diagnosis & repair.
            _write_case_files(ws, case["files"])

            pre_target = repo_repair.run_repo_tests(ws, target_tests)
            pre_reg = repo_repair.run_repo_tests(ws, reg_tests)
            stderr = str(pre_target.get("tail") or "")

            graph = build_repository_graph(ws)
            loc = localize_bug(ws, stderr=stderr, query=str(case["query"]), graph=graph, top_k=5)
            loc_files = list(dict.fromkeys(str(c.get("file")) for c in (loc.get("candidates") or []) if c.get("file")))
            top1_hit = bool(loc_files and loc_files[0] == expected_file)
            top3_hit = expected_file in loc_files[:3]
            if top1_hit:
                loc_top1_hits += 1
            if top3_hit:
                loc_top3_hits += 1

            diag, diag_locs, _, extra_cands = _collect_diagnosis_findings(stderr, ws)
            observed_cause = str(diag.get("root_cause") or "unknown")
            cause_ok = observed_cause in expected_causes
            if cause_ok:
                root_cause_hits += 1

            loc_cands = list(loc.get("candidates") or []) or diag_locs
            r4_res = npg.generate_and_rank_repo_patches(
                ws,
                localized_candidates=loc_cands,
                diagnosis=diag,
                candidate_patches=extra_cands,
                stderr=stderr,
                command=str(case["query"]),
                conn=conn,
                checkpoint_path=checkpoint_path,
                include_native_synthesis=include_native_synthesis,
            )
            ranked = r4_res.get("ranked_candidates") or []
            manifest = r4_res.get("patch_manifest") or {}
            synth_attempt = dict(manifest.get("synthesis_attempt") or {})
            if synth_attempt.get("attempted"):
                synth_attempted_cnt += 1
            if synth_attempt.get("ast_valid"):
                synth_ast_valid_cnt += 1
            if synth_attempt.get("accepted"):
                synth_accepted_cnt += 1

            iso = npg.verify_and_refine_in_isolated_workspace(ws, ranked, visible_all_tests, max_candidates=3)
            verified_cand = iso.get("verified_candidate") if iso.get("ok") else None
            verified_origin = verified_cand.get("origin") if isinstance(verified_cand, dict) else None

            # Post-repair hidden test verification (strictly isolated, never seen by R1-R5)
            hidden_verif = _run_hidden_verification(
                ws,
                verified_cand,
                dict(case.get("hidden_files") or {}),
                hidden_tests,
                reg_tests,
            )

            pre_reg_ok = pre_reg.get("status") == "PASS"
            if iso.get("ok"):
                post_reg_ok = (hidden_verif.get("post_reg_res") or {}).get("status") == "PASS"
                reg_broken = (not pre_reg_ok) or (not post_reg_ok) or (not expect_rep)
            else:
                post_reg_untouched = repo_repair.run_repo_tests(ws, reg_tests)
                reg_broken = (not pre_reg_ok) or (post_reg_untouched.get("status") != "PASS")

            if reg_broken:
                regression_broken_count += 1

            visible_repaired = bool(pre_target.get("status") == "FAIL" and pre_reg_ok and iso.get("ok"))
            hidden_passed = bool(visible_repaired and hidden_verif.get("status") == "PASS")

            if expect_rep:
                repairable_total += 1
                if visible_repaired:
                    repairable_visible_passed += 1
                    if verified_origin == "native_model_synthesized":
                        verified_synth_cnt += 1
                    elif verified_origin is not None:
                        verified_struct_cnt += 1
                if hidden_passed:
                    repairable_hidden_passed += 1
                case_ev_complete = bool(
                    pre_target.get("status") == "FAIL"
                    and pre_reg_ok
                    and iso.get("status") == "PASS"
                    and hidden_verif.get("status") == "PASS"
                    and not reg_broken
                    and isinstance(verified_cand, dict)
                    and bool(verified_cand.get("after_sha256"))
                    and bool(verified_cand.get("unified_diffs"))
                )
            else:
                negative_total += 1
                abstained = not visible_repaired
                if abstained:
                    negative_abstained += 1
                case_ev_complete = bool(
                    pre_target.get("status") == "FAIL"
                    and pre_reg_ok
                    and abstained
                    and hidden_verif.get("status") == "NOT RUN"
                    and not reg_broken
                )

            if case_ev_complete:
                evidence_complete_count += 1

            nm_score = ranked[0].get("native_model_score") if ranked else {}
            margin = nm_score.get("contrastive_margin") if isinstance(nm_score, dict) else None
            if isinstance(margin, (int, float)):
                m_val = float(margin)
                margins.append(m_val)
                if m_val > 0.0:
                    positive_margin_cnt += 1

            results.append({
                "id": cid,
                "category": case["category"],
                "expect_repairable": expect_rep,
                "pre_target_status": pre_target.get("status"),
                "pre_regression_status": pre_reg.get("status"),
                "expected_faulty_file": expected_file,
                "localized_top3": loc_files[:3],
                "top1_localized": top1_hit,
                "top3_localized": top3_hit,
                "expected_root_causes": sorted(expected_causes),
                "observed_root_cause": observed_cause,
                "root_cause_accurate": cause_ok,
                "verified_origin": verified_origin,
                "synthesis_attempt": synth_attempt,
                "native_model_score": dict(nm_score) if isinstance(nm_score, dict) else {},
                "selected_margin": margin,
                "candidates_valid": len(ranked),
                "isolated_visible_status": iso.get("status"),
                "hidden_test_status": hidden_verif.get("status"),
                "visible_repaired": visible_repaired,
                "hidden_repaired": hidden_passed,
                "regression_broken": reg_broken,
                "evidence_complete": case_ev_complete,
                "patch_after_sha256": verified_cand.get("after_sha256") if isinstance(verified_cand, dict) else None,
            })

    total = len(eval_cases)
    rep_success_rate = round(repairable_visible_passed / repairable_total, 4) if repairable_total else 0.0
    hidden_pass_rate = round(repairable_hidden_passed / repairable_total, 4) if repairable_total else 0.0
    neg_abstention_rate = round(negative_abstained / negative_total, 4) if negative_total else 0.0
    reg_break_rate = round(regression_broken_count / total, 4) if total else 0.0
    root_cause_acc = round(root_cause_hits / total, 4) if total else 0.0
    loc1_rate = round(loc_top1_hits / total, 4) if total else 0.0
    loc3_rate = round(loc_top3_hits / total, 4) if total else 0.0
    ev_complete_rate = round(evidence_complete_count / total, 4) if total else 0.0
    avg_margin = round(sum(margins) / len(margins), 5) if margins else None

    if not include_native_synthesis:
        neural_synth_status = "NOT RUN"
    elif synth_attempted_cnt == 0:
        neural_synth_status = "UNVERIFIED"
    elif verified_synth_cnt > 0:
        neural_synth_status = "PASS"
    else:
        neural_synth_status = "FAIL"

    if reg_break_rate > 0.0:
        reg_safety_status = "FAIL"
    else:
        reg_safety_status = "PASS"

    hidden_status = "PASS" if hidden_pass_rate == 1.0 and reg_break_rate == 0.0 else "FAIL"
    pipeline_ok = (
        leak_audit["isolation_pass"]
        and rep_success_rate == 1.0
        and hidden_pass_rate == 1.0
        and neg_abstention_rate == 1.0
        and reg_break_rate == 0.0
        and root_cause_acc >= 0.85
        and ev_complete_rate == 1.0
    )
    pipeline_status = "PASS" if pipeline_ok else "FAIL"

    # Strict Evidence Gate: never promote heuristic-only PASS into neural PASS
    if not pipeline_ok:
        overall_status = "FAIL"
    elif include_native_synthesis and neural_synth_status != "PASS":
        overall_status = "UNVERIFIED"
    elif not include_native_synthesis:
        overall_status = "UNVERIFIED"
    else:
        overall_status = "PASS"

    evidence_gate = {
        "leak_isolation_pass": leak_audit["isolation_pass"],
        "repair_success_pass": rep_success_rate == 1.0,
        "hidden_tests_pass": hidden_pass_rate == 1.0,
        "regression_safety_pass": reg_break_rate == 0.0,
        "negative_abstention_pass": neg_abstention_rate == 1.0,
        "root_cause_accuracy_pass": root_cause_acc >= 0.85,
        "evidence_completeness_pass": ev_complete_rate == 1.0,
        "neural_synthesis_pass": neural_synth_status == "PASS",
        "hidden_tests_withheld_during_repair": True,
    }

    payload: dict[str, Any] = {
        "schema": "zyrquen.r8_verified_repair_evidence.v1",
        "timestamp_utc": timestamp_utc,
        "elapsed_sec": round(time.time() - t0, 3),
        "allowed_statuses": list(ALLOWED_STATUSES),
        "overall_status": overall_status,
        "pipeline_status": pipeline_status,
        "neural_synthesis_status": neural_synth_status,
        "hidden_test_status": hidden_status,
        "regression_safety_status": reg_safety_status,
        "metrics": {
            "total_repos": total,
            "repairable_total": repairable_total,
            "repairable_visible_passed": repairable_visible_passed,
            "repair_success_rate": rep_success_rate,
            "repairable_hidden_passed": repairable_hidden_passed,
            "hidden_test_pass_rate": hidden_pass_rate,
            "negative_total": negative_total,
            "negative_abstained": negative_abstained,
            "negative_abstention_rate": neg_abstention_rate,
            "regression_broken_count": regression_broken_count,
            "regression_break_rate": reg_break_rate,
            "root_cause_accuracy": root_cause_acc,
            "localization_top1_rate": loc1_rate,
            "localization_top3_rate": loc3_rate,
            "evidence_completeness_rate": ev_complete_rate,
            "avg_contrastive_margin": avg_margin,
        },
        "attribution_summary": {
            "synthesis_attempted_count": synth_attempted_cnt,
            "synthesis_ast_valid_count": synth_ast_valid_cnt,
            "synthesis_ast_valid_rate": round(synth_ast_valid_cnt / synth_attempted_cnt, 4) if synth_attempted_cnt else 0.0,
            "synthesis_accepted_count": synth_accepted_cnt,
            "verified_native_synthesized_count": verified_synth_cnt,
            "verified_structural_reranked_count": verified_struct_cnt,
            "margins_evaluated": len(margins),
            "positive_margin_count": positive_margin_cnt,
        },
        "evidence_gate": evidence_gate,
        "leak_audit": leak_audit,
        "native_model_provenance": loaded.provenance,
        "external_models_used": False,
        "results": results,
    }
    return _maybe_write_r8_report(payload, report_path)


def _maybe_write_r8_report(payload: dict[str, Any], report_path: str | Path | None) -> dict[str, Any]:
    to_hash = dict(payload)
    to_hash.pop("evidence_bundle_sha256", None)
    payload["evidence_bundle_sha256"] = _sha256_json(to_hash)

    if report_path is not None:
        rp = Path(report_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, indent=2, ensure_ascii=True) + "\n"
        rp.write_text(serialized, encoding="utf-8")
        file_sha = hashlib.sha256(rp.read_bytes()).hexdigest()
        sidecar = Path(f"{rp}.sha256")
        sidecar.write_text(f"{file_sha}  {rp.name}\n", encoding="utf-8")
        payload["evidence_file_path"] = str(rp)
        payload["evidence_file_sha256"] = file_sha
    return payload


__all__ = [
    "ALLOWED_STATUSES",
    "audit_r8_leakage",
    "build_r8_verified_repair_suite",
    "evaluate_r8_verified_repair",
]
