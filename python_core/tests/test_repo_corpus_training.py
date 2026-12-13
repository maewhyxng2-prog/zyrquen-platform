"""Unit tests for isolated ZYRQUEN V2 repo-corpus training runner."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

PYTHON_CORE_DIR = Path(__file__).resolve().parent.parent
if str(PYTHON_CORE_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_CORE_DIR))

from tests.test_corpus_dry_run_audit import _write_synthetic_corpus_dir  # noqa: E402
from v2.repo_corpus_builder import _sha256_text  # noqa: E402
from tests.tier2_test_support import TEST_SECRET, TicketBench  # noqa: E402
from training_gate import training_scope  # noqa: E402
from v2.run_repo_corpus_training import run_repo_corpus_training  # noqa: E402


class TestRepoCorpusTraining(unittest.TestCase):
    def test_isolated_training_produces_checkpoints_sha256_and_fail_closed_gate(self) -> None:
        p1 = [
            "def p1_plus_two(x):\n    return x + 2\n",
            "def p1_times_three(x):\n    return x * 3\n",
            "def p1_is_zero(x):\n    return x == 0\n",
            "def p1_abs_val(x):\n    return x if x >= 0 else -x\n",
        ]
        p2 = [
            "def p2_minus_five(x):\n    return x - 5\n",
            "def p2_half(x):\n    return x // 2\n",
            "def p2_square_plus(x):\n    return x * x + 1\n",
            "def p2_clip_ten(x):\n    return min(10, max(0, x))\n",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cdir = tmp_path / "corpus"
            cdir.mkdir()
            hashes = _write_synthetic_corpus_dir(cdir, p1, p2)
            bench = TicketBench(tmp_path)  # test-local ticket store, test secret; not a real approval
            aid = bench.issue(training_scope(hashes["comb"]))

            res = run_repo_corpus_training(
                approval_id=aid,
                approval_db=bench.db,
                approval_secret=TEST_SECRET,
                corpus_dir=cdir,
                output_root=tmp_path / "runs",
                seeds=(42,),
                steps_p1=4,
                steps_p2=4,
                checkpoint_every=2,
                batch_size=2,
                backend="pure",
                expected_p1_count=4,
                expected_p2_count=4,
                expected_p1_sha256=hashes["p1"],
                expected_p2_sha256=hashes["p2"],
                expected_combined_sha256=hashes["comb"],
            )

            self.assertEqual(res["backend"], "pure_python_3.11_stdlib")
            self.assertTrue(res["step6600_untouched"])
            self.assertFalse(res["provenance_policy"]["is_original_step6600_transfer_train"])
            self.assertFalse(res["provenance_policy"]["safe_for_step6600_continual_claim"])
            self.assertTrue(Path(res["manifest_path"]).is_file())
            self.assertEqual(len(res["runs"]), 1)

            run = res["runs"][0]
            self.assertEqual(run["training_metrics"]["p1_global_step"], 4)
            self.assertEqual(run["training_metrics"]["p2_global_step"], 8)
            self.assertEqual(len(run["checkpoints"]["periodic"]), 4)
            p2_ckpt = Path(run["checkpoints"]["phase2_final"]["path"])
            self.assertTrue(p2_ckpt.is_file())
            approval_path = Path(run["checkpoints"]["phase2_final"]["approval_record"])
            self.assertTrue(approval_path.is_file())
            approval = json.loads(approval_path.read_text(encoding="utf-8"))
            self.assertEqual(approval["status"], "REJECTED_BY_GATE")
            self.assertFalse(approval["approved"])

    def test_blocks_training_on_unseen_leakage_or_sha_tamper(self) -> None:
        p1 = ["def p1_safe_fn(x):\n    return x + 1\n"]
        p2 = ["def avg_or_zero(vals):\n    return sum(vals) / len(vals) if vals else 0.0\n"]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cdir = tmp_path / "corpus"
            cdir.mkdir()
            hashes = _write_synthetic_corpus_dir(cdir, p1, p2)

            with self.assertRaises(RuntimeError):
                run_repo_corpus_training(
                    corpus_dir=cdir,
                    output_root=tmp_path / "runs",
                    seeds=(42,),
                    steps_p1=2,
                    steps_p2=2,
                    expected_p1_count=1,
                    expected_p2_count=1,
                    expected_p1_sha256=hashes["p1"],
                    expected_p2_sha256=hashes["p2"],
                    expected_combined_sha256=hashes["comb"],
                )

            # Also verify SHA mismatch fails closed
            p2_clean = ["def p2_safe_fn(x):\n    return x - 1\n"]
            hashes_clean = _write_synthetic_corpus_dir(cdir, p1, p2_clean)
            (cdir / "phase2_train.jsonl").write_text(
                json.dumps(
                    {
                        "text": "def p2_safe_fn(x):\n    return x - 99\n",
                        "symbol": "p2_safe_fn",
                        "source_file": "synthetic_p2.py",
                        "sha256": _sha256_text(p2_clean[0]),
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeError):
                run_repo_corpus_training(
                    corpus_dir=cdir,
                    output_root=tmp_path / "runs",
                    seeds=(42,),
                    steps_p1=2,
                    steps_p2=2,
                    expected_p1_count=1,
                    expected_p2_count=1,
                    expected_p1_sha256=hashes_clean["p1"],
                    expected_p2_sha256=hashes_clean["p2"],
                    expected_combined_sha256=hashes_clean["comb"],
                )


if __name__ == "__main__":
    unittest.main()
