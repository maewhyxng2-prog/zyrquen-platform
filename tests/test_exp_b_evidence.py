"""Unit tests for Exp B evidence/recovery helpers; no secrets or training required."""
import json
import tempfile
import unittest
from pathlib import Path

from python_core.exp_b_evidence import (
    EvidenceError,
    append_event,
    evaluate_candidate,
    snapshot_checkpoint,
    verify_recovery_manifest,
)


class ExpBEvidenceTests(unittest.TestCase):
    def test_snapshot_and_recovery_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "candidate.ckpt"
            source.write_bytes(b"checkpoint-bytes")
            result = snapshot_checkpoint(
                source,
                root / "recovery",
                run_id="unit-test-run",
                step=12,
                metrics={"train_loss": 0.4, "val_loss": 0.5, "test_loss": 0.6},
                config_sha256="a" * 64,
                dataset_sha256="b" * 64,
            )
            verified = verify_recovery_manifest(result["manifest_path"])
            self.assertTrue(verified["ok"])
            self.assertEqual(verified["checkpoint_sha256"], result["checkpoint_sha256"])
            with self.assertRaises(EvidenceError):
                snapshot_checkpoint(
                    source, root / "recovery", run_id="unit-test-run", step=12,
                    metrics={}, config_sha256="a" * 64, dataset_sha256="b" * 64,
                )

    def test_tampered_checkpoint_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "candidate.ckpt"
            source.write_bytes(b"original")
            result = snapshot_checkpoint(
                source, root / "recovery", run_id="tamper", step=1,
                metrics={}, config_sha256="a" * 64, dataset_sha256="b" * 64,
            )
            Path(result["checkpoint_path"]).write_bytes(b"tampered")
            with self.assertRaises(EvidenceError):
                verify_recovery_manifest(result["manifest_path"])

    def test_metrics_gate_requires_train_and_val_improvement(self):
        good = evaluate_candidate(
            before={"train_loss": 1.0, "val_loss": 1.2, "test_loss": 1.1},
            after={"train_loss": 0.8, "val_loss": 1.0, "test_loss": 1.15},
        )
        self.assertTrue(good["eligible_for_review"])
        bad = evaluate_candidate(
            before={"train_loss": 1.0, "val_loss": 1.2, "test_loss": 1.1},
            after={"train_loss": 0.8, "val_loss": 1.5, "test_loss": 1.1},
        )
        self.assertFalse(bad["eligible_for_review"])

    def test_event_log_is_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl"
            result = append_event(path, {"event": "step", "step": 10})
            self.assertGreater(result["bytes"], 0)
            row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(row["step"], 10)


if __name__ == "__main__":
    unittest.main()
