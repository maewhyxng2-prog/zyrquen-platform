"""Unit tests for Step 6600 continual training runner."""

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
from tests.tier2_test_support import TEST_SECRET, TicketBench  # noqa: E402
from training_gate import training_scope  # noqa: E402
from v2.run_step6600_continual_training import run_step6600_continual_training  # noqa: E402
from v2.zyrquen_v2_pure import (  # noqa: E402
    PureContinualTrainerV2,
    PureNativeTransformerLMV2,
    PureZyrquenV2Config,
)
from v2.zyrquen_v2_trainer import ByteTokenizer  # noqa: E402


class TestStep6600ContinualTraining(unittest.TestCase):
    def test_resumes_from_checkpoint_preserves_replay_and_applies_fail_closed_gate(self) -> None:
        p1 = [
            "def p1_step_a(x):\n    return x + 11\n",
            "def p1_step_b(x):\n    return x * 4\n",
        ]
        p2 = [
            "def p2_step_c(x):\n    return x - 7\n",
            "def p2_step_d(x):\n    return x // 3\n",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cdir = tmp_path / "corpus"
            cdir.mkdir()
            hashes = _write_synthetic_corpus_dir(cdir, p1, p2)

            tok = ByteTokenizer()
            cfg = PureZyrquenV2Config(
                vocab_size=tok.vocab_size,
                d_model=16,
                n_heads=2,
                n_layers=1,
                d_ff=32,
                base_seq_len=64,
                max_seq_len=256,
                seed=42,
            )
            seed_trainer = PureContinualTrainerV2(
                model=PureNativeTransformerLMV2(cfg),
                tokenizer=tok,
                lr=0.015,
                total_decay_steps=100,
                replay_capacity=128,
                consolidation_lambda=0.02,
                seed=42,
            )
            seed_trainer.train_steps(["def seed_fn(x):\n    return x + 1\n"], steps=2, batch_size=2, replay_ratio=0.0)
            seed_trainer.snapshot_consolidation_state(["def seed_fn(x):\n    return x + 1\n"])
            seed_trainer.global_step = 6600
            seed_ckpt, seed_sha = seed_trainer.save_checkpoint(tmp_path / "seed_step6600.json.gz")

            bench = TicketBench(tmp_path)  # test-local ticket store, test secret; not a real approval
            aid = bench.issue(training_scope(hashes["comb"], seed_sha))

            res = run_step6600_continual_training(
                approval_id=aid,
                approval_db=bench.db,
                approval_secret=TEST_SECRET,
                checkpoint_path=seed_ckpt,
                expected_checkpoint_sha256=seed_sha,
                corpus_dir=cdir,
                output_root=tmp_path / "runs",
                steps=4,
                checkpoint_every=2,
                batch_size=2,
                replay_ratio=0.5,
                consolidation_lambda=0.01,
                extend_context_to=512,
                seed=42,
                backend="pure",
                expected_p1_count=2,
                expected_p2_count=2,
                expected_p1_sha256=hashes["p1"],
                expected_p2_sha256=hashes["p2"],
                expected_combined_sha256=hashes["comb"],
            )

            self.assertEqual(res["source_checkpoint"]["starting_global_step"], 6600)
            self.assertEqual(res["hyperparams"]["ending_global_step"], 6604)
            self.assertTrue(res["source_checkpoint"]["unchanged_after_run"])
            self.assertEqual(res["source_checkpoint"]["extended_max_seq_len"], 512)
            self.assertGreaterEqual(res["source_checkpoint"]["post_training_replay_buffer_count"], 5)
            self.assertEqual(len(res["checkpoints"]["periodic"]), 2)
            self.assertTrue(Path(res["checkpoints"]["final"]["path"]).is_file())
            approval = json.loads(
                Path(res["checkpoints"]["final"]["approval_record"]).read_text(encoding="utf-8")
            )
            self.assertEqual(approval["status"], "REJECTED_BY_GATE")
            self.assertFalse(approval["approved"])

    def test_rejects_mismatched_source_checkpoint_sha256(self) -> None:
        p1 = ["def p1_only(x):\n    return x + 1\n"]
        p2 = ["def p2_only(x):\n    return x - 1\n"]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cdir = tmp_path / "corpus"
            cdir.mkdir()
            hashes = _write_synthetic_corpus_dir(cdir, p1, p2)

            tok = ByteTokenizer()
            cfg = PureZyrquenV2Config(
                vocab_size=tok.vocab_size, d_model=16, n_heads=2, n_layers=1, d_ff=32, base_seq_len=64, max_seq_len=256
            )
            tr = PureContinualTrainerV2(model=PureNativeTransformerLMV2(cfg), tokenizer=tok)
            ckpt, _ = tr.save_checkpoint(tmp_path / "ckpt.json.gz")

            with self.assertRaises(RuntimeError):
                run_step6600_continual_training(
                    checkpoint_path=ckpt,
                    expected_checkpoint_sha256="0" * 64,
                    corpus_dir=cdir,
                    output_root=tmp_path / "runs",
                    steps=2,
                    expected_p1_count=1,
                    expected_p2_count=1,
                    expected_p1_sha256=hashes["p1"],
                    expected_p2_sha256=hashes["p2"],
                    expected_combined_sha256=hashes["comb"],
                )


import hashlib
import zipfile

from checkpoint_hash import compute_file_sha256, save_checkpoint_sha256  # noqa: E402
from tools.recover_step6600 import inspect_and_recover_step6600  # noqa: E402
from v2.run_step6600_continual_training import verify_step6600_checkpoint  # noqa: E402


class TestStep6600RecoveryAndZipSupport(unittest.TestCase):
    def test_verify_and_stage_zip_wrapped_step6600_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            drive_dir = tmp_path / "drive" / "zyrquen"
            drive_dir.mkdir(parents=True)
            stage_dir = tmp_path / "staged"

            tok = ByteTokenizer()
            cfg = PureZyrquenV2Config(
                vocab_size=tok.vocab_size,
                d_model=16,
                n_heads=2,
                n_layers=1,
                d_ff=32,
                base_seq_len=64,
                max_seq_len=256,
                seed=42,
            )
            trainer = PureContinualTrainerV2(
                model=PureNativeTransformerLMV2(cfg),
                tokenizer=tok,
                lr=0.015,
                total_decay_steps=100,
                replay_capacity=128,
                consolidation_lambda=0.02,
                seed=42,
            )
            trainer.train_steps(["def seed_fn(x):\n    return x + 1\n"], steps=2, batch_size=2, replay_ratio=0.0)
            trainer.snapshot_consolidation_state(["def seed_fn(x):\n    return x + 1\n"])
            trainer.global_step = 6600
            inner_ckpt, _ = trainer.save_checkpoint(tmp_path / "inner_step6600.json.gz")

            zip_ckpt = drive_dir / "check_file2.zip"
            with zipfile.ZipFile(zip_ckpt, "w", compression=zipfile.ZIP_STORED) as zf:
                zf.write(inner_ckpt, arcname="inner_step6600.json.gz")
            _, zip_sha = save_checkpoint_sha256(zip_ckpt)

            history_file = drive_dir / "zyrquen_training_history.json"
            history_file.write_text(json.dumps({"global_step": 6600}), encoding="utf-8")

            report = inspect_and_recover_step6600(
                search_roots=[tmp_path / "drive"],
                drive_mount_path=tmp_path / "drive",
                expected_sha256=zip_sha,
                stage_dir=stage_dir,
                require_cuda=False,
            )

            self.assertTrue(report["ready_to_resume_training"])
            self.assertIsNotNone(report["recovered_step6600"])
            self.assertEqual(report["recovered_step6600"]["sha256"], zip_sha)
            ver = report["recovered_step6600"]["verification"]
            self.assertTrue(ver["sha256_verified"])
            self.assertTrue(ver["unchanged_after_inspect"])
            self.assertEqual(ver["checkpoint_state"]["global_step"], 6600)
            self.assertTrue(ver["checkpoint_state"]["optimizer_resume_info"]["optimizer_state_complete"])
            self.assertGreaterEqual(ver["checkpoint_state"]["training_history_len"], 1)
            self.assertEqual(len(report["history_files_found"]), 1)
            self.assertTrue(report["staged"]["source_untouched"])
            staged_path = Path(report["staged"]["staged_checkpoint"])
            self.assertTrue(staged_path.is_file())
            self.assertEqual(compute_file_sha256(staged_path), zip_sha)

    def test_verify_blocks_wrong_step_and_missing_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            missing = verify_step6600_checkpoint(checkpoint_path=tmp_path / "missing.zip")
            self.assertFalse(missing["ready_to_resume_training"])
            self.assertFalse(missing["checkpoint_found"])

            tok = ByteTokenizer()
            cfg = PureZyrquenV2Config(
                vocab_size=tok.vocab_size, d_model=16, n_heads=2, n_layers=1, d_ff=32, base_seq_len=64, max_seq_len=256
            )
            tr = PureContinualTrainerV2(model=PureNativeTransformerLMV2(cfg), tokenizer=tok)
            tr.global_step = 3000
            ckpt, sha = tr.save_checkpoint(tmp_path / "v2_step3000.json.gz")

            wrong_step = verify_step6600_checkpoint(
                checkpoint_path=ckpt,
                expected_checkpoint_sha256=sha,
                expected_step=6600,
            )
            self.assertFalse(wrong_step["ready_to_resume_training"])
            self.assertTrue(any("STEP_MISMATCH" in r for r in wrong_step["blocking_reasons"]))

            # Also verify fail-closed recovery scan when no Step 6600 checkpoint exists
            empty_report = inspect_and_recover_step6600(
                search_roots=[tmp_path / "empty"],
                drive_mount_path=tmp_path / "unmounted_drive",
            )
            self.assertFalse(empty_report["ready_to_resume_training"])
            self.assertIn("GOOGLE_DRIVE_NOT_MOUNTED", empty_report["blocking_reasons"])
            self.assertIn("STEP6600_CHECKPOINT_NOT_RECOVERED", empty_report["blocking_reasons"])

    def test_prepare_training_suite_end_to_end(self) -> None:
        from tools.prepare_training_suite import prepare_training_suite

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            rep = prepare_training_suite(
                corpus_dir=tmp_path / "corpus",
                workspace_root=tmp_path / "workspace",
                search_roots=[tmp_path / "empty_search"],
                drive_mount_path=tmp_path / "unmounted_drive",
                require_cuda=False,
                run_dry_run=True,
                rebuild_cuda_package=False,
            )
            self.assertTrue(rep["corpus_and_pipeline_ready"])
            self.assertTrue(rep["corpus"]["integrity_passed"])
            self.assertTrue(rep["corpus"]["leakage_passed"])
            self.assertTrue(rep["corpus"]["dryrun_passed"])
            self.assertFalse(rep["ready_to_resume_step6600_training"])
            self.assertTrue((tmp_path / "corpus" / "phase1_train.jsonl").is_file())
            self.assertTrue((tmp_path / "corpus" / "phase2_train.jsonl").is_file())
            self.assertTrue((tmp_path / "workspace" / "training_suite_manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
