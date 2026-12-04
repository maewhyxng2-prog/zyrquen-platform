"""End-to-End Real Unit & Integration Tests for ZYRQUEN V5."""

from __future__ import annotations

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
from v4.engine.zyrquen_v4_trainer import ZyrquenV4Trainer  # noqa: E402
from v4.models.native_transformer_v2 import StructuralNativeModelV4  # noqa: E402
from v5.experience_replay import ExperienceReplayBuffer  # noqa: E402
from v5.reasoning_core import NativeReasoningCore, StructuralProgramGraph  # noqa: E402
from v5.run_autonomous_v5 import run_autonomous_v5  # noqa: E402
from v5.structural_curriculum import (  # noqa: E402
    AdaptiveCurriculumScheduler,
    load_v5_curriculum_bundle,
    verify_v5_isolation,
)
from v5.v5_trainer import ZyrquenV5Trainer  # noqa: E402


class TestZyrquenV5(unittest.TestCase):
    def test_structural_program_graph_and_problem_plan(self) -> None:
        code = (
            "def two_sum_indices(nums, target):\n"
            "    seen = {}\n"
            "    for idx, val in enumerate(nums):\n"
            "        if (target - val) in seen:\n"
            "            return (seen[target - val], idx)\n"
            "        seen[val] = idx\n"
            "    return None\n"
        )
        g = StructuralProgramGraph.from_code(code)
        self.assertTrue(g.valid_ast)
        self.assertIn("For", g.control_structures)
        self.assertIn("If", g.control_structures)
        self.assertIn("two_sum_indices", g.defined_symbols)
        self.assertIn("enumerate", g.referenced_symbols)
        self.assertGreaterEqual(g.max_depth, 4)

        plan = NativeReasoningCore.analyze_problem("def two_sum_indices(nums, target):\n    ")
        self.assertEqual(plan.function_name, "two_sum_indices")
        self.assertEqual(plan.parameters, ("nums", "target"))
        self.assertIn("sequence_input_handle_empty", plan.structural_cues)

    def test_v5_curriculum_isolation_and_adaptive_scheduler(self) -> None:
        bundle = load_v5_curriculum_bundle()
        audit = verify_v5_isolation(bundle)
        self.assertTrue(audit["passed"])
        self.assertEqual(audit["leakage_count"], 0)
        self.assertGreaterEqual(audit["train_counts"]["total_unique"], 40)
        self.assertGreaterEqual(audit["train_counts"]["train_exec_challenges"], 4)
        self.assertGreaterEqual(audit["unseen_test_count"], 6)

        sched = AdaptiveCurriculumScheduler(initial_tier=1, max_tier=4)
        step1 = sched.update(cycle=1, val_ast_rate=1.0, val_pass_rate=0.5, reg_pass_rate=1.0)
        self.assertEqual(step1["next_tier"], 2)
        step2 = sched.update(cycle=2, val_ast_rate=0.2, val_pass_rate=0.0, reg_pass_rate=0.0)
        self.assertEqual(step2["next_tier"], 1)

    def test_experience_replay_records_outcomes_and_blocks_ast_leak(self) -> None:
        protected = [
            CodingTask(
                task_id="unseen_avg",
                prompt="def avg_or_zero(vals):\n    return ",
                reference_solution="def avg_or_zero(vals):\n    return sum(vals) / len(vals) if vals else 0.0\n",
                test_code="assert avg_or_zero([]) == 0.0",
                category="unseen",
            )
        ]
        buf = ExperienceReplayBuffer(max_size=32, protected_tasks=protected)
        ok_rec = buf.record_execution_experience(
            generated_code="def add_nums(a, b):\n    return a + b\n",
            reference_code="def add_nums(a, b):\n    return a + b\n",
            execution_result={"success": True, "error_type": "passed"},
            family="arithmetic",
        )
        self.assertEqual(ok_rec["recorded"], "verified_self_success")
        self.assertEqual(buf.success_count, 1)

        fail_rec = buf.record_execution_experience(
            generated_code="def bad(x):\n    return x\n",
            reference_code="def good(x):\n    return x * 2\n",
            execution_result={"success": False, "error_type": "AssertionError"},
            family="math",
        )
        self.assertEqual(fail_rec["recorded"], "failure_remediation")
        self.assertEqual(buf.failure_count, 1)

        # Even renamed AST clone of protected task must be rejected
        with self.assertRaises(ValueError):
            buf.push("def renamed_avg(arr):\n    return sum(arr) / len(arr) if arr else 0.0\n")

    def test_v5_inherits_v4_and_runs_autonomous_cycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mv4 = StructuralNativeModelV4.create_native(
                backend="pure", d_model=12, n_heads=2, n_layers=1, d_ff=24, seed=11
            )
            tr_v4 = ZyrquenV4Trainer(mv4, lr=0.008, total_decay_steps=50, seed=11)
            tr_v4.train_steps(["def add_nums(a, b):\n    return a + b\n"], steps=2, batch_size=1)
            v4_ckpt, v4_sha = tr_v4.save_checkpoint(root / "v4_parent.json.gz")

            tr_v5, prov = ZyrquenV5Trainer.inherit_checkpoint(
                v4_ckpt, expected_source_sha256=v4_sha, extend_context_to=256
            )
            self.assertTrue(prov["source_unchanged"])
            self.assertTrue(prov["weights_preserved"])
            self.assertFalse(prov["model_size_expanded"])
            self.assertFalse(prov["external_pretrained_weights"])
            self.assertEqual(tr_v5.global_step, 2)

            manifest = run_autonomous_v5(
                backend="pure",
                inherit_checkpoint=v4_ckpt,
                expected_source_sha256=v4_sha,
                cycles=2,
                steps_per_cycle=2,
                batch_size=1,
                eval_max_tokens=16,
                repair_attempts=1,
                out_dir=root / "v5_runs",
                drive_backup_dir=root / "drive_backup",
                seed=11,
            )
            self.assertTrue(Path(manifest["manifest_path"]).is_file())
            self.assertTrue(Path(manifest["drive_backup_path"]).is_dir())
            self.assertEqual(manifest["isolation_audit"]["leakage_count"], 0)
            self.assertFalse(manifest["auto_promoted"])
            self.assertGreaterEqual(len(manifest["provenance_chain"]), 1)
            self.assertIn(manifest["best_candidate"]["approval"]["status"], ("APPROVED", "REJECTED_BY_GATE"))


if __name__ == "__main__":
    unittest.main()
