#!/usr/bin/env python3
"""
ZYRQUEN Ω∞ — R6 Unseen Repository Generalization & Regression Evaluation
-------------------------------------------------------------------------
Evaluates the complete R1 -> R5 repair pipeline on previously unseen, multi-file
Python repositories that are strictly excluded from training/validation data.

Measures:
  - Train/Eval leakage count (must be 0)
  - R1/R3 bug localization top-1 and top-3 accuracy
  - R4 minimal-patch validity and native contrastive margin
  - R5 isolated repair pass rate on repairable unseen repos
  - Honest negative-control abstention on unrepairable repos
  - Regression break rate on pre-existing passing test suites
"""

from __future__ import annotations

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

_PYTHON_CORE = Path(__file__).resolve().parent
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (str(_REPO_ROOT), str(_PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from bug_localization import build_repository_graph, localize_bug  # noqa: E402
import native_patch_generator as npg  # noqa: E402
import repo_repair  # noqa: E402
from tool_center.software_engineering import _collect_diagnosis_findings  # noqa: E402


def _normalize_code(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def build_unseen_repo_suite() -> list[dict[str, Any]]:
    """
    6 held-out multi-file Python repositories (4 repairable + 2 negative controls),
    each paired with both a failing defect test and a passing regression suite.
    """
    return [
        {
            "id": "r6_invoice_missing_import",
            "category": "missing_import",
            "expect_repairable": True,
            "expected_faulty_file": "billing/exporter.py",
            "query": "Repair NameError in billing/exporter.py render_invoice",
            "target_tests": ["billing/test_exporter.py"],
            "regression_tests": ["billing/test_tax_reg.py"],
            "files": {
                "billing/__init__.py": "",
                "billing/tax.py": "def calc_vat(subtotal: float) -> float:\n    return round(subtotal * 0.07, 2)\n",
                "billing/exporter.py": (
                    "from billing.tax import calc_vat\n\n"
                    "def render_invoice(invoice_id: str, subtotal: float) -> str:\n"
                    "    payload = {'id': invoice_id, 'vat': calc_vat(subtotal)}\n"
                    "    return json.dumps(payload, sort_keys=True)\n"
                ),
                "billing/test_exporter.py": (
                    "import unittest\nfrom billing.exporter import render_invoice\n\n"
                    "class ExporterTests(unittest.TestCase):\n"
                    "    def test_render_invoice(self):\n"
                    "        self.assertEqual(render_invoice('INV-9', 100.0), '{\"id\": \"INV-9\", \"vat\": 7.0}')\n"
                ),
                "billing/test_tax_reg.py": (
                    "import unittest\nfrom billing.tax import calc_vat\n\n"
                    "class TaxRegressionTests(unittest.TestCase):\n"
                    "    def test_vat_stays_exact(self):\n"
                    "        self.assertEqual(calc_vat(200.0), 14.0)\n"
                ),
            },
        },
        {
            "id": "r6_cache_kwarg_mismatch",
            "category": "kwarg_mismatch",
            "expect_repairable": True,
            "expected_faulty_file": "gateway/session.py",
            "query": "Fix TypeError unexpected keyword argument in gateway/session.py",
            "target_tests": ["gateway/test_session.py"],
            "regression_tests": ["gateway/test_store_reg.py"],
            "files": {
                "gateway/__init__.py": "",
                "gateway/store.py": (
                    "def open_cache(ttl_seconds: int = 30) -> dict:\n"
                    "    return {'ttl': ttl_seconds, 'active': True}\n"
                ),
                "gateway/session.py": (
                    "from gateway.store import open_cache\n\n"
                    "def bootstrap_session() -> dict:\n"
                    "    return open_cache(ttl_second=120)\n"
                ),
                "gateway/test_session.py": (
                    "import unittest\nfrom gateway.session import bootstrap_session\n\n"
                    "class SessionTests(unittest.TestCase):\n"
                    "    def test_bootstrap(self):\n"
                    "        self.assertEqual(bootstrap_session(), {'ttl': 120, 'active': True})\n"
                ),
                "gateway/test_store_reg.py": (
                    "import unittest\nfrom gateway.store import open_cache\n\n"
                    "class StoreRegTests(unittest.TestCase):\n"
                    "    def test_default_ttl(self):\n"
                    "        self.assertEqual(open_cache(), {'ttl': 30, 'active': True})\n"
                ),
            },
        },
        {
            "id": "r6_pipeline_attr_typo",
            "category": "attribute_typo",
            "expect_repairable": True,
            "expected_faulty_file": "pipeline/runner.py",
            "query": "Fix AttributeError in pipeline/runner.py dispatch",
            "target_tests": ["pipeline/test_runner.py"],
            "regression_tests": ["pipeline/test_registry_reg.py"],
            "files": {
                "pipeline/__init__.py": "",
                "pipeline/registry.py": (
                    "class Registry:\n"
                    "    def resolve_handler_name(self, route: str) -> str:\n"
                    "        return f'handler:{route}'\n"
                ),
                "pipeline/runner.py": (
                    "from pipeline.registry import Registry\n\n"
                    "def dispatch(route: str) -> str:\n"
                    "    return Registry().resolve_handler_nam(route)\n"
                ),
                "pipeline/test_runner.py": (
                    "import unittest\nfrom pipeline.runner import dispatch\n\n"
                    "class RunnerTests(unittest.TestCase):\n"
                    "    def test_dispatch(self):\n"
                    "        self.assertEqual(dispatch('sync'), 'handler:sync')\n"
                ),
                "pipeline/test_registry_reg.py": (
                    "import unittest\nfrom pipeline.registry import Registry\n\n"
                    "class RegistryRegTests(unittest.TestCase):\n"
                    "    def test_registry_direct(self):\n"
                    "        self.assertEqual(Registry().resolve_handler_name('ping'), 'handler:ping')\n"
                ),
            },
        },
        {
            "id": "r6_telemetry_zero_division",
            "category": "zero_division",
            "expect_repairable": True,
            "expected_faulty_file": "telemetry/aggregator.py",
            "query": "Fix ZeroDivisionError in telemetry/aggregator.py average_latency",
            "target_tests": ["telemetry/test_aggregator.py"],
            "regression_tests": ["telemetry/test_counters_reg.py"],
            "files": {
                "telemetry/__init__.py": "",
                "telemetry/counters.py": "def total_events(batches: list[int]) -> int:\n    return sum(batches)\n",
                "telemetry/aggregator.py": (
                    "def average_latency(total_ms: float, samples: int) -> float:\n"
                    "    return total_ms / samples\n"
                ),
                "telemetry/test_aggregator.py": (
                    "import unittest\nfrom telemetry.aggregator import average_latency\n\n"
                    "class AggregatorTests(unittest.TestCase):\n"
                    "    def test_empty_samples(self):\n"
                    "        self.assertEqual(average_latency(0.0, 0), 0.0)\n"
                    "    def test_normal_samples(self):\n"
                    "        self.assertEqual(average_latency(100.0, 4), 25.0)\n"
                ),
                "telemetry/test_counters_reg.py": (
                    "import unittest\nfrom telemetry.counters import total_events\n\n"
                    "class CounterRegTests(unittest.TestCase):\n"
                    "    def test_sum(self):\n"
                    "        self.assertEqual(total_events([2, 3, 5]), 10)\n"
                ),
            },
        },
        {
            "id": "r6_negative_scheduler_logic",
            "category": "negative_semantic_unrepairable",
            "expect_repairable": False,
            "expected_faulty_file": "planner/scheduler.py",
            "query": "Fix wrong ordering in planner/scheduler.py top_priority",
            "target_tests": ["planner/test_scheduler.py"],
            "regression_tests": ["planner/test_labels_reg.py"],
            "files": {
                "planner/__init__.py": "",
                "planner/labels.py": "def format_task(name: str) -> str:\n    return name.strip().upper()\n",
                "planner/scheduler.py": "def top_priority(weights: list[int]) -> int:\n    return weights[0]\n",
                "planner/test_scheduler.py": (
                    "import unittest\nfrom planner.scheduler import top_priority\n\n"
                    "class SchedulerTests(unittest.TestCase):\n"
                    "    def test_max_priority(self):\n"
                    "        self.assertEqual(top_priority([3, 9, 4]), 9)\n"
                ),
                "planner/test_labels_reg.py": (
                    "import unittest\nfrom planner.labels import format_task\n\n"
                    "class LabelRegTests(unittest.TestCase):\n"
                    "    def test_format(self):\n"
                    "        self.assertEqual(format_task(' job '), 'JOB')\n"
                ),
            },
        },
        {
            "id": "r6_negative_pricing_tier",
            "category": "negative_domain_unrepairable",
            "expect_repairable": False,
            "expected_faulty_file": "pricing/tier.py",
            "query": "Fix business discount tier calculation in pricing/tier.py",
            "target_tests": ["pricing/test_tier.py"],
            "regression_tests": ["pricing/test_currency_reg.py"],
            "files": {
                "pricing/__init__.py": "",
                "pricing/currency.py": "def cents_to_dollars(cents: int) -> float:\n    return cents / 100.0\n",
                "pricing/tier.py": "def discount_rate(points: int) -> float:\n    return 0.05\n",
                "pricing/test_tier.py": (
                    "import unittest\nfrom pricing.tier import discount_rate\n\n"
                    "class TierTests(unittest.TestCase):\n"
                    "    def test_gold_discount(self):\n"
                    "        self.assertEqual(discount_rate(1200), 0.20)\n"
                ),
                "pricing/test_currency_reg.py": (
                    "import unittest\nfrom pricing.currency import cents_to_dollars\n\n"
                    "class CurrencyRegTests(unittest.TestCase):\n"
                    "    def test_cents(self):\n"
                    "        self.assertEqual(cents_to_dollars(250), 2.5)\n"
                ),
            },
        },
    ]


def audit_r6_leakage(
    cases: Sequence[dict[str, Any]],
    training_texts: Sequence[str],
) -> dict[str, Any]:
    """Verify zero normalized source/function overlap between training data and R6 unseen repos."""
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
        "r6_cases_checked": len(cases),
        "leak_count": len(leaks),
        "leaks": leaks,
        "isolation_pass": len(leaks) == 0,
    }


def evaluate_r6_unseen_generalization(
    *,
    cases: Sequence[dict[str, Any]] | None = None,
    training_texts: Sequence[str] | None = None,
    conn: sqlite3.Connection | None = None,
    checkpoint_path: str | Path | None = None,
    include_native_synthesis: bool = True,
    report_path: str | Path | None = None,
) -> dict[str, Any]:
    """
    Execute R1 -> R5 on all R6 unseen multi-file repositories inside temporary workspaces.
    Checks leakage, localization, patch validity, contrastive margin, repair success,
    negative-control abstention, and zero regression breakage.
    """
    t0 = time.time()
    eval_cases = list(cases) if cases is not None else build_unseen_repo_suite()

    if training_texts is None:
        default_train = _REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "train_clean_coding_repair.jsonl"
        loaded_train: list[str] = []
        if default_train.is_file():
            for ln in default_train.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    loaded_train.append(str(json.loads(ln).get("text") or ""))
        training_texts = loaded_train

    leak_audit = audit_r6_leakage(eval_cases, training_texts)
    loaded = npg.load_active_native_model(conn, checkpoint_path=checkpoint_path)

    if not leak_audit["isolation_pass"]:
        return {
            "ok": False,
            "status": "BLOCKED_LEAKAGE_DETECTED",
            "leak_audit": leak_audit,
            "native_model_provenance": loaded.provenance,
            "external_models_used": False,
        }

    results: list[dict[str, Any]] = []
    loc_top1_hits = 0
    loc_top3_hits = 0
    repairable_total = 0
    repairable_passed = 0
    negative_total = 0
    negative_abstained = 0
    regression_broken_count = 0
    margins: list[float] = []
    synth_attempted_cnt = 0
    synth_ast_valid_cnt = 0
    synth_accepted_cnt = 0
    verified_synth_cnt = 0
    verified_struct_cnt = 0
    nonzero_margin_cnt = 0
    positive_margin_cnt = 0

    for case in eval_cases:
        cid = str(case["id"])
        expect_rep = bool(case["expect_repairable"])
        expected_file = str(case["expected_faulty_file"])
        target_tests = list(case["target_tests"])
        reg_tests = list(case["regression_tests"])
        all_tests = target_tests + reg_tests

        with tempfile.TemporaryDirectory(prefix=f"zyrquen_r6_{cid}_") as tmp:
            ws = Path(tmp)
            for rel, content in case["files"].items():
                fp = (ws / rel).resolve()
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(str(content), encoding="utf-8")

            pre_target = repo_repair.run_repo_tests(ws, target_tests)
            pre_reg = repo_repair.run_repo_tests(ws, reg_tests)
            stderr = str(pre_target.get("tail") or "")

            graph = build_repository_graph(ws)
            loc = localize_bug(ws, stderr=stderr, query=str(case["query"]), graph=graph, top_k=5)
            loc_files = [str(c.get("file")) for c in (loc.get("candidates") or [])]
            top1_hit = bool(loc_files and loc_files[0] == expected_file)
            top3_hit = expected_file in loc_files[:3]
            if top1_hit:
                loc_top1_hits += 1
            if top3_hit:
                loc_top3_hits += 1

            diag, diag_locs, _, extra_cands = _collect_diagnosis_findings(stderr, ws)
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

            iso = npg.verify_and_refine_in_isolated_workspace(ws, ranked, all_tests, max_candidates=3)
            verified_cand = iso.get("verified_candidate") if iso.get("ok") else None
            verified_origin = verified_cand.get("origin") if isinstance(verified_cand, dict) else None
            verified_mode = verified_cand.get("generation_mode") if isinstance(verified_cand, dict) else None

            post_reg_ok = bool(pre_reg.get("status") == "PASS")
            if ranked and not expect_rep and iso.get("ok"):
                # Should never pass negative control
                post_reg_ok = False
            if iso.get("ok"):
                # All tests (including regression_tests) passed in isolated workspace
                reg_broken = False
            else:
                # Re-verify regression tests still pass untouched when no repair applied
                post_reg = repo_repair.run_repo_tests(ws, reg_tests)
                reg_broken = post_reg.get("status") != "PASS" or not post_reg_ok

            if reg_broken:
                regression_broken_count += 1

            repaired = bool(pre_target.get("status") == "FAIL" and pre_reg.get("status") == "PASS" and iso.get("ok"))

            if expect_rep:
                repairable_total += 1
                if repaired:
                    repairable_passed += 1
                    if verified_origin == "native_model_synthesized":
                        verified_synth_cnt += 1
                    elif verified_origin is not None:
                        verified_struct_cnt += 1
            else:
                negative_total += 1
                if not repaired:
                    negative_abstained += 1

            nm_score = ranked[0].get("native_model_score") if ranked else {}
            margin = nm_score.get("contrastive_margin") if isinstance(nm_score, dict) else None
            if isinstance(margin, (int, float)):
                m_val = float(margin)
                margins.append(m_val)
                if m_val != 0.0:
                    nonzero_margin_cnt += 1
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
                "root_cause": diag.get("root_cause"),
                "generation_mode": manifest.get("generation_mode"),
                "selected_origin": manifest.get("selected_origin"),
                "verified_origin": verified_origin,
                "verified_generation_mode": verified_mode,
                "synthesis_attempt": synth_attempt,
                "native_model_score": dict(nm_score) if isinstance(nm_score, dict) else {},
                "candidates_valid": len(ranked),
                "selected_margin": margin,
                "isolated_status": iso.get("status"),
                "rounds_used": iso.get("rounds_used", 0),
                "repaired": repaired,
                "regression_broken": reg_broken,
            })

    total = len(eval_cases)
    rep_rate = round(repairable_passed / repairable_total, 4) if repairable_total else 0.0
    neg_rate = round(negative_abstained / negative_total, 4) if negative_total else 0.0
    reg_break_rate = round(regression_broken_count / total, 4) if total else 0.0
    loc1_rate = round(loc_top1_hits / total, 4) if total else 0.0
    loc3_rate = round(loc_top3_hits / total, 4) if total else 0.0
    avg_margin = round(sum(margins) / len(margins), 5) if margins else None

    overall_pass = (
        leak_audit["isolation_pass"]
        and rep_rate == 1.0
        and neg_rate == 1.0
        and reg_break_rate == 0.0
    )

    attribution_summary = {
        "token_unit": "byte_token" if loaded.model_kind == "native_v4" else "bpe_token",
        "max_seq_len": int(loaded.provenance.get("max_seq_len") or npg.MAX_SEQ_LEN),
        "generation_budget_cap": npg.MAX_NEW_SYNTHESIS_TOKENS if loaded.provenance.get("model_trained") else 16,
        "synthesis_attempted_count": synth_attempted_cnt,
        "synthesis_ast_valid_count": synth_ast_valid_cnt,
        "synthesis_ast_valid_rate": round(synth_ast_valid_cnt / synth_attempted_cnt, 4) if synth_attempted_cnt else 0.0,
        "synthesis_accepted_count": synth_accepted_cnt,
        "synthesis_accepted_rate": round(synth_accepted_cnt / synth_attempted_cnt, 4) if synth_attempted_cnt else 0.0,
        "verified_native_synthesized_count": verified_synth_cnt,
        "verified_structural_reranked_count": verified_struct_cnt,
        "reranking_nonzero_margin_count": nonzero_margin_cnt,
        "reranking_positive_margin_count": positive_margin_cnt,
    }

    payload = {
        "ok": True,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "elapsed_sec": round(time.time() - t0, 3),
        "status": "PASS" if overall_pass else "PARTIAL",
        "total_repos": total,
        "repairable_total": repairable_total,
        "repairable_passed": repairable_passed,
        "repairable_pass_rate": rep_rate,
        "negative_total": negative_total,
        "negative_abstained": negative_abstained,
        "negative_abstention_rate": neg_rate,
        "regression_broken_count": regression_broken_count,
        "regression_break_rate": reg_break_rate,
        "localization_top1_rate": loc1_rate,
        "localization_top3_rate": loc3_rate,
        "avg_contrastive_margin": avg_margin,
        "attribution_summary": attribution_summary,
        "leak_audit": leak_audit,
        "native_model_provenance": loaded.provenance,
        "external_models_used": False,
        "results": results,
    }

    if report_path is not None:
        rp = Path(report_path)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")

    return payload


__all__ = [
    "audit_r6_leakage",
    "build_unseen_repo_suite",
    "evaluate_r6_unseen_generalization",
]
