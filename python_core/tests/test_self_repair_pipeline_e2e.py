"""Tests for ZYRQUEN Ω∞ Self-Repair Mining, Dual-Backend CUDA/CPU Gate, Adapter, and Lifecycle Overview."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
PYTHON_CORE = REPO_ROOT / "python_core"
for p in (str(REPO_ROOT), str(PYTHON_CORE)):
    if p not in sys.path:
        sys.path.insert(0, p)

from intelligence_workflow import (  # noqa: E402
    get_self_repair_pipeline_overview,
    init_workflow_intelligence_schema,
    probe_self_repair_environment,
    record_self_repair_pipeline_run,
)
from native_neural import (  # noqa: E402
    probe_native_cuda_capability,
    resolve_native_training_backend,
    train_neural_model,
)
from tools.self_repair_training.native_training_adapter import execute_adapter_training  # noqa: E402
from tools.self_repair_training.omega_pack import (  # noqa: E402
    _is_test_file,
    _parse_test_counts,
    detect_python_paths,
    mine_repository,
    split_pairs,
    verify_commit_pair,
    write_dataset,
)
from zyrquen_core import init_db  # noqa: E402


def _init_git_repo(repo: Path) -> None:
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "test"], cwd=repo, check=True)


def _git_commit(repo: Path, msg: str) -> str:
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", msg], cwd=repo, check=True)
    out = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    return out


class SelfRepairPipelineTests(unittest.TestCase):
    def test_cuda_gate_refuses_silent_cpu_fallback(self) -> None:
        probe = probe_native_cuda_capability()
        if not probe["cuda_available"]:
            res_cuda = resolve_native_training_backend("pytorch_cuda")
            self.assertFalse(res_cuda["ok"])
            self.assertEqual(res_cuda["status"], "WAITING_FOR_CUDA")
            self.assertFalse(res_cuda["fallback_to_cpu"])

            res_auto = resolve_native_training_backend("auto", allow_cpu=False)
            self.assertFalse(res_auto["ok"])
            self.assertEqual(res_auto["status"], "WAITING_FOR_CUDA")
            self.assertFalse(res_auto["fallback_to_cpu"])

            tr = train_neural_model(
                ["def add(a, b): return a + b"] * 4,
                ["def mul(a, b): return a * b"] * 2,
                ["def sub(a, b): return a - b"] * 2,
                epochs=2,
                backend="pytorch_cuda",
                require_cuda=True,
                allow_cpu=False,
            )
            self.assertFalse(tr["ok"])
            self.assertEqual(tr["status"], "WAITING_FOR_CUDA")
            self.assertFalse(tr["fallback_to_cpu"])

        # Explicit pure_python / allow_cpu works cleanly
        res_cpu = resolve_native_training_backend("pure_python", allow_cpu=True)
        self.assertTrue(res_cpu["ok"])
        self.assertEqual(res_cpu["backend"], "pure_python")

    def test_cuda_probe_recognizes_mocked_gpu(self) -> None:
        fake_torch = mock.MagicMock()
        fake_torch.cuda.is_available.return_value = True
        fake_torch.cuda.device_count.return_value = 1
        fake_torch.cuda.get_device_name.return_value = "Tesla T4"
        fake_props = mock.MagicMock()
        fake_props.total_memory = 15 * 1024 * 1024 * 1024
        fake_torch.cuda.get_device_properties.return_value = fake_props
        fake_torch.version.cuda = "12.4"

        with mock.patch("native_neural.importlib.import_module", return_value=fake_torch):
            probe = probe_native_cuda_capability()
            self.assertTrue(probe["cuda_available"])
            self.assertEqual(probe["device_name"], "Tesla T4")
            resolved = resolve_native_training_backend("pytorch_cuda", require_cuda=True)
            self.assertTrue(resolved["ok"])
            self.assertEqual(resolved["backend"], "pytorch_cuda")

    def test_is_test_file_does_not_misclassify_library_testing_module(self) -> None:
        self.assertFalse(_is_test_file("src/click/testing.py"))
        self.assertFalse(_is_test_file("pkg/core/repair.py"))
        self.assertTrue(_is_test_file("tests/test_cli.py"))
        self.assertTrue(_is_test_file("tests/conftest.py"))
        self.assertTrue(_is_test_file("test_math.py"))
        self.assertTrue(_is_test_file("pkg/foo_test.py"))

    def test_parse_test_counts_unittest_and_pytest(self) -> None:
        uni_ok = _parse_test_counts("", "Ran 4 tests in 0.002s\n\nOK\n")
        self.assertEqual(uni_ok["tests_ran"], 4)
        self.assertEqual(uni_ok["passed"], 4)
        self.assertEqual(uni_ok["failed"], 0)

        py_fail = _parse_test_counts("2 failed, 3 passed in 0.25s", "")
        self.assertEqual(py_fail["tests_ran"], 5)
        self.assertEqual(py_fail["failed"], 2)
        self.assertEqual(py_fail["passed"], 3)

        py_empty = _parse_test_counts("collected 0 items\nno tests ran in 0.01s", "")
        self.assertEqual(py_empty["tests_ran"], 0)

    def test_mine_src_layout_with_pythonpath_filters_test_only_commits_and_keeps_tests(self) -> None:
        with tempfile.TemporaryDirectory(prefix="zyrquen_src_mine_") as td:
            repo = Path(td) / "sample_src_repo"
            repo.mkdir()
            _init_git_repo(repo)
            (repo / "src" / "mypkg").mkdir(parents=True)
            (repo / "tests").mkdir()

            (repo / "src" / "mypkg" / "__init__.py").write_text("from .ops import safe_div\n", encoding="utf-8")
            (repo / "src" / "mypkg" / "ops.py").write_text(
                "def safe_div(a, b):\n    return a / b\n",
                encoding="utf-8",
            )
            (repo / "tests" / "test_ops.py").write_text(
                "import unittest\n"
                "from mypkg.ops import safe_div\n\n"
                "class OpsTest(unittest.TestCase):\n"
                "    def test_zero_div(self):\n"
                "        self.assertEqual(safe_div(10, 0), 0)\n",
                encoding="utf-8",
            )
            _git_commit(repo, "initial buggy src commit")

            # Commit 2: test-only edit (must be filtered out from mining candidates)
            (repo / "tests" / "test_ops.py").write_text(
                "import unittest\n"
                "from mypkg.ops import safe_div\n\n"
                "class OpsTest(unittest.TestCase):\n"
                "    def test_zero_div(self):\n"
                "        self.assertEqual(safe_div(10, 0), 0)\n"
                "    def test_normal(self):\n"
                "        self.assertEqual(safe_div(10, 2), 5)\n",
                encoding="utf-8",
            )
            _git_commit(repo, "test only commit")

            # Commit 3: real fix in src/mypkg/ops.py
            (repo / "src" / "mypkg" / "ops.py").write_text(
                "def safe_div(a, b):\n    return 0 if b == 0 else a / b\n",
                encoding="utf-8",
            )
            _git_commit(repo, "fix zero division")

            paths = detect_python_paths(repo)
            self.assertTrue(any(p.endswith("/src") for p in paths))

            res = mine_repository(
                repo,
                test_command=f"{sys.executable} -m unittest discover -s tests -q",
                max_commits=10,
                timeout=30,
                isolate_venv=True,
                venv_dir=Path(td) / "repo_venv",
            )
            self.assertEqual(res["status"], "PASS")
            self.assertGreaterEqual(res["filtered_test_only_commits"], 1)
            self.assertEqual(len(res["verified_pairs"]), 1)
            pair = res["verified_pairs"][0]
            self.assertEqual(pair["changed_files"], ["src/mypkg/ops.py"])
            self.assertEqual(pair["verification"]["status"], "PASS")
            self.assertEqual(pair["verification"]["test_before_count"], 2)
            self.assertEqual(pair["verification"]["test_after_count"], 2)
            self.assertFalse(pair["verification"]["regression_detected"])

    def test_verification_contract_six_states_never_passes_unverified_or_failing(self) -> None:
        with tempfile.TemporaryDirectory(prefix="zyrquen_6state_") as td:
            repo = Path(td) / "repo"
            repo.mkdir()
            _init_git_repo(repo)
            (repo / "mod.py").write_text("def f():\n    return 1\n", encoding="utf-8")
            (repo / "test_mod.py").write_text(
                "import unittest\nfrom mod import f\n"
                "class T(unittest.TestCase):\n"
                "    def test_f(self):\n        self.assertEqual(f(), 2)\n",
                encoding="utf-8",
            )
            c1 = _git_commit(repo, "bug")
            (repo / "mod.py").write_text("def f():\n    return 999\n", encoding="utf-8")
            c2 = _git_commit(repo, "still broken")

            # TEST_AFTER > 0 but still failing -> must be FAIL, never PASS
            fail_res = verify_commit_pair(
                repo, c1, c2, f"{sys.executable} -m unittest discover -q", timeout=20
            )
            self.assertEqual(fail_res["status"], "FAIL")
            self.assertFalse(fail_res["verified"])
            self.assertEqual(fail_res["test_after_count"], 1)

            # 0 tests executed -> must be UNVERIFIED
            unv_res = verify_commit_pair(
                repo, c1, c2, f"{sys.executable} -m unittest -k does_not_exist_xyz", timeout=20
            )
            self.assertEqual(unv_res["status"], "UNVERIFIED")
            self.assertFalse(unv_res["verified"])
            self.assertEqual(unv_res["test_after_count"], 0)

            # Missing command -> BLOCKED
            blk_res = verify_commit_pair(repo, c1, c2, "", timeout=20)
            self.assertEqual(blk_res["status"], "BLOCKED")
            self.assertFalse(blk_res["verified"])

    def test_adapter_enforces_sha256_auth_and_explicit_cpu(self) -> None:
        with tempfile.TemporaryDirectory(prefix="zyrquen_adapter_") as td:
            ds_dir = Path(td) / "dataset"
            pairs = []
            for idx in range(18):
                pairs.append(
                    {
                        "pair_sha256": f"pair_{idx:02d}",
                        "repo": str(REPO_ROOT),
                        "parent_commit": f"p{idx:02d}",
                        "child_commit": f"c{idx:02d}",
                        "changed_files": [f"mod_{idx}.py"],
                        "diff": f"diff --git a/mod_{idx}.py b/mod_{idx}.py\n-return {idx}\n+return {idx + 1}\n",
                        "diff_sha256": f"dsha_{idx:02d}",
                    }
                )
            splits = split_pairs(pairs)
            # Ensure both train and unseen have items regardless of hash buckets
            if not splits["unseen"]:
                splits["unseen"].append(splits["train"].pop())
            manifest = write_dataset(splits, ds_dir, [{"repo": "sample", "commits_seen": 20, "candidate_commits": 18, "filtered_test_only_commits": 2, "test_before_total": 18, "test_after_total": 18, "verified_pairs": len(pairs)}])
            mpath = ds_dir / "manifest.json"

            valid_env = {
                "ZYRQUEN_PR_MERGED": "true",
                "ZYRQUEN_ADMIN_APPROVED": "true",
                "ZYRQUEN_TRAINING_TICKET": "ticket-secret-value-123",
            }

            # Missing auth -> BLOCKED
            blocked_auth = execute_adapter_training(
                manifest_path=mpath,
                requested_context=256,
                allow_cpu=True,
                dry_run=True,
                record_db=False,
                env={"ZYRQUEN_PR_MERGED": "false"},
            )
            self.assertEqual(blocked_auth["status"], "BLOCKED")
            self.assertEqual(blocked_auth["reason"], "TIER2_AUTHORIZATION_FAILED")

            # GPU default when CUDA unavailable -> WAITING_FOR_CUDA (never falls back to CPU)
            if not probe_native_cuda_capability()["cuda_available"]:
                gpu_gate = execute_adapter_training(
                    manifest_path=mpath,
                    requested_context=256,
                    allow_cpu=False,
                    dry_run=True,
                    record_db=False,
                    env=valid_env,
                )
                self.assertEqual(gpu_gate["status"], "WAITING_FOR_CUDA")
                self.assertFalse(gpu_gate["fallback_to_cpu"])

            # Explicit --cpu dry run -> READY and raw ticket never leaked in JSON summary
            cpu_dry = execute_adapter_training(
                manifest_path=mpath,
                requested_context=256,
                allow_cpu=True,
                dry_run=True,
                record_db=False,
                env=valid_env,
            )
            self.assertEqual(cpu_dry["status"], "READY")
            self.assertNotIn("ticket-secret-value-123", json.dumps(cpu_dry))

            # Tamper split file -> BLOCKED
            orig_train = (ds_dir / "train.jsonl").read_text(encoding="utf-8")
            (ds_dir / "train.jsonl").write_text(orig_train + "\n# tampered\n", encoding="utf-8")
            tampered_split = execute_adapter_training(
                manifest_path=mpath,
                requested_context=256,
                allow_cpu=True,
                dry_run=True,
                record_db=False,
                env=valid_env,
            )
            self.assertEqual(tampered_split["status"], "BLOCKED")
            self.assertEqual(tampered_split["reason"], "SPLIT_SHA256_MISMATCH")

            # Restore split, tamper manifest_sha256 -> BLOCKED
            (ds_dir / "train.jsonl").write_text(orig_train, encoding="utf-8")
            bad_manifest = dict(manifest, manifest_sha256="0" * 64)
            mpath.write_text(json.dumps(bad_manifest), encoding="utf-8")
            tampered_manifest = execute_adapter_training(
                manifest_path=mpath,
                requested_context=256,
                allow_cpu=True,
                dry_run=True,
                record_db=False,
                env=valid_env,
            )
            self.assertEqual(tampered_manifest["status"], "BLOCKED")
            self.assertEqual(tampered_manifest["reason"], "MANIFEST_SHA256_MISMATCH")

    def test_workflow_overview_redacts_secrets_and_partitions_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory(prefix="zyrquen_wf_sr_") as td:
            prev_data = os.environ.get("ZYRQUEN_DATA_DIR")
            prev_ticket = os.environ.get("ZYRQUEN_TRAINING_TICKET")
            os.environ["ZYRQUEN_DATA_DIR"] = td
            os.environ["ZYRQUEN_TRAINING_TICKET"] = "super-secret-ticket-999"
            try:
                db_path = Path(td) / "zyrquen.db"
                conn = sqlite3.connect(db_path)
                conn.row_factory = sqlite3.Row
                # Create baseline audit_logs/checkpoints/datasets/evaluations schema via zyrquen_core
                with mock.patch("zyrquen_core.DB_PATH", db_path), mock.patch("zyrquen_core.DATA_DIR", Path(td)):
                    init_db()
                init_workflow_intelligence_schema(conn)

                rec = record_self_repair_pipeline_run(
                    conn,
                    {
                        "repo_path": ".",
                        "repo_name": "zyrquen-platform",
                        "lifecycle_stage": "TRAINING",
                        "commits_seen": 12,
                        "candidate_commits": 4,
                        "filtered_test_only_commits": 2,
                        "test_before_count": 6,
                        "test_after_count": 6,
                        "verified_pairs_count": 1,
                        "verification_status": "PASS",
                        "backend": "pure_python",
                        "manifest_sha256": "abc123",
                        "security": {"ticket": "super-secret-ticket-999"},
                    },
                )
                self.assertTrue(rec["ok"])

                probe_res = probe_self_repair_environment(
                    conn,
                    {"user_id": "adm-1", "actor_email": "admin@zyrquen.local", "target_path": "python_core"},
                )
                self.assertTrue(probe_res["ok"])

                ov_member = get_self_repair_pipeline_overview(conn, is_admin=False)
                self.assertTrue(ov_member["ok"])
                self.assertTrue(ov_member["audit_lifecycle"]["restricted_to_admin"])
                self.assertNotIn("super-secret-ticket-999", json.dumps(ov_member))

                ov_admin = get_self_repair_pipeline_overview(conn, lifecycle="TRAINING", is_admin=True)
                self.assertFalse(ov_admin["audit_lifecycle"]["restricted_to_admin"])
                self.assertEqual(len(ov_admin["runs"]), 1)
                self.assertGreaterEqual(ov_admin["audit_lifecycle"]["counts"]["TRAINING"], 1)
                self.assertGreaterEqual(ov_admin["audit_lifecycle"]["counts"]["EVALUATION"], 1)
                self.assertNotIn("super-secret-ticket-999", json.dumps(ov_admin))
                conn.close()
            finally:
                if prev_data is None:
                    os.environ.pop("ZYRQUEN_DATA_DIR", None)
                else:
                    os.environ["ZYRQUEN_DATA_DIR"] = prev_data
                if prev_ticket is None:
                    os.environ.pop("ZYRQUEN_TRAINING_TICKET", None)
                else:
                    os.environ["ZYRQUEN_TRAINING_TICKET"] = prev_ticket


if __name__ == "__main__":
    unittest.main()
