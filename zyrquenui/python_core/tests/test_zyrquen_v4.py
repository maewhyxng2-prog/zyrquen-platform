"""End-to-End Real Unit & Integration Tests for ZYRQUEN V4."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent
_PYTHON_CORE = _TESTS_DIR.parent
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (_REPO_ROOT, _PYTHON_CORE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from v2.zyrquen_v2_trainer import CodingTask  # noqa: E402
from v4.core.ast_validator import ASTValidator  # noqa: E402
from v4.core.structural_state import StructuralStateTracker  # noqa: E402
from v4.core.syntax_decoder import ConstrainedSyntaxDecoder  # noqa: E402
from v4.data.curriculum_data import load_curriculum_bundle, verify_curriculum_isolation  # noqa: E402
from v4.engine.execution_feedback import ExecutionSandbox  # noqa: E402
from v4.engine.structural_replay import StructuralReplayBuffer  # noqa: E402
from v4.engine.zyrquen_v4_trainer import ZyrquenV4Trainer  # noqa: E402
from v4.models.native_transformer_v2 import StructuralNativeModelV4, migrate_v2_checkpoint  # noqa: E402
from v4.run_autonomous_v4 import run_autonomous_v4  # noqa: E402


class TestZyrquenV4(unittest.TestCase):
    def test_structural_state_and_constrained_decoder(self) -> None:
        tr = StructuralStateTracker()
        tr.feed_text("def foo(x):\n    return sum([x")
        snap = tr.snapshot()
        self.assertEqual(snap.bracket_stack, ("(", "["))
        self.assertEqual(tr.expected_closing_bracket(), "]")

        dec = ConstrainedSyntaxDecoder()
        logits = [0.0] * 258
        masked = dec.apply_syntax_mask(logits, tr, current_text=tr.text)
        # Unmatched ')' and '}' and EOS must be masked while '[' is open
        self.assertLess(masked[ord(")")], -1e6)
        self.assertLess(masked[ord("}")], -1e6)
        self.assertLess(masked[257], -1e6)
        # Matching ']' must remain unmasked
        self.assertEqual(masked[ord("]")], 0.0)

    def test_ast_validator_real_parsing(self) -> None:
        ok, meta_ok = ASTValidator.validate_code("def f(x):\n    return x + 1\n")
        self.assertTrue(ok)
        self.assertGreater(meta_ok["num_nodes"], 3)
        self.assertEqual(meta_ok["function_names"], ["f"])

        bad, meta_bad = ASTValidator.validate_code("def f(x):\n    return sum(\n")
        self.assertFalse(bad)
        self.assertEqual(meta_bad["error_type"], "SyntaxError")
        self.assertTrue(meta_bad["incomplete_eof"])

    def test_curriculum_strict_isolation(self) -> None:
        bundle = load_curriculum_bundle()
        res = verify_curriculum_isolation(bundle)
        self.assertTrue(res["passed"])
        self.assertEqual(res["leakage_count"], 0)
        self.assertGreaterEqual(res["train_counts"]["total_unique"], 30)
        self.assertGreaterEqual(res["unseen_test_count"], 5)

    def test_execution_sandbox_real_subprocess_and_timeout(self) -> None:
        res_pass = ExecutionSandbox.execute_code(
            "def mul2(x):\n    return x * 2\n",
            "assert mul2(4) == 8",
        )
        self.assertTrue(res_pass["success"])
        self.assertEqual(res_pass["error_type"], "passed")

        res_assert = ExecutionSandbox.execute_code(
            "def mul2(x):\n    return x + 2\n",
            "assert mul2(4) == 8",
        )
        self.assertFalse(res_assert["success"])
        self.assertEqual(res_assert["error_type"], "AssertionError")

        res_timeout = ExecutionSandbox.execute_code(
            "def spin():\n    while True:\n        pass\n",
            "spin()",
            timeout_sec=0.3,
        )
        self.assertFalse(res_timeout["success"])
        self.assertEqual(res_timeout["error_type"], "timeout")

    def test_structural_replay_pins_and_blocks_leakage(self) -> None:
        protected = [
            CodingTask(
                task_id="unseen_avg",
                prompt="def avg_or_zero(vals):\n    return ",
                reference_solution="def avg_or_zero(vals):\n    return sum(vals) / len(vals) if vals else 0.0\n",
                test_code="assert avg_or_zero([]) == 0.0",
                category="unseen",
            )
        ]
        buf = StructuralReplayBuffer(max_size=16, protected_tasks=protected)
        buf.pin_samples(["def add_nums(a, b):\n    return a + b\n"])
        for i in range(25):
            buf.push(f"def fn_{i}(x):\n    return x + {i}\n", priority=float(i))
        self.assertEqual(buf.pinned, ["def add_nums(a, b):\n    return a + b\n"])
        with self.assertRaises(ValueError):
            buf.push("def avg_or_zero(vals):\n    return sum(vals)/len(vals) if vals else 0.0\n")

    def test_v2_migration_trainer_resume_and_autonomous_cycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Create a tiny native V4 checkpoint, migrate it as V2->V4 proof if Step 6600 absent
            mv4 = StructuralNativeModelV4.create_native(
                backend="pure", d_model=12, n_heads=2, n_layers=1, d_ff=24, seed=7
            )
            tr = ZyrquenV4Trainer(mv4, lr=0.008, total_decay_steps=50, seed=7)
            tr.replay.pin_samples(["def add_nums(a, b):\n    return a + b\n"])
            eval_steps = []
            tr.train_steps(
                ["def add_nums(a, b):\n    return a + b\n"],
                steps=2,
                batch_size=1,
                eval_every=1,
                eval_callback=lambda step, loss: eval_steps.append((step, loss)),
            )
            self.assertEqual(len(eval_steps), 2)

            v2_like = root / "v2_src.json.gz"
            v2_path, v2_sha = tr.save_checkpoint(v2_like)
            v4_migrated = root / "v4_migrated.json.gz"
            mig = migrate_v2_checkpoint(
                v2_path, v4_migrated, expected_source_sha256=v2_sha, extend_context_to=256
            )
            self.assertTrue(mig["source_unchanged"])
            self.assertTrue(mig["weights_preserved"])
            self.assertFalse(mig["external_pretrained_weights"])
            self.assertTrue(Path(mig["migration_log_path"]).is_file())

            tr_resumed = ZyrquenV4Trainer.load_checkpoint(
                v4_migrated, expected_sha256=mig["target_sha256"], resume_optimizer=True
            )
            self.assertEqual(tr_resumed.global_step, 2)
            gen_txt, ast_meta = tr_resumed.model_v4.generate_structured(
                "def add_nums(a, b):\n    return ", max_new_tokens=16, use_constraints=True
            )
            self.assertTrue(gen_txt.startswith("def add_nums"))
            self.assertIn("valid", ast_meta)

            # End-to-end autonomous cycle run (pure backend in stdlib environment)
            backup_dir = root / "drive_backup"
            manifest = run_autonomous_v4(
                backend="pure",
                resume_v2=v2_path,
                expected_v2_sha256=v2_sha,
                cycles=2,
                steps_per_cycle=2,
                batch_size=1,
                out_dir=root / "v4_runs",
                drive_backup_dir=backup_dir,
                eval_max_tokens=16,
                seed=7,
            )
            self.assertTrue(Path(manifest["manifest_path"]).is_file())
            self.assertTrue(Path(manifest["drive_backup_path"]).is_dir())
            self.assertEqual(manifest["isolation_audit"]["leakage_count"], 0)
            self.assertIn(manifest["best_candidate"]["approval"]["status"], ("APPROVED", "REJECTED_BY_GATE"))


if __name__ == "__main__":
    unittest.main()
