"""CPU-side unittest suite verifying all 10 M5.2 training toolkit scripts."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
CONFIGS_DIR = Path(__file__).resolve().parents[1] / "configs"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import benchmark
import checkpoint_manager
import dataset_builder
import dataset_deduplicator
import dataset_splitter
import dataset_validator
import evaluation_runner
import evidence_manager
import replay_builder
import training_runner


def _make_record(
    task_id: str,
    *,
    group_id: str | None = None,
    task_type: str = "python_bug_repair",
    prompt: str | None = None,
    target: str | None = None,
    source: str = "unit_test_fixture",
    is_replay_candidate: bool = False,
) -> dict:
    return dataset_builder.build_example(
        task_id=task_id,
        group_id=group_id or f"grp_{task_id}",
        task_type=task_type,
        prompt=prompt or f"Fix bug in function_{task_id} handling input edge case for {task_id}.",
        target=target or f"```python\ndef function_{task_id}(val: int) -> int:\n    return max(0, val)\n```",
        source=source,
        verification_status="VERIFIED",
        verification_evidence=f"unit:verified_{task_id}",
        tags=[task_type],
        is_replay_candidate=is_replay_candidate,
    )


class TestEvidenceManager(unittest.TestCase):
    def test_runtime_probe_and_atomic_json(self) -> None:
        info = evidence_manager.detect_runtime()
        self.assertIn("python_version", info)
        self.assertIn("packages", info)
        self.assertIn("cuda_available", info)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root / "probe.json"
            receipt = evidence_manager.write_and_verify_json(target, info)
            self.assertTrue(receipt["read_back_verified"])
            self.assertEqual(receipt["sha256"], evidence_manager.sha256_file(target))

            manifest = root / "SHA256SUMS.txt"
            evidence_manager.write_sha256_manifest(manifest, [target], base_dir=root)
            ok = evidence_manager.verify_sha256_manifest(manifest, root)
            self.assertEqual(ok["status"], "PASS")
            self.assertEqual(ok["verified"], 1)

            # Tamper detection
            target.write_text('{"tampered": true}\n', encoding="utf-8")
            bad = evidence_manager.verify_sha256_manifest(manifest, root)
            self.assertEqual(bad["status"], "FAILED")
            self.assertTrue(any("HASH_MISMATCH" in e for e in bad["errors"]))

            # Path escape detection
            manifest.write_text(f"{'0' * 64}  ../outside.txt\n", encoding="utf-8")
            esc = evidence_manager.verify_sha256_manifest(manifest, root)
            self.assertEqual(esc["status"], "FAILED")
            self.assertTrue(any("PATH_ESCAPE" in e for e in esc["errors"]))

    def test_invalid_status_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                evidence_manager.record_evidence_bundle(Path(td), "r1", "FAKE_OK", {})


class TestDatasetPipeline(unittest.TestCase):
    def test_builder_rejects_forbidden_and_unverified(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "ds.jsonl"
            manifest = Path(td) / "manifest.json"
            raw = [
                {
                    "task_id": "t1",
                    "group_id": "g1",
                    "task_type": "python_code_gen",
                    "prompt": "Write add(a, b)",
                    "target": "```python\ndef add(a, b):\n    return a + b\n```",
                    "source": "curated_repo_fix",
                    "verification_status": "VERIFIED",
                    "verification_evidence": "pytest:pass_1",
                },
                {
                    "task_id": "t2",
                    "group_id": "g2",
                    "task_type": "python_code_gen",
                    "prompt": "Chunk",
                    "target": "x = 1",
                    "source": "random_repo_chunk",
                    "verification_status": "VERIFIED",
                    "verification_evidence": "pytest:pass_2",
                },
                {
                    "task_id": "t3",
                    "group_id": "g3",
                    "task_type": "python_code_gen",
                    "prompt": "Model output",
                    "target": "y = 2",
                    "source": "unverified_model_output",
                    "verification_status": "VERIFIED",
                    "verification_evidence": "none",
                },
                {
                    "task_id": "t4",
                    "group_id": "g4",
                    "task_type": "python_code_gen",
                    "prompt": "Unverified",
                    "target": "z = 3",
                    "source": "curated_repo_fix",
                    "verification_status": "PENDING",
                    "verification_evidence": "none",
                },
            ]
            report = dataset_builder.build_dataset_from_records(raw, out, manifest)
            self.assertEqual(report["accepted_count"], 1)
            self.assertEqual(report["rejected_count"], 3)
            self.assertTrue(manifest.is_file())

    def test_validator_catches_syntax_secret_and_hash_tamper(self) -> None:
        good = _make_record("v1")
        self.assertEqual(dataset_validator.validate_record(good), [])

        bad_syntax = _make_record(
            "v2",
            target="```python\ndef broken(:\n    pass\n```",
        )
        self.assertTrue(any("PYTHON_SYNTAX_ERROR" in e for e in dataset_validator.validate_record(bad_syntax)))

        secret_aws = "AKIA" + "IOSFODNN7EXAMPLE"
        bad_secret = _make_record("v3", prompt=f"Use key {secret_aws} in helper")
        self.assertTrue(any("SECRET_DETECTED:AWS_KEY" in e for e in dataset_validator.validate_record(bad_secret)))

        bad_hash = dict(good)
        bad_hash["content_sha256"] = "f" * 64
        self.assertIn("CONTENT_SHA256_MISMATCH", dataset_validator.validate_record(bad_hash))

    def test_deduplicator_exact_structural_and_semantic(self) -> None:
        r1 = _make_record(
            "d1",
            prompt="Fix parser handling empty list input gracefully in module alpha",
            target="```python\ndef parse(items):\n    return [] if not items else items\n```",
        )
        # Exact duplicate with different task_id
        r2 = dict(r1, task_id="d2")
        # Structural duplicate (comment + whitespace change)
        r3 = _make_record(
            "d3",
            prompt="Fix parser handling   empty list input gracefully in module alpha",
            target="```python\ndef parse(items):  # comment\n    return [] if not items else items\n```",
        )
        # Semantic near-duplicate
        r4 = _make_record(
            "d4",
            prompt="Fix parser handling empty list input gracefully in module alpha now",
            target="```python\ndef parse(items):\n    return [] if not items else items\n```",
        )
        # Completely distinct task
        r5 = _make_record(
            "d5",
            task_type="tool_use_planning",
            prompt="Plan multi-step database backup check and rollback procedure",
            target="Step 1: verify connection. Step 2: run dry-run export. Step 3: verify SHA-256.",
        )

        kept, dropped = dataset_deduplicator.deduplicate_records([r1, r2, r3, r4, r5], semantic_threshold=0.75)
        kept_ids = [r["task_id"] for r in kept]
        self.assertEqual(kept_ids, ["d1", "d5"])
        reasons = [d["reason"] for d in dropped]
        self.assertIn("EXACT_DUPLICATE", reasons)
        self.assertIn("STRUCTURAL_DUPLICATE", reasons)
        self.assertTrue(any(r.startswith("SEMANTIC_DUPLICATE:") for r in reasons))

    def test_splitter_grouped_and_leakage_detection(self) -> None:
        records = [
            _make_record(f"s{i}", group_id=f"grp_{i // 2}", task_type=dataset_builder.ALLOWED_TASK_TYPES[i % 6])
            for i in range(24)
        ]
        splits = dataset_splitter.split_records(records, seed=123)
        self.assertEqual(sum(len(v) for v in splits.values()), 24)
        self.assertEqual(dataset_splitter.detect_split_leakage(splits), [])

        # Confirm determinism
        splits_again = dataset_splitter.split_records(records, seed=123)
        for name in dataset_splitter.SPLIT_NAMES:
            self.assertEqual([r["task_id"] for r in splits[name]], [r["task_id"] for r in splits_again[name]])

        # Confirm leakage detection catches cross-split leak
        leaked = {k: list(v) for k, v in splits.items()}
        leaked["unseen_test"].append(leaked["train"][0])
        errors = dataset_splitter.detect_split_leakage(leaked)
        self.assertTrue(any("TASK_ID_LEAK" in e for e in errors))

    def test_replay_builder_stratified_and_leak_guard(self) -> None:
        pool = [
            _make_record(
                f"rp_{i}",
                task_type=dataset_builder.ALLOWED_TASK_TYPES[i % 6],
                is_replay_candidate=(i % 3 == 0),
            )
            for i in range(18)
        ]
        val = [_make_record("val_1", task_type="python_bug_repair")]
        unseen = [_make_record("unseen_1", task_type="tool_use_planning")]

        selected, stats = replay_builder.build_replay_records(
            pool,
            max_samples=6,
            seed=7,
            validation_records=val,
            unseen_records=unseen,
        )
        self.assertEqual(stats["status"], "PASS")
        self.assertEqual(len(selected), 6)
        self.assertEqual(len(stats["counts_by_task_type"]), 6)

        # Inject a leaking item into pool and verify FAILED status
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cand_p = td_path / "cand.jsonl"
            val_p = td_path / "val.jsonl"
            out_p = td_path / "replay.jsonl"
            cand_p.write_text(json.dumps(val[0]) + "\n", encoding="utf-8")
            val_p.write_text(json.dumps(val[0]) + "\n", encoding="utf-8")
            res = replay_builder.build_replay_file([cand_p], out_p, max_samples=5, validation_path=val_p)
            self.assertEqual(res["status"], "FAILED")
            self.assertFalse(out_p.exists())


class TestCheckpointAndRunner(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg_85m = json.loads((CONFIGS_DIR / "native_85m.json").read_text(encoding="utf-8"))
        self.cfg_1b = json.loads((CONFIGS_DIR / "native_1b_target.json").read_text(encoding="utf-8"))

    def test_checkpoint_safety_compatibility_lkg_and_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "ckpts"
            res = checkpoint_manager.save_checkpoint(
                root,
                "step_001",
                config=self.cfg_85m,
                step=10,
                weights_bytes=b"weights-v1-step-10",
                optimizer_state={"lr": 2e-4},
                scheduler_state={"step": 10},
            )
            self.assertEqual(res["status"], "PASS")
            self.assertEqual(res["metadata"]["format"], "safe_json_raw_bytes_no_pickle")

            # Reject 85M checkpoint against 1B config
            mismatch = checkpoint_manager.verify_checkpoint(root / "step_001", expected_config=self.cfg_1b)
            self.assertEqual(mismatch["status"], "FAILED")
            self.assertTrue(any("COMPATIBILITY_FAMILY_MISMATCH" in e for e in mismatch["errors"]))

            # Promote to LKG once; refuse overwriting afterwards
            lkg = checkpoint_manager.promote_to_last_known_good(root, "step_001", expected_config=self.cfg_85m)
            self.assertEqual(lkg["status"], "PASS")
            self.assertTrue(lkg["is_last_known_good"])
            with self.assertRaises(FileExistsError):
                checkpoint_manager.promote_to_last_known_good(root, "step_001", expected_config=self.cfg_85m)
            with self.assertRaises(FileExistsError):
                checkpoint_manager.save_checkpoint(
                    root,
                    "step_002",
                    config=self.cfg_85m,
                    step=20,
                    weights_bytes=b"overwrite-attempt",
                    is_last_known_good=True,
                )

            # Create newer corrupted checkpoint and leftover staging dir
            checkpoint_manager.save_checkpoint(
                root,
                "step_003_corrupt",
                config=self.cfg_85m,
                step=30,
                weights_bytes=b"original",
            )
            (root / "step_003_corrupt" / "weights.bin").write_bytes(b"corrupted")
            staging_dir = root / ".staging.crash.xyz"
            staging_dir.mkdir(parents=True)

            rec = checkpoint_manager.recover_interrupted_run(root, expected_config=self.cfg_85m)
            self.assertEqual(rec["status"], "PASS")
            self.assertEqual(rec["selected"]["step"], 10)
            self.assertFalse(staging_dir.exists())
            self.assertEqual(len(rec["rejected"]), 1)

    def test_training_runner_blocked_gate_and_contract_resume(self) -> None:
        cfg_path = CONFIGS_DIR / "native_85m.json"
        # Real readiness on current CPU-only container must be BLOCKED honestly
        readiness = training_runner.check_training_readiness(cfg_path)
        self.assertEqual(readiness["status"], "BLOCKED")
        self.assertFalse(readiness["gpu_training_executed"])
        self.assertIn("MISSING_PACKAGE:torch", readiness["blockers"])
        self.assertIn("GPU_CUDA_UNAVAILABLE", readiness["blockers"])

        # Precision gating
        self.assertEqual(
            training_runner.resolve_precision("bf16", {"cuda_available": False, "bf16_supported": False}),
            "blocked:bf16_not_supported",
        )
        self.assertEqual(
            training_runner.resolve_precision("auto", {"cuda_available": True, "bf16_supported": True}),
            "bf16",
        )

        # Contract dry-run + resume step continuity (no fake training loss)
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            ds = td_path / "train.jsonl"
            ds.write_text(json.dumps(_make_record("tr1")) + "\n", encoding="utf-8")
            out_dir = td_path / "run"

            first = training_runner.run_cpu_contract_dry_run(cfg_path, dataset_path=ds, output_dir=out_dir, steps=2)
            self.assertEqual(first["status"], "PREPARED")
            self.assertFalse(first["is_real_training"])
            self.assertEqual(first["final_step"], 2)

            resumed_from = Path(first["checkpoint"]["checkpoint_dir"])
            second = training_runner.run_cpu_contract_dry_run(
                cfg_path,
                dataset_path=ds,
                output_dir=out_dir,
                steps=2,
                resume_checkpoint=resumed_from,
            )
            self.assertEqual(second["status"], "PREPARED")
            self.assertEqual(second["resumed_from_step"], 2)
            self.assertEqual(second["final_step"], 4)

            events = [json.loads(ln) for ln in (out_dir / "contract_events.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([e["step"] for e in events], [1, 2, 3, 4])
            self.assertTrue(all(e["train_loss"] is None and not e["is_real_training"] for e in events))

            # Reject incompatible 1B resume from 85M contract checkpoint
            blocked_resume = training_runner.run_cpu_contract_dry_run(
                CONFIGS_DIR / "native_1b_target.json",
                dataset_path=ds,
                output_dir=out_dir,
                steps=1,
                resume_checkpoint=resumed_from,
            )
            self.assertEqual(blocked_resume["status"], "BLOCKED")


class TestEvaluationAndBenchmark(unittest.TestCase):
    def test_evaluation_nine_metrics_regression_and_loss_only_rejection(self) -> None:
        baseline = [
            {
                "task_id": "e1",
                "task_type": "python_bug_repair",
                "split": "replay",
                "expected_target": "```python\ndef f(x):\n    return x + 1\n```",
                "predicted_target": "```python\ndef f(x):\n    return x + 1\n```",
            },
            {
                "task_id": "e2",
                "task_type": "tool_use_planning",
                "split": "unseen_test",
                "expected_target": "plan_ok",
                "predicted_target": "plan_wrong",
            },
        ]
        candidate_improved = [
            {
                "task_id": "e1",
                "task_type": "python_bug_repair",
                "split": "replay",
                "expected_target": "```python\ndef f(x):\n    return x + 1\n```",
                "predicted_target": "```python\ndef f(x):\n    return x+1\n```",
                "tests_passed": 3,
                "tests_total": 3,
                "planning_score": 0.9,
                "expected_tools": ["read", "edit", "test"],
                "predicted_tools": ["read", "edit", "test"],
                "expected_verification_pass": True,
                "predicted_verification_pass": True,
            },
            {
                "task_id": "e2",
                "task_type": "tool_use_planning",
                "split": "unseen_test",
                "expected_target": "plan_ok",
                "predicted_target": "plan_ok",
                "tests_passed": 2,
                "tests_total": 2,
                "planning_score": 0.8,
                "expected_tools": ["plan", "verify"],
                "predicted_tools": ["plan", "verify"],
                "expected_verification_pass": False,
                "predicted_verification_pass": False,
            },
        ]
        report = evaluation_runner.evaluate_predictions(candidate_improved, baseline_records=baseline)
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["safe_ast_only"])
        self.assertEqual(report["baseline_comparison"]["status"], "IMPROVED")
        expected_metric_keys = {
            "exact_task_success_rate",
            "python_repair_correctness_rate",
            "test_pass_rate",
            "regression_rate",
            "planning_quality_score",
            "tool_use_correctness_rate",
            "verification_accuracy",
            "replay_retention_rate",
            "unseen_generalization_rate",
        }
        self.assertEqual(set(report["metrics"].keys()), expected_metric_keys)
        self.assertEqual(report["metrics"]["regression_rate"], 0.0)
        self.assertEqual(report["metrics"]["unseen_generalization_rate"], 1.0)

        # Loss alone must be refused
        loss_only = evaluation_runner.validate_improvement_claim(training_loss_delta=-0.42, eval_report=None)
        self.assertFalse(loss_only["accepted"])
        self.assertEqual(loss_only["reason"], "LOSS_ALONE_CANNOT_PROVE_IMPROVEMENT")

        accepted = evaluation_runner.validate_improvement_claim(training_loss_delta=-0.42, eval_report=report)
        self.assertTrue(accepted["accepted"])

        # Candidate regressing e1 must be flagged REGRESSED
        candidate_regressed = [dict(candidate_improved[0], predicted_target="def f(x): return 0"), candidate_improved[1]]
        reg_report = evaluation_runner.evaluate_predictions(candidate_regressed, baseline_records=baseline)
        self.assertEqual(reg_report["baseline_comparison"]["status"], "REGRESSED")
        self.assertEqual(reg_report["metrics"]["regression_rate"], 1.0)
        refused = evaluation_runner.validate_improvement_claim(training_loss_delta=-0.9, eval_report=reg_report)
        self.assertFalse(refused["accepted"])

    def test_cpu_benchmark_honest_gpu_status(self) -> None:
        result = benchmark.run_cpu_benchmark(record_count=24)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["benchmark_fixture"], "synthetic_cpu_only")
        for stage in (
            "sha256_hashing",
            "dataset_builder",
            "dataset_validator",
            "dataset_deduplicator",
            "dataset_splitter",
            "replay_builder",
            "checkpoint_manager",
        ):
            self.assertIn(stage, result["stages"])
        if not result["runtime"]["cuda_available"]:
            self.assertEqual(result["gpu_benchmark_status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
