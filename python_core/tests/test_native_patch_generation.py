"""Focused verification tests for R4 Native Patch Generation, Ranking, Guards, and R5 Isolation."""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
PYTHON_CORE_DIR = TESTS_DIR.parent
REPO_ROOT = PYTHON_CORE_DIR.parent
for _p in (str(REPO_ROOT), str(PYTHON_CORE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import intelligence_workflow as iw  # noqa: E402
from native_neural import train_neural_model  # noqa: E402
import native_patch_generator as npg  # noqa: E402
import repo_repair  # noqa: E402
import zyrquen_core as zc  # noqa: E402


class NativePatchGenerationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="zyrquen_r4_test_")
        base = Path(self._tmp.name)
        self.data_dir = base / "data_dir"
        (self.data_dir / "checkpoints").mkdir(parents=True)
        self.repo = base / "repo"
        (self.repo / "svc").mkdir(parents=True)
        (self.repo / "svc" / "__init__.py").write_text("", encoding="utf-8")
        self._prev_data_dir = os.environ.get("ZYRQUEN_DATA_DIR")
        os.environ["ZYRQUEN_DATA_DIR"] = str(self.data_dir)
        zc.DATA_DIR = self.data_dir
        zc.CHECKPOINT_DIR = self.data_dir / "checkpoints"
        zc.DB_PATH = self.data_dir / "r4_test.db"
        zc.init_db()
        self.conn = sqlite3.connect(str(zc.DB_PATH), timeout=15.0)
        self.conn.row_factory = sqlite3.Row
        iw.init_workflow_intelligence_schema(self.conn)

    def tearDown(self) -> None:
        self.conn.close()
        if self._prev_data_dir is None:
            os.environ.pop("ZYRQUEN_DATA_DIR", None)
        else:
            os.environ["ZYRQUEN_DATA_DIR"] = self._prev_data_dir
        self._tmp.cleanup()

    def test_untrained_model_honesty_and_governance_limits(self) -> None:
        loaded = npg.load_active_native_model(self.conn)
        prov = loaded.provenance
        self.assertFalse(prov["model_trained"])
        self.assertFalse(prov["checkpoint_loaded"])
        self.assertEqual(prov["checkpoint_status"], "UNVERIFIED_UNTRAINED_MODEL")
        self.assertFalse(prov["external_models_used"])
        self.assertTrue(prov["within_limits"])
        self.assertLessEqual(prov["parameter_count"], npg.MAX_MODEL_PARAMS)
        self.assertLessEqual(prov["max_seq_len"], npg.MAX_SEQ_LEN)

    def test_active_checkpoint_loading_and_sha256_tamper_rejection(self) -> None:
        train_lines = [
            "FIX: svc/calc.py::ratio | CAUSE: zero_division\nif b == 0: raise ValueError('zero')",
            "FIX: svc/api.py::call | CAUSE: typo\nreturn apply_discount(amount, pct)",
            "FIX: svc/loader.py::load | CAUSE: missing_import\nimport json\nreturn json.loads(raw)",
            "FIX: svc/cfg.py::read | CAUSE: kwarg_mismatch\nreturn build_cfg(timeout=5)",
        ]
        tr = train_neural_model(
            train_lines,
            train_lines[:2],
            train_lines[2:],
            d_model=16,
            n_heads=2,
            n_layers=1,
            d_ff=32,
            max_seq_len=32,
            epochs=3,
            target_vocab_size=290,
            seed=7,
        )
        self.assertTrue(tr["ok"])
        ckpt_path = self.data_dir / "checkpoints" / "active_r4_v1.json.gz"
        _, expected_sha = tr["model"].save_checkpoint(ckpt_path, tr["tokenizer"], metrics={"role": "active"})

        with self.conn:
            self.conn.execute(
                """
                INSERT INTO checkpoints (
                    id, version, dataset_id, vocab_size, ngram_order,
                    train_loss, val_loss, perplexity, eval_accuracy,
                    eval_status, weights_path, created_by, created_at
                )
                VALUES ('ckpt-r4-1', 1, 'ds-r4-test', ?, 0, ?, ?, ?, ?, 'NEURAL_VERIFIED', ?, 'admin', '2026-12-05T00:00:00Z')
                """,
                (
                    tr["tokenizer"].vocab_size,
                    tr["final_train_loss"],
                    tr["final_val_loss"],
                    tr["val_perplexity"],
                    tr["test_accuracy"],
                    str(ckpt_path),
                ),
            )
            self.conn.execute(
                """
                INSERT INTO native_model_state (id, active_checkpoint_id, candidate_checkpoint_id, updated_by, updated_at)
                VALUES ('primary', 'ckpt-r4-1', NULL, 'admin', '2026-12-05T00:00:00Z')
                """
            )

        loaded = npg.load_active_native_model(self.conn)
        self.assertTrue(loaded.provenance["model_trained"])
        self.assertTrue(loaded.provenance["checkpoint_loaded"])
        self.assertEqual(loaded.provenance["checkpoint_id"], "ckpt-r4-1")
        self.assertEqual(loaded.provenance["checkpoint_sha256"], expected_sha)
        self.assertEqual(loaded.provenance["checkpoint_status"], "VERIFIED_ACTIVE_CHECKPOINT")
        self.assertLessEqual(loaded.provenance["parameter_count"], npg.MAX_MODEL_PARAMS)
        self.assertLessEqual(loaded.provenance["max_seq_len"], npg.MAX_SEQ_LEN)

        # Corrupt the checkpoint bytes on disk -> must fail SHA-256 verification cleanly
        ckpt_path.write_bytes(b"corrupted-gzip-bytes")
        tampered = npg.load_active_native_model(self.conn)
        self.assertFalse(tampered.provenance["model_trained"])
        self.assertEqual(tampered.provenance["checkpoint_status"], "CHECKPOINT_SHA256_MISMATCH")

    def test_minimal_patch_guard_rejects_bloated_symbol_deleting_and_out_of_scope_edits(self) -> None:
        long_file = (
            "def helper_one(x: int) -> int:\n    return x + 1\n\n"
            "def helper_two(x: int) -> int:\n    return x + 2\n\n"
            "def helper_three(x: int) -> int:\n    return x + 3\n\n"
            "def helper_four(x: int) -> int:\n    return x + 4\n\n"
            "def target_fn(a: int, b: int) -> float:\n    return a / b\n"
        )
        mod_path = self.repo / "svc" / "math_ops.py"
        mod_path.write_text(long_file, encoding="utf-8")

        minimal_fixed = long_file.replace(
            "def target_fn(a: int, b: int) -> float:\n    return a / b",
            "def target_fn(a: int, b: int) -> float:\n    if b == 0:\n        raise ValueError('zero')\n    return a / b",
        )
        bloated_rewrite = "\n".join([f"x_{i} = {i}" for i in range(16)]) + "\ndef target_fn(a, b):\n    return 0\n"
        symbol_delete = "def target_fn(a: int, b: int) -> float:\n    if b == 0:\n        return 0.0\n    return a / b\n"

        res = npg.generate_and_rank_repo_patches(
            self.repo,
            localized_candidates=[{"file": "svc/math_ops.py", "score": 0.9, "symbols": ["target_fn"], "line": 14}],
            diagnosis={"root_cause": "zero_division_unguarded", "target_file": "svc/math_ops.py", "repairable": False},
            candidate_patches=[
                {"origin": "bad_scope", "patch": {"../escape.py": "x = 1\n"}},
                {"origin": "bad_syntax", "patch": {"svc/math_ops.py": "def broken(:\n    pass\n"}},
                {"origin": "bad_delete", "patch": {"svc/math_ops.py": symbol_delete}},
                {"origin": "bad_bloat", "patch": {"svc/math_ops.py": bloated_rewrite}},
                {"origin": "valid_minimal", "patch": {"svc/math_ops.py": minimal_fixed}},
            ],
            stderr="ZeroDivisionError: division by zero",
            scope_rel="svc",
            conn=self.conn,
            include_native_synthesis=False,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["ranked_candidates"]), 1)
        self.assertEqual(res["selected_candidate"]["origin"], "valid_minimal")
        self.assertEqual(res["patch_manifest"]["generation_mode"], "UNVERIFIED_UNTRAINED_MODEL")
        self.assertGreaterEqual(len(res["rejected_candidates"]), 4)
        reasons = " | ".join(r["reason"] for r in res["rejected_candidates"])
        self.assertIn("SCOPE_OR_POLICY_VIOLATION", reasons)
        self.assertIn("INVALID_PYTHON_AST", reasons)
        self.assertIn("SYMBOL_DELETION_BLOCKED", reasons)

    def test_isolated_refinement_and_workflow_approval_gate_on_root_scope(self) -> None:
        (self.repo / "svc" / "ledger.py").write_text(
            "def unit_rate(total: float, count: int) -> float:\n"
            "    return total / count\n",
            encoding="utf-8",
        )
        (self.repo / "svc" / "test_ledger.py").write_text(
            "import unittest\n"
            "from svc.ledger import unit_rate\n\n"
            "class LedgerTests(unittest.TestCase):\n"
            "    def test_zero_count_returns_zero(self):\n"
            "        self.assertEqual(unit_rate(10.0, 0), 0.0)\n"
            "    def test_normal(self):\n"
            "        self.assertEqual(unit_rate(10.0, 2), 5.0)\n",
            encoding="utf-8",
        )

        with mock.patch.object(iw, "REPO_ROOT", self.repo):
            # First prove multi-round isolated refinement deterministically:
            # Candidate 1 (`raise ValueError`) fails test_zero_count_returns_zero -> restored -> Candidate 2 (`return 0.0`) passes on round 2.
            refined = npg.verify_and_refine_in_isolated_workspace(
                self.repo,
                [
                    {
                        "origin": "candidate_raise_value_error",
                        "score": 0.9,
                        "target_files": ["svc/ledger.py"],
                        "edits": {
                            "svc/ledger.py": (
                                "def unit_rate(total: float, count: int) -> float:\n"
                                "    if count == 0:\n"
                                "        raise ValueError('zero count')\n"
                                "    return total / count\n"
                            )
                        },
                    },
                    {
                        "origin": "candidate_return_zero",
                        "score": 0.8,
                        "target_files": ["svc/ledger.py"],
                        "edits": {
                            "svc/ledger.py": (
                                "def unit_rate(total: float, count: int) -> float:\n"
                                "    if count == 0:\n"
                                "        return 0.0\n"
                                "    return total / count\n"
                            )
                        },
                    },
                ],
                ["svc/test_ledger.py"],
                max_candidates=3,
            )
            self.assertTrue(refined["ok"], refined)
            self.assertEqual(refined["rounds_used"], 2)
            self.assertEqual(refined["attempts"][0]["test_status"], "FAIL")
            self.assertEqual(refined["attempts"][1]["test_status"], "PASS")
            self.assertEqual(refined["verified_candidate"]["origin"], "candidate_return_zero")
            # Real repo must still be untouched after isolated verification
            self.assertNotIn("if count == 0:", (self.repo / "svc" / "ledger.py").read_text(encoding="utf-8"))

            # Now run full intelligence workflow on root scope "." with ApprovalGate
            sub = iw.submit_intelligence_command(
                self.conn,
                {
                    "command": "Diagnose ZeroDivisionError in svc/ledger.py and propose verified patch",
                    "permission_policy": "approval_required",
                    "target_path": ".",
                    "apply_repair": True,
                    "repo_verify_tests": ["svc/test_ledger.py"],
                    "user_id": "dev",
                    "user_role": "user",
                    "data_dir": str(self.data_dir),
                },
            )
            self.assertTrue(sub["ok"], sub)
            run = sub["run"]
            self.assertEqual(run["status"], "PENDING_APPROVAL", run)
            self.assertEqual(run["pending_action"]["kind"], "repository_patch")
            self.assertIn("return 0.0", run["pending_action"]["edits"]["svc/ledger.py"])
            # Real repo must still be untouched prior to approval
            self.assertNotIn("if count == 0:", (self.repo / "svc" / "ledger.py").read_text(encoding="utf-8"))

            iso_ev = [e for e in run["evidence"] if e["kind"] == "isolated_pre_approval_verification"]
            self.assertEqual(len(iso_ev), 1)
            self.assertTrue(iso_ev[0]["payload"]["ok"])
            self.assertGreaterEqual(iso_ev[0]["payload"]["rounds_used"], 1)
            self.assertLessEqual(iso_ev[0]["payload"]["rounds_used"], 3)

            approved = iw.approve_intelligence_run(
                self.conn,
                {
                    "run_id": run["id"],
                    "decision": "approve",
                    "admin_id": "adm",
                    "admin_email": "admin@zyrquen.local",
                    "user_role": "admin",
                    "data_dir": str(self.data_dir),
                },
            )
            self.assertTrue(approved["ok"], approved)
            done = approved["run"]
            self.assertEqual(done["status"], "PASS", done["verification"])
            self.assertTrue(done["verification"]["can_claim_success"])

    def test_unrepairable_repo_bug_fails_honestly_and_logs_ohem_failure_case(self) -> None:
        (self.repo / "svc" / "complex_logic.py").write_text(
            "def sort_pairs(items):\n    return list(reversed(items))\n",
            encoding="utf-8",
        )
        (self.repo / "svc" / "test_complex_logic.py").write_text(
            "import unittest\n"
            "from svc.complex_logic import sort_pairs\n\n"
            "class ComplexTests(unittest.TestCase):\n"
            "    def test_sort(self):\n"
            "        self.assertEqual(sort_pairs([3, 1, 2]), [1, 2, 3])\n",
            encoding="utf-8",
        )
        with mock.patch.object(iw, "REPO_ROOT", self.repo):
            sub = iw.submit_intelligence_command(
                self.conn,
                {
                    "command": "Repair sort_pairs failure",
                    "permission_policy": "approval_required",
                    "target_path": "svc",
                    "apply_repair": True,
                    "repo_verify_tests": ["svc/test_complex_logic.py"],
                    "user_id": "dev",
                    "user_role": "user",
                    "data_dir": str(self.data_dir),
                },
            )
            self.assertTrue(sub["ok"], sub)
            run = sub["run"]
            self.assertEqual(run["status"], "FAIL", run["verification"])
            self.assertFalse(run["verification"]["can_claim_success"])
            self.assertEqual(run["verification"]["unit_tests"]["status"], "FAIL")

    def test_r4_seen_and_unseen_patch_evaluation_harness(self) -> None:
        cases = [
            {
                "id": "seen-missing-import",
                "split": "seen",
                "query": "Fix missing json import in serializer",
                "test_paths": ["pkg/test_ser.py"],
                "files": {
                    "pkg/__init__.py": "",
                    "pkg/ser.py": "def encode(obj):\n    return json.dumps(obj)\n",
                    "pkg/test_ser.py": (
                        "import unittest\nfrom pkg.ser import encode\n"
                        "class T(unittest.TestCase):\n"
                        "    def test_ok(self):\n"
                        "        self.assertEqual(encode({'a': 1}), '{\"a\": 1}')\n"
                    ),
                },
            },
            {
                "id": "unseen-cross-file-kwarg",
                "split": "unseen",
                "query": "Fix keyword mismatch between caller and config builder",
                "test_paths": ["app/test_runner.py"],
                "files": {
                    "app/__init__.py": "",
                    "app/config.py": "def make_cfg(timeout_sec: int = 5):\n    return {'timeout': timeout_sec}\n",
                    "app/runner.py": "from app.config import make_cfg\ndef run():\n    return make_cfg(timout_sec=10)\n",
                    "app/test_runner.py": (
                        "import unittest\nfrom app.runner import run\n"
                        "class T(unittest.TestCase):\n"
                        "    def test_run(self):\n"
                        "        self.assertEqual(run(), {'timeout': 10})\n"
                    ),
                },
            },
            {
                "id": "unseen-cross-file-attr",
                "split": "unseen",
                "query": "Fix attribute typo in pipeline step",
                "test_paths": ["pipe/test_step.py"],
                "files": {
                    "pipe/__init__.py": "",
                    "pipe/store.py": "class Store:\n    def fetch_value(self):\n        return 99\n",
                    "pipe/step.py": "from pipe.store import Store\ndef read_val():\n    return Store().fetch_valeu()\n",
                    "pipe/test_step.py": (
                        "import unittest\nfrom pipe.step import read_val\n"
                        "class T(unittest.TestCase):\n"
                        "    def test_read(self):\n"
                        "        self.assertEqual(read_val(), 99)\n"
                    ),
                },
            },
            {
                "id": "unseen-unrepairable-negative",
                "split": "unseen",
                "query": "Attempt to repair complex semantic algorithm defect",
                "test_paths": ["neg/test_algo.py"],
                "files": {
                    "neg/__init__.py": "",
                    "neg/algo.py": "def median(nums):\n    return nums[0]\n",
                    "neg/test_algo.py": (
                        "import unittest\nfrom neg.algo import median\n"
                        "class T(unittest.TestCase):\n"
                        "    def test_med(self):\n"
                        "        self.assertEqual(median([9, 1, 5]), 5)\n"
                    ),
                },
            },
        ]
        ev = npg.evaluate_native_patch_generation(cases, conn=self.conn)
        self.assertTrue(ev["ok"])
        self.assertFalse(ev["external_models_used"])
        self.assertEqual(ev["total_cases"], 4)
        self.assertEqual(ev["unseen_total"], 3)
        self.assertEqual(ev["unseen_pass_count"], 2)  # 2 repairable unseen pass, 1 unrepairable fails honestly
        self.assertAlmostEqual(ev["unseen_pass_rate"], 0.6667, places=3)
        by_id = {r["id"]: r for r in ev["results"]}
        self.assertTrue(by_id["seen-missing-import"]["passed"])
        self.assertTrue(by_id["unseen-cross-file-kwarg"]["passed"])
        self.assertTrue(by_id["unseen-cross-file-attr"]["passed"])
        self.assertFalse(by_id["unseen-unrepairable-negative"]["passed"])

    def test_prompt_alignment_byte_token_budget_and_import_context_scoring(self) -> None:
        import gzip
        import json
        from dataclasses import asdict
        from v2.zyrquen_v2_pure import PureNativeTransformerLMV2, PureZyrquenV2Config

        cfg = PureZyrquenV2Config(
            vocab_size=258,
            pad_token_id=256,
            eos_token_id=257,
            d_model=24,
            n_heads=2,
            n_layers=2,
            d_ff=48,
            base_seq_len=64,
            max_seq_len=256,
            seed=19,
        )
        pure = PureNativeTransformerLMV2(cfg, backend="pure")
        ckpt_path = self.data_dir / "checkpoints" / "v4_eval_aligned_test.json.gz"
        with gzip.open(ckpt_path, "wb") as fh:
            fh.write(
                json.dumps(
                    {
                        "schema": "zyrquen.v4.pure_checkpoint",
                        "config": asdict(pure.cfg),
                        "params": pure.params,
                        "global_step": 100,
                    }
                ).encode("utf-8")
            )

        (self.repo / "svc" / "tax.py").write_text(
            "def calc_vat(x: float) -> float:\n    return round(x * 0.07, 2)\n",
            encoding="utf-8",
        )
        buggy_exporter = (
            "from svc.tax import calc_vat\n\n"
            "def render_invoice(inv_id: str, total: float) -> str:\n"
            "    return json.dumps({'id': inv_id, 'vat': calc_vat(total)})\n"
        )
        patched_exporter = "import json\n" + buggy_exporter
        (self.repo / "svc" / "exporter.py").write_text(buggy_exporter, encoding="utf-8")

        loaded = npg.load_active_native_model(checkpoint_path=ckpt_path)
        self.assertTrue(loaded.provenance["model_trained"])
        self.assertEqual(loaded.provenance["max_seq_len"], 256)

        with mock.patch.object(
            npg, "load_active_native_model", return_value=loaded
        ), mock.patch.object(
            loaded.reasoning_core,
            "solve_with_reasoning",
            wraps=loaded.reasoning_core.solve_with_reasoning,
        ) as solve_spy:
            res = npg.generate_and_rank_repo_patches(
                self.repo,
                localized_candidates=[
                    {
                        "file": "svc/exporter.py",
                        "score": 0.95,
                        "symbols": ["render_invoice"],
                        "line": 3,
                    }
                ],
                diagnosis={
                    "root_cause": "missing_import",
                    "target_file": "svc/exporter.py",
                    "repairable": True,
                    "patch": {"svc/exporter.py": patched_exporter},
                },
                stderr="NameError: name 'json' is not defined",
                scope_rel="svc",
                checkpoint_path=ckpt_path,
                include_native_synthesis=True,
            )

        self.assertTrue(res["ok"])
        self.assertTrue(solve_spy.called)
        call_prompt = solve_spy.call_args.args[0]
        call_kwargs = solve_spy.call_args.kwargs
        self.assertTrue(call_prompt.startswith("FIX: svc/exporter.py::render_invoice | CAUSE: missing_import\n"))
        self.assertNotIn("# fix:", call_prompt)
        self.assertNotIn("FIX:", call_kwargs["syntax_prefix"])
        self.assertGreater(call_kwargs["max_new_tokens"], 32)
        self.assertLessEqual(call_kwargs["max_new_tokens"], 96)

        synth_meta = res["patch_manifest"]["synthesis_attempt"]
        self.assertEqual(synth_meta["prompt_format"], "fix_cause_header_aligned")
        self.assertEqual(synth_meta["token_unit"], "byte_token")
        self.assertGreater(synth_meta["generation_budget"], 32)
        self.assertLessEqual(
            synth_meta["prompt_tokens"] + synth_meta["generation_budget"], 256
        )

        # File-aware scoring must distinguish buggy (no `import json`) vs patched (`import json`)
        nm_score = res["selected_candidate"]["native_model_score"]
        self.assertNotEqual(nm_score["buggy_loss"], nm_score["patched_loss"])
        self.assertNotEqual(nm_score["contrastive_margin"], 0.0)

        # Verify AST-valid missing_import splicing helper prepends model-generated import cleanly
        spliced, splice_err = npg._splice_synthesized_python(
            buggy_exporter,
            "import json\nfrom svc.tax import calc_vat\n",
            root_cause="missing_import",
            target_symbol="render_invoice",
            start_ln=3,
            end_ln=4,
            syntax_prefix="from svc.tax import calc_vat\n",
        )
        self.assertIsNone(splice_err)
        self.assertIsNotNone(spliced)
        self.assertTrue(spliced.startswith("import json\n"))


if __name__ == "__main__":
    unittest.main()
