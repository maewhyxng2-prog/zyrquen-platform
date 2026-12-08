from __future__ import annotations

import gzip
import io
import json
import sys
import os
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))
PYTHON_CORE = ROOT.parent / "python_core"
if str(PYTHON_CORE) not in sys.path:
    sys.path.insert(0, str(PYTHON_CORE))

from tools.resume_v2_lab import KNOWN_CHECKPOINT_SHA256, main as resume_lab_main, sha256_file
from apps.core.workflow import WorkflowGovernance, WorkflowStepSpec, WorkflowStore
from tools.training_gate import ACTION_TYPE, STEP_KEY, build_training_scope, file_sha256

_TEST_APPROVAL_SECRET = "unit-test-resume-lab-secret-0123456789"


def _run_main(argv: list[str]) -> int:
    """Run resume_v2_lab.main; training runs get a real, exactly-scoped Tier-2 ticket first.

    Verify-only runs are passed through untouched (they never need a ticket).
    """
    if "--train-file" not in argv or "--target-step" not in argv or "--verify-only" in argv:
        return resume_lab_main(argv)
    ckpt = Path(argv[argv.index("--checkpoint") + 1])
    train = Path(argv[argv.index("--train-file") + 1])
    target = int(argv[argv.index("--target-step") + 1])
    with tempfile.TemporaryDirectory() as gate_td:
        db = Path(gate_td) / "gate.db"
        store = WorkflowStore(db)
        gov = WorkflowGovernance(store, approval_secret=_TEST_APPROVAL_SECRET, require_explicit_secret=True)
        step = WorkflowStepSpec(
            step_key=STEP_KEY, handler_key="train.execute", tier="tier2_approval", action_type=ACTION_TYPE
        )
        run, _ = store.create_run(
            workflow_key="training.run", workflow_version="1", trigger_type="manual",
            trigger_payload={}, steps=[step.to_dict()], requested_by_user_id="requester",
        )
        scope = build_training_scope(
            checkpoint_sha256=file_sha256(ckpt), train_file_sha256=file_sha256(train), target_step=target
        )
        pending = gov.ensure_pending_approval(
            run_id=run["id"], step=step, requested_by_user_id="requester", scope=scope, ttl_seconds=3600
        )
        gov.decide_approval(pending["id"], approve=True, approver_user_id="admin-1", approver_role="admin")
        with mock.patch.dict(os.environ, {"ZYRQUEN_APPROVAL_SECRET": _TEST_APPROVAL_SECRET}):
            return resume_lab_main(argv + ["--approval-id", pending["id"], "--approval-db", str(db)])
from v2.zyrquen_v2_pure import PureContinualTrainerV2, PureNativeTransformerLMV2, PureZyrquenV2Config
from v2.zyrquen_v2_trainer import ByteTokenizer


def _make_tiny_checkpoint(out_dir: Path, name: str, *, step_count: int = 12) -> tuple[Path, str]:
    tok = ByteTokenizer()
    cfg = PureZyrquenV2Config(
        vocab_size=tok.vocab_size,
        d_model=8,
        n_heads=2,
        n_layers=1,
        d_ff=16,
        base_seq_len=16,
        max_seq_len=32,
        seed=7,
    )
    model = PureNativeTransformerLMV2(cfg, backend="pure")
    trainer = PureContinualTrainerV2(
        model,
        tok,
        lr=0.015,
        min_lr_ratio=0.15,
        warmup_steps=2,
        total_decay_steps=6,
        seed=123,
    )
    texts = [
        "hello world this is continual learning sample one",
        "alpha beta gamma delta epsilon zeta sample two",
        "zyrquen native checkpoint verification sample three",
    ]
    trainer.train_steps(texts, steps=step_count, batch_size=2, replay_ratio=0.5)
    trainer.snapshot_consolidation_state(texts[:2])
    ckpt_path = out_dir / name
    _, digest = trainer.save_checkpoint(ckpt_path)
    return ckpt_path, digest


class TestResumeV2LabLRAndRNG(unittest.TestCase):
    def test_locked_branch_and_comparator_sha256_entries(self) -> None:
        self.assertEqual(
            KNOWN_CHECKPOINT_SHA256["v2_long9000_rng_step8075.json.gz"],
            "ef39cee28fb40a9210b29eed2820032eec30c33901cc63519cc92f34c5577231",
        )
        self.assertEqual(
            KNOWN_CHECKPOINT_SHA256["v2_long9000_rng_step8125.json.gz"],
            "62bdb0c453b8890dabd708d437c2d4c14b0ca14fb27b97415e86d59ec6f4845f",
        )
        self.assertIn("v2_long9000_rng_step8550.json.gz", KNOWN_CHECKPOINT_SHA256)
        self.assertIn("v2_long9000_rng_step10000.json.gz", KNOWN_CHECKPOINT_SHA256)

    def test_lr_override_none_and_cosine_and_linear_persist(self) -> None:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as data_td:
            out_dir = Path(td)
            ckpt_path, orig_sha = _make_tiny_checkpoint(out_dir, "tiny_base_step12.json.gz", step_count=12)
            train_file = Path(data_td) / "train.jsonl"
            train_file.write_text(
                "\n".join(
                    json.dumps({"text": f"branch training sample {i} continual verification"})
                    for i in range(6)
                )
                + "\n",
                encoding="utf-8",
            )

            # 1) Constant LR override (--lr 0.0005 without --lr-decay)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = _run_main(
                    [
                        "--out-dir",
                        str(out_dir),
                        "--checkpoint",
                        str(ckpt_path),
                        "--train-file",
                        str(train_file),
                        "--target-step",
                        "15",
                        "--chunk-steps",
                        "3",
                        "--run-prefix",
                        "branch_none",
                        "--backend",
                        "pure",
                        "--lr",
                        "0.0005",
                    ]
                )
            self.assertEqual(rc, 0)
            self.assertEqual(sha256_file(ckpt_path), orig_sha)
            out_none = out_dir / "branch_none_step15.json.gz"
            self.assertTrue(out_none.is_file())
            with gzip.open(out_none, "rt", encoding="utf-8") as fh:
                payload = json.load(fh)
            self.assertAlmostEqual(payload["trainer_hparams"]["lr"], 0.0005, places=9)
            self.assertEqual(payload["trainer_hparams"]["lr_decay_mode"], "none")
            recent_lrs = [r["lr"] for r in payload["training_history"][-3:]]
            self.assertEqual(len(recent_lrs), 3)
            for val in recent_lrs:
                self.assertAlmostEqual(val, 0.0005, places=9)

            # 2) Cosine decay from resumed step 12 -> 16
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = _run_main(
                    [
                        "--out-dir",
                        str(out_dir),
                        "--checkpoint",
                        str(ckpt_path),
                        "--train-file",
                        str(train_file),
                        "--target-step",
                        "16",
                        "--chunk-steps",
                        "4",
                        "--run-prefix",
                        "branch_cos",
                        "--backend",
                        "pure",
                        "--lr",
                        "0.0008",
                        "--lr-decay",
                        "cosine",
                        "--min-lr-ratio",
                        "0.1",
                    ]
                )
            self.assertEqual(rc, 0)
            out_cos = out_dir / "branch_cos_step16.json.gz"
            with gzip.open(out_cos, "rt", encoding="utf-8") as fh:
                cos_payload = json.load(fh)
            self.assertEqual(cos_payload["trainer_hparams"]["lr_decay_mode"], "cosine")
            self.assertEqual(cos_payload["trainer_hparams"]["lr_schedule_start_step"], 12)
            self.assertEqual(cos_payload["trainer_hparams"]["lr_schedule_decay_steps"], 4)
            cos_lrs = [r["lr"] for r in cos_payload["training_history"][-4:]]
            self.assertLess(cos_lrs[-1], cos_lrs[0])
            self.assertAlmostEqual(cos_lrs[-1], 0.00008, places=9)

            # 3) Linear decay from resumed step 12 -> 16
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = _run_main(
                    [
                        "--out-dir",
                        str(out_dir),
                        "--checkpoint",
                        str(ckpt_path),
                        "--train-file",
                        str(train_file),
                        "--target-step",
                        "16",
                        "--chunk-steps",
                        "4",
                        "--run-prefix",
                        "branch_lin",
                        "--backend",
                        "pure",
                        "--lr",
                        "0.001",
                        "--lr-decay",
                        "linear",
                        "--min-lr-ratio",
                        "0.2",
                    ]
                )
            self.assertEqual(rc, 0)
            out_lin = out_dir / "branch_lin_step16.json.gz"
            with gzip.open(out_lin, "rt", encoding="utf-8") as fh:
                lin_payload = json.load(fh)
            lin_lrs = [r["lr"] for r in lin_payload["training_history"][-4:]]
            self.assertAlmostEqual(lin_lrs[0], 0.0008, places=9)
            self.assertAlmostEqual(lin_lrs[-1], 0.0002, places=9)

    def test_rng_state_round_trip_and_verify_only_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            ckpt_path, _ = _make_tiny_checkpoint(out_dir, "tiny_rng_step12.json.gz", step_count=12)

            tok = ByteTokenizer()
            reloaded = PureContinualTrainerV2.load_checkpoint(ckpt_path, tok, backend="pure")
            self.assertTrue(reloaded.optimizer_resume_info["rng_state_present"])
            self.assertTrue(reloaded.optimizer_resume_info["rng_state_restored"])
            self.assertTrue(reloaded.optimizer_resume_info["optimizer_state_complete"])
            sample_a = [reloaded.rng.random() for _ in range(5)]

            reloaded_again = PureContinualTrainerV2.load_checkpoint(ckpt_path, tok, backend="pure")
            sample_b = [reloaded_again.rng.random() for _ in range(5)]
            self.assertEqual(sample_a, sample_b)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = _run_main(
                    [
                        "--out-dir",
                        str(out_dir),
                        "--checkpoint",
                        str(ckpt_path),
                        "--verify-only",
                        "--backend",
                        "pure",
                        "--lr",
                        "0.0004",
                        "--lr-decay",
                        "cosine",
                        "--lr-decay-steps",
                        "200",
                    ]
                )
            self.assertEqual(rc, 0)
            output = buf.getvalue()
            self.assertIn("Optimizer / RNG", output)
            self.assertIn("rng_saved=True | rng_restored=True", output)
            self.assertIn("LR override", output)
            self.assertIn("active_lr=0.000400", output)
            self.assertIn("mode=cosine", output)

    def test_legacy_checkpoint_compatibility_and_chunk_continuation(self) -> None:
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as data_td:
            out_dir = Path(td)
            ckpt_path, _ = _make_tiny_checkpoint(out_dir, "legacy_step12.json.gz", step_count=12)
            # Strip py_rng_state and new LR fields to simulate pre-update Drive checkpoints (8075/8125)
            with gzip.open(ckpt_path, "rt", encoding="utf-8") as fh:
                legacy_payload = json.load(fh)
            legacy_payload.pop("py_rng_state", None)
            legacy_payload.pop("torch_rng_state", None)
            for key in ("lr_decay_mode", "lr_schedule_start_step", "lr_schedule_decay_steps", "seed"):
                legacy_payload["trainer_hparams"].pop(key, None)
            with gzip.open(ckpt_path, "wb") as fh:
                fh.write(json.dumps(legacy_payload).encode("utf-8"))
            Path(f"{ckpt_path}.sha256").write_text(f"{sha256_file(ckpt_path)}  {ckpt_path.name}\n", encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = _run_main(
                    [
                        "--out-dir",
                        str(out_dir),
                        "--checkpoint",
                        str(ckpt_path),
                        "--verify-only",
                        "--backend",
                        "pure",
                    ]
                )
            self.assertEqual(rc, 0)
            verify_out = buf.getvalue()
            self.assertIn("rng_saved=False | rng_restored=False", verify_out)
            self.assertIn("active_lr=0.002250", verify_out)
            self.assertIn("mode=legacy", verify_out)

            # Resume from legacy checkpoint with --lr 0.0008 --lr-decay cosine --lr-decay-steps 4 -> step 14
            train_file = Path(data_td) / "train.jsonl"
            train_file.write_text(
                "\n".join(json.dumps({"text": f"chunk continuation text {i}"}) for i in range(6)) + "\n",
                encoding="utf-8",
            )
            rc1 = _run_main(
                [
                    "--out-dir",
                    str(out_dir),
                    "--checkpoint",
                    str(ckpt_path),
                    "--train-file",
                    str(train_file),
                    "--target-step",
                    "14",
                    "--chunk-steps",
                    "2",
                    "--run-prefix",
                    "branch_cont",
                    "--backend",
                    "pure",
                    "--lr",
                    "0.0008",
                    "--lr-decay",
                    "cosine",
                    "--lr-decay-steps",
                    "4",
                    "--min-lr-ratio",
                    "0.1",
                ]
            )
            self.assertEqual(rc1, 0)
            # Continue chunk 14 -> 16 WITHOUT passing --lr or --lr-decay again
            ckpt_14 = out_dir / "branch_cont_step14.json.gz"
            rc2 = _run_main(
                [
                    "--out-dir",
                    str(out_dir),
                    "--checkpoint",
                    str(ckpt_14),
                    "--train-file",
                    str(train_file),
                    "--target-step",
                    "16",
                    "--chunk-steps",
                    "2",
                    "--run-prefix",
                    "branch_cont",
                    "--backend",
                    "pure",
                ]
            )
            self.assertEqual(rc2, 0)
            with gzip.open(out_dir / "branch_cont_step16.json.gz", "rt", encoding="utf-8") as fh:
                p16 = json.load(fh)
            self.assertEqual(p16["trainer_hparams"]["lr_decay_mode"], "cosine")
            self.assertEqual(p16["trainer_hparams"]["lr_schedule_start_step"], 12)
            self.assertEqual(p16["trainer_hparams"]["lr_schedule_decay_steps"], 4)
            self.assertAlmostEqual(p16["training_history"][-1]["lr"], 0.00008, places=9)


if __name__ == "__main__":
    unittest.main()
