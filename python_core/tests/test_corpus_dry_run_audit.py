"""Unit tests for Corpus Integrity & Training Dry-Run Audit."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PYTHON_CORE_DIR = Path(__file__).resolve().parent.parent
if str(PYTHON_CORE_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_CORE_DIR))

from v2.corpus_dry_run_audit import (  # noqa: E402
    audit_cross_phase_and_leakage,
    audit_jsonl_and_manifest,
    audit_trainer_dry_run,
    run_corpus_integrity_and_dryrun_audit,
)
from v2.repo_corpus_builder import _sha256_text, _sha256_texts  # noqa: E402


def _write_synthetic_corpus_dir(root: Path, p1_texts: list[str], p2_texts: list[str]) -> dict[str, str]:
    p1_sha = _sha256_texts(p1_texts)
    p2_sha = _sha256_texts(p2_texts)
    comb_sha = _sha256_texts(p1_texts + p2_texts)

    (root / "phase1_train.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "text": t,
                    "symbol": f"p1_fn_{i}",
                    "source_file": "synthetic_p1.py",
                    "sha256": _sha256_text(t),
                }
            )
            + "\n"
            for i, t in enumerate(p1_texts)
        ),
        encoding="utf-8",
    )
    (root / "phase2_train.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "text": t,
                    "symbol": f"p2_fn_{i}",
                    "source_file": "synthetic_p2.py",
                    "sha256": _sha256_text(t),
                }
            )
            + "\n"
            for i, t in enumerate(p2_texts)
        ),
        encoding="utf-8",
    )
    manifest = {
        "schema": "zyrquen.v2.repo_corpus_manifest",
        "is_original_step6600_transfer_train": False,
        "original_transfer_train_recovered": False,
        "safe_for_step6600_continual_claim": False,
        "extraction_summary": {
            "phase1_count": len(p1_texts),
            "phase2_count": len(p2_texts),
        },
        "dataset_fingerprints": {
            "phase1_dataset_sha256": p1_sha,
            "phase2_dataset_sha256": p2_sha,
            "combined_dataset_sha256": comb_sha,
        },
    }
    (root / "corpus_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"p1": p1_sha, "p2": p2_sha, "comb": comb_sha}


class TestCorpusDryRunAudit(unittest.TestCase):
    def test_end_to_end_audit_and_trainer_dry_run_pass(self) -> None:
        p1 = [
            "def p1_inc_one(x):\n    return x + 1\n",
            "def p1_dbl(x):\n    return x * 2\n",
            "def p1_neg(x):\n    return -x\n",
            "def p1_sq(x):\n    return x * x\n",
        ]
        p2 = [
            "def p2_sub_three(x):\n    return x - 3\n",
            "def p2_half_int(x):\n    return x // 2\n",
            "def p2_mod_five(x):\n    return x % 5\n",
            "def p2_cube(x):\n    return x * x * x\n",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cdir = tmp_path / "corpus"
            cdir.mkdir()
            hashes = _write_synthetic_corpus_dir(cdir, p1, p2)

            rep = run_corpus_integrity_and_dryrun_audit(
                corpus_dir=cdir,
                dryrun_root=tmp_path / "dryrun",
                experiment_name="unit_dryrun",
                seed=42,
                steps_p1=2,
                steps_p2=2,
                expected_p1_count=4,
                expected_p2_count=4,
                expected_p1_sha256=hashes["p1"],
                expected_p2_sha256=hashes["p2"],
                expected_combined_sha256=hashes["comb"],
                write_report=True,
            )
            self.assertTrue(rep["overall_passed"])
            self.assertTrue(rep["audit_1_and_2_jsonl_sha256_manifest"]["passed"])
            self.assertTrue(rep["audit_3_cross_phase_and_leakage"]["passed"])
            self.assertTrue(rep["audit_4_and_5_trainer_dryrun_and_checkpoint"]["passed"])
            self.assertFalse(rep["provenance_policy"]["is_original_step6600_transfer_train"])
            self.assertFalse(rep["provenance_policy"]["safe_for_step6600_continual_claim"])
            self.assertTrue(Path(rep["audit_report_path"]).is_file())

    def test_fail_closed_on_sha_tamper_cross_phase_dup_and_eval_leak(self) -> None:
        p1 = ["def p1_a(x):\n    return x + 1\n"]
        p2 = ["def p2_b(x):\n    return x - 1\n"]
        with tempfile.TemporaryDirectory() as tmp:
            cdir = Path(tmp)
            hashes = _write_synthetic_corpus_dir(cdir, p1, p2)

            # Tamper phase2 JSONL text after manifest write
            (cdir / "phase2_train.jsonl").write_text(
                json.dumps(
                    {
                        "text": "def p2_b(x):\n    return x - 2\n",
                        "symbol": "p2_b",
                        "source_file": "synthetic_p2.py",
                        "sha256": _sha256_text("def p2_b(x):\n    return x - 1\n"),
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            integrity_bad, _, _ = audit_jsonl_and_manifest(
                cdir,
                expected_p1_count=1,
                expected_p2_count=1,
                expected_p1_sha256=hashes["p1"],
                expected_p2_sha256=hashes["p2"],
                expected_combined_sha256=hashes["comb"],
            )
            self.assertFalse(integrity_bad["passed"])
            self.assertFalse(integrity_bad["manifest_sha_match"])
            self.assertEqual(integrity_bad["per_record_hash_mismatches"], 1)

        # Cross-phase normalized AST duplicate fails
        leak_dup = audit_cross_phase_and_leakage(
            [{"text": "def f1(a):\n    return a + 7\n", "symbol": "f1", "source_file": "a.py"}],
            [{"text": "def f2(b):\n    return b + 7\n", "symbol": "f2", "source_file": "b.py"}],
        )
        self.assertFalse(leak_dup["passed"])
        self.assertEqual(leak_dup["cross_phase_uniqueness"]["normalized_ast_overlap"], 1)

        # Unseen leak fails
        leak_eval = audit_cross_phase_and_leakage(
            [{"text": "def f1(a):\n    return a + 7\n", "symbol": "f1", "source_file": "a.py"}],
            [{"text": "def avg_or_zero(vals):\n    return sum(vals) / len(vals) if vals else 0.0\n", "symbol": "avg_or_zero", "source_file": "b.py"}],
        )
        self.assertFalse(leak_eval["passed"])
        self.assertGreaterEqual(len(leak_eval["eval_isolation"]["detect_task_leakage_unseen"]), 1)

    def test_trainer_dryrun_isolates_batches_and_verifies_optimizer_replay(self) -> None:
        p1 = ["def t1_a(x):\n    return x + 10\n", "def t1_b(x):\n    return x * 3\n"]
        p2 = ["def t2_a(x):\n    return x - 4\n", "def t2_b(x):\n    return x + 20\n"]
        with tempfile.TemporaryDirectory() as tmp:
            res = audit_trainer_dry_run(
                p1,
                p2,
                dryrun_root=Path(tmp),
                experiment_name="isolated_test_run",
                seed=7,
                steps_p1=3,
                steps_p2=3,
                batch_size=2,
                replay_ratio=0.5,
            )
            self.assertTrue(res["passed"])
            self.assertEqual(res["phase1_dryrun"]["eval_samples_leaked"], 0)
            self.assertEqual(res["phase2_dryrun"]["eval_samples_leaked"], 0)
            self.assertGreater(res["phase2_dryrun"]["samples_from_phase1_replay"], 0)
            self.assertTrue(res["checkpoint_and_optimizer_audit"]["tampered_sha256_rejected"])
            self.assertTrue(res["checkpoint_and_optimizer_audit"]["resumed_optimizer_and_continual_state_exact"])


if __name__ == "__main__":
    unittest.main()
