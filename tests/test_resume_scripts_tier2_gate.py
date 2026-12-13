"""Tier-2 gate on tools/resume_v2_lab.py and tools/resume_training.py: no valid ticket -> no training."""
from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "python_core"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from tools import resume_training as rt  # noqa: E402
from tools.resume_v2_lab import main as lab_main, sha256_file  # noqa: E402
from training_gate import SECRET_ENV, training_scope  # noqa: E402

_s = importlib.util.spec_from_file_location("_t2s", ROOT / "python_core" / "tests" / "tier2_test_support.py")
_t2 = importlib.util.module_from_spec(_s)
_s.loader.exec_module(_t2)
_s2 = importlib.util.spec_from_file_location("_lrrng", ROOT / "tests" / "test_resume_v2_lab_lr_rng.py")
_lr = importlib.util.module_from_spec(_s2)
_s2.loader.exec_module(_lr)


class LabGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "ckpts"
        self.out.mkdir()
        self.ckpt, self.ckpt_sha = _lr._make_tiny_checkpoint(self.out, "tiny_base_step12.json.gz", step_count=12)
        self.data = Path(self.tmp.name) / "train.jsonl"
        self.data.write_text("".join(json.dumps({"text": f"gate sample {i} text"}) + "\n" for i in range(6)),
                             encoding="utf-8")
        self.data_sha = sha256_file(self.data)
        self.bench = _t2.TicketBench(Path(self.tmp.name))
        self.env = mock.patch.dict(os.environ, {SECRET_ENV: _t2.TEST_SECRET})
        self.env.start()
        self.addCleanup(self.env.stop)

    def run_lab(self, aid=None, prefix="gated"):
        argv = ["--out-dir", str(self.out), "--checkpoint", str(self.ckpt), "--train-file", str(self.data),
                "--target-step", "15", "--chunk-steps", "3", "--run-prefix", prefix, "--backend", "pure"]
        if aid:
            argv += ["--approval-id", aid, "--approval-db", str(self.bench.db)]
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = lab_main(argv)
        return rc, buf.getvalue()

    def assert_blocked(self, aid=None):
        rc, out = self.run_lab(aid)
        self.assertEqual(rc, 2, out[-300:])
        self.assertIn("BLOCKED", out)
        self.assertEqual([p.name for p in self.out.glob("gated_step*.json.gz")], [])

    def scope(self, data=None, ckpt=None):
        return training_scope(data or self.data_sha, ckpt or self.ckpt_sha)

    def test_no_ticket(self):
        self.assert_blocked(None)

    def test_pending_forged_and_wrong_scopes(self):
        self.assert_blocked(self.bench.issue(self.scope(), approve=False))
        forged = self.bench.issue(self.scope())
        self.bench.sql("UPDATE workflow_approvals SET signature_hmac=? WHERE id=?", "0" * 64, forged)
        self.assert_blocked(forged)
        for scope in (self.scope(data="0" * 64), self.scope(ckpt="0" * 64), training_scope(self.data_sha),
                      "training.execute:*", "*"):
            self.assert_blocked(self.bench.issue(scope))

    def test_no_secret(self):
        aid = self.bench.issue(self.scope())
        with mock.patch.dict(os.environ, {SECRET_ENV: ""}):
            self.assert_blocked(aid)

    def test_expired(self):
        aid = self.bench.issue(self.scope())
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        self.bench.sql("UPDATE workflow_approvals SET expires_at=? WHERE id=?", past, aid)
        self.assert_blocked(aid)

    def test_valid_then_replay_blocked_and_base_checkpoint_untouched(self):
        aid = self.bench.issue(self.scope())
        rc, out = self.run_lab(aid)
        self.assertEqual(rc, 0, out[-400:])
        self.assertTrue((self.out / "gated_step15.json.gz").is_file())
        self.assertEqual(sha256_file(self.ckpt), self.ckpt_sha)
        rc2, out2 = self.run_lab(aid, prefix="replay")
        self.assertEqual(rc2, 2)
        self.assertEqual([p.name for p in self.out.glob("replay_step*.json.gz")], [])

    def test_verify_only_needs_no_ticket(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = lab_main(["--out-dir", str(self.out), "--checkpoint", str(self.ckpt), "--backend", "pure",
                           "--verify-only"])
        self.assertEqual(rc, 0)


class ResumeTrainingGateTests(unittest.TestCase):
    """resume_training.main(): gate sits before load_texts/train_steps; heavy restore is mocked."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        self.data = self.d / "train.jsonl"
        self.data.write_text(json.dumps({"text": "gate sample text"}) + "\n", encoding="utf-8")
        self.bench = _t2.TicketBench(self.d)
        self.ckpt_sha = "ab" * 32

    def run_main(self, extra):
        trainer = mock.MagicMock()
        trainer.global_step = 0
        env_info = {"backend": "pure", "resolved_torch_device": None, "gpu_masked_by_env": False,
                    "nvidia_smi_without_cuda_torch": False, "detection_source": "t", "device": "cpu",
                    "device_name": None, "precision_mode": "p", "cuda_initialized": False,
                    "xla_initialized": False}
        restored = {"trainer": trainer, "tokenizer": mock.MagicMock(), "sha256": self.ckpt_sha,
                    "checkpoint_path": self.d / "c.json.gz", "global_step": 0, "backend": "pure",
                    "device": "cpu", "precision_mode": "p", "optimizer_restored": True,
                    "replay_buffer_len": 0, "has_anchor_params": True, "has_importance_diag": True}
        argv = ["--out-dir", str(self.d), "--step", "0", "--target-step", "3", "--train-file", str(self.data),
                "--backend", "pure", *extra]
        with mock.patch.object(rt, "detect_runtime_accelerator", return_value={
                "python_version": "x", "torch_version": None, "accelerator": None, "device_count": 0,
                "backend_detail": "x", "tpu_address": None}), \
                mock.patch.object(rt, "configure_training_environment", return_value=env_info), \
                mock.patch.object(rt, "resume_from_checkpoint", return_value=restored), \
                mock.patch.object(rt, "load_texts", return_value=["a"]) as lt, \
                mock.patch.dict(os.environ, {SECRET_ENV: _t2.TEST_SECRET}), redirect_stdout(io.StringIO()):
            try:
                rc = rt.main(argv)
            except Exception:  # noqa: BLE001 - past the gate the mocked trainer may fail; only the gate matters
                rc = "past-gate"
        return rc, lt, trainer

    def test_no_ticket_blocks_before_data_load_and_training(self):
        rc, lt, trainer = self.run_main([])
        self.assertEqual(rc, 2)
        lt.assert_not_called()
        trainer.train_steps.assert_not_called()

    def test_wrong_scope_blocks(self):
        aid = self.bench.issue(training_scope("0" * 64, self.ckpt_sha))
        rc, lt, _ = self.run_main(["--approval-id", aid, "--approval-db", str(self.bench.db)])
        self.assertEqual(rc, 2)
        lt.assert_not_called()

    def test_valid_ticket_passes_gate_once(self):
        aid = self.bench.issue(training_scope(sha256_file(self.data), self.ckpt_sha))
        extra = ["--approval-id", aid, "--approval-db", str(self.bench.db)]
        rc, lt, _ = self.run_main(extra)
        self.assertNotEqual(rc, 2)
        lt.assert_called()
        rc2, lt2, _ = self.run_main(extra)  # replay
        self.assertEqual(rc2, 2)
        lt2.assert_not_called()


if __name__ == "__main__":
    unittest.main()
