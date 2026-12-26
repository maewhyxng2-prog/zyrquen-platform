"""Unit & integration tests for zyrquen_autonomous_miner v8 (stdlib unittest)."""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from zyrquen_autonomous_miner import (  # noqa: E402
    MinerQueueStore,
    build_hardened_docker_argv,
    build_repair_task,
    check_docker_sandbox,
    check_sandbox_with_fallback,
    deduplicate_tasks,
    extract_target_functions,
    redact_secrets,
    split_tasks_no_leakage,
    upload_manifest_to_drive,
    validate_image_ref,
)
from zyrquen_autonomous_miner.engine import run_autonomous_mining  # noqa: E402

PINNED_IMG = "python@sha256:" + ("a" * 64)


class TestAutonomousMinerV8(unittest.TestCase):
    def test_validate_image_ref_requires_digest(self) -> None:
        ok, reason = validate_image_ref("python:3.12-slim", require_digest=True)
        self.assertFalse(ok)
        self.assertEqual(reason, "image_digest_required")

        ok2, _ = validate_image_ref(PINNED_IMG, require_digest=True)
        self.assertTrue(ok2)

        ok3, reason3 = validate_image_ref("python:3.12;rm -rf /", require_digest=False)
        self.assertFalse(ok3)
        self.assertEqual(reason3, "image_ref_invalid_chars")

    def test_hardened_docker_argv_enforces_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            argv = build_hardened_docker_argv(
                docker_bin="/usr/bin/docker",
                image=PINNED_IMG,
                workspace=Path(td),
                test_files=["tests/test_sample.py"],
            )
            self.assertIn("--network=none", argv)
            self.assertIn("--read-only", argv)
            self.assertIn("--cap-drop=ALL", argv)
            self.assertIn("--security-opt=no-new-privileges:true", argv)
            self.assertIn("--user=65534:65534", argv)
            self.assertTrue(any(arg.endswith(":/workspace:ro") for arg in argv))
            with self.assertRaises(ValueError):
                build_hardened_docker_argv(
                    docker_bin="/usr/bin/docker",
                    image=PINNED_IMG,
                    workspace=Path(td),
                    test_files=["../escape.py"],
                )

    def test_queue_retry_crash_recovery_and_immutable_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            store = MinerQueueStore(Path(td) / "queue.sqlite3")
            cands = [
                {"commit_sha": "aaa111", "parent_sha": "000000", "subject": "Fix bug A"},
                {"commit_sha": "bbb222", "parent_sha": "111111", "subject": "Fix bug B"},
            ]
            enq1 = store.enqueue_jobs(cands, repo_name="demo", max_attempts=2)
            self.assertEqual(enq1, {"inserted": 2, "skipped_dup": 0})
            enq2 = store.enqueue_jobs(cands, repo_name="demo", max_attempts=2)
            self.assertEqual(enq2, {"inserted": 0, "skipped_dup": 2})

            j1 = store.claim_next("w1", lease_seconds=0.1, now_ts=100.0)
            self.assertIsNotNone(j1)
            assert j1 is not None
            # Simulate crash / expired lease -> should requeue because attempts=1 < max_attempts=2
            rec1 = store.recover_stale_jobs(now_ts=101.0)
            self.assertEqual(rec1, {"requeued": 1, "dead_lettered": 0})

            # Second attempt expires -> should DEAD_LETTER
            j1b = store.claim_next("w2", lease_seconds=0.1, now_ts=102.0)
            self.assertIsNotNone(j1b)
            assert j1b is not None
            self.assertEqual(j1b["attempts"], 2)
            rec2 = store.recover_stale_jobs(now_ts=103.0)
            self.assertEqual(rec2, {"requeued": 0, "dead_lettered": 1})

            # Retry backoff on second job
            j2 = store.claim_next("w1", lease_seconds=60.0, now_ts=104.0)
            assert j2 is not None
            st = store.retry_or_fail(j2["job_id"], "timeout", transient=True, backoff_base_sec=5.0, now_ts=104.0)
            self.assertEqual(st, "PENDING")
            # Not immediately claimable during backoff window
            self.assertIsNone(store.claim_next("w1", now_ts=105.0))
            self.assertIsNotNone(store.claim_next("w1", now_ts=120.0))

            # Append-only checkpoints never overwrite
            ckpt_dir = Path(td) / "checkpoints"
            c1 = store.write_checkpoint(ckpt_dir, {"counts": {"VERIFIED": 0}, "step": 1})
            c2 = store.write_checkpoint(ckpt_dir, {"counts": {"VERIFIED": 0}, "step": 1})
            self.assertNotEqual(c1["file_path"], c2["file_path"])
            self.assertTrue(Path(c1["file_path"]).exists())
            self.assertTrue(Path(c2["file_path"]).exists())
            self.assertTrue(Path(c1["sha256_file"]).exists())

    def test_dedup_ast_target_and_zero_leakage_split(self) -> None:
        orig = "def compute_total(a, b):\n    return a - b\n"
        fixed = "def compute_total(a, b):\n    return a + b\n"
        diff = "--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n def compute_total(a, b):\n-    return a - b\n+    return a + b\n"
        self.assertEqual(extract_target_functions(orig, diff), ["compute_total"])

        def mk_task(repo: str, sha: str, fn_name: str, val: str, leak: bool = False):
            o = f"def {fn_name}(x):\n    return '{val}_bad'\n"
            f = f"def {fn_name}(x):\n    return '{val}_ok'\n"
            d = f"@@ -1,2 +1,2 @@\n-    return '{val}_bad'\n+    return '{val}_ok'\n"
            return build_repair_task(
                repo=repo,
                commit_sha=sha,
                parent_sha="0" * 40,
                date="2026-12-26T00:00:00Z",
                subject="Fix return value",
                source_path=f"{repo}/mod.py",
                original_code=o,
                repair_code=f,
                unified_diff=d,
                search_replace="sr",
                roundtrip_ok=True,
                fix_in_comment=leak,
                expected_behavior={"failure_kinds": ["assertion"]},
                regression_tests={"checked": True, "files": [], "newly_failing": []},
                sandbox_evidence={"mode": "docker_sandbox", "network": "none"},
            )

        t1 = mk_task("flask", "a" * 40, "alpha", "v1")
        t1_dup = mk_task("flask", "a" * 40, "alpha", "v1")
        t2 = mk_task("httpx", "b" * 40, "beta", "v2")
        t3 = mk_task("anyio", "c" * 40, "gamma", "v3")
        t4_leak = mk_task("uvicorn", "d" * 40, "delta", "v4", leak=True)

        unique, d_stats = deduplicate_tasks([t1, t1_dup, t2, t3, t4_leak])
        self.assertEqual(d_stats["unique_count"], 4)
        self.assertEqual(d_stats["dropped_dedup_key"], 1)

        splits, leak_report = split_tasks_no_leakage(unique)
        # flask is locked heldout -> must be in unseen, NEVER in train
        self.assertTrue(any(t["provenance"]["repo"] == "flask" for t in splits["unseen"]))
        self.assertFalse(any(t["provenance"]["repo"] == "flask" for t in splits["train"]))
        self.assertEqual(leak_report["excluded_fix_in_comment"], 1)
        self.assertEqual(leak_report["patch_overlap"], {"train_validation": 0, "train_unseen": 0, "validation_unseen": 0})
        self.assertEqual(leak_report["group_overlap"], {"train_validation": 0, "train_unseen": 0, "validation_unseen": 0})

    def test_secret_redaction_and_drive_fail_closed(self) -> None:
        raw = "token=ghp_1234567890abcdefghij1234567890 Bearer ya29.abcdefghijklmnopqrstuvwx"
        scrubbed = redact_secrets(raw)
        self.assertNotIn("ghp_123456", scrubbed)
        self.assertNotIn("ya29.abc", scrubbed)
        self.assertIn("[REDACTED]", scrubbed)

        with tempfile.TemporaryDirectory() as td:
            mp = Path(td) / "manifest.json"
            mp.write_text('{"ok": true}', encoding="utf-8")
            res = upload_manifest_to_drive(mp, access_token="")
            self.assertEqual(res["status"], "BLOCKED")
            self.assertEqual(res["reason"], "missing_google_drive_access_token")

    def test_missing_docker_reports_blocked_with_zero_verified_tasks(self) -> None:
        sb = check_docker_sandbox(image=PINNED_IMG)
        if not sb["ok"]:
            with tempfile.TemporaryDirectory() as td:
                res = run_autonomous_mining(
                    repo=ROOT,
                    output_dir=Path(td) / "out",
                    image=PINNED_IMG,
                )
                self.assertEqual(res["status"], "BLOCKED")
                self.assertEqual(res["verified_tasks"], 0)
                self.assertFalse(res["constraints"]["mock_or_simulated_tests_used"])
                self.assertFalse(res["constraints"]["host_fallback_used"])
                self.assertTrue(Path(res["manifest_path"]).is_file())
                self.assertTrue(Path(res["checkpoint"]["file_path"]).is_file())

    def test_placeholder_image_ref_reports_specific_reason(self) -> None:
        ok, reason = validate_image_ref("<repo>/<image>@sha256:<digest>", require_digest=True)
        self.assertFalse(ok)
        self.assertEqual(reason, "image_ref_placeholder_detected")

    def test_preflight_fallback_never_uses_unsandboxed_host(self) -> None:
        # 1. Default (opt-in False): skips bwrap and returns BLOCKED with remediation
        with mock.patch("zyrquen_autonomous_miner.sandbox.check_docker_sandbox") as m_docker:
            m_docker.return_value = {
                "ok": False,
                "status": "BLOCKED",
                "reason": "docker_cli_not_found",
                "network": "none",
                "sandbox_type": "docker",
            }
            res_no_opt = check_sandbox_with_fallback(image=PINNED_IMG, allow_bwrap_fallback=False)
            self.assertFalse(res_no_opt["ok"])
            self.assertEqual(res_no_opt["status"], "BLOCKED")
            self.assertFalse(res_no_opt["unsandboxed_host_fallback_allowed"])
            self.assertEqual(res_no_opt["attempts"][1]["status"], "SKIPPED")
            self.assertTrue(res_no_opt["remediation"])

            # 2. Opt-in True + verified bwrap probe -> READY_FALLBACK (still no host fallback)
            with mock.patch("zyrquen_autonomous_miner.sandbox.check_bubblewrap_sandbox") as m_bwrap:
                m_bwrap.return_value = {
                    "ok": True,
                    "status": "READY_FALLBACK",
                    "reason": "bwrap_sandbox_ready",
                    "sandbox_type": "bubblewrap",
                    "network": "none",
                }
                res_fb = check_sandbox_with_fallback(image=PINNED_IMG, allow_bwrap_fallback=True)
                self.assertTrue(res_fb["ok"])
                self.assertEqual(res_fb["status"], "READY_FALLBACK")
                self.assertEqual(res_fb["isolation_tier"], "bubblewrap_namespace")
                self.assertTrue(res_fb["fallback_used"])
                self.assertFalse(res_fb["unsandboxed_host_fallback_allowed"])

                # 3. Opt-in True + bwrap blocked -> BLOCKED with both attempts recorded
                m_bwrap.return_value = {
                    "ok": False,
                    "status": "BLOCKED",
                    "reason": "bwrap_not_found",
                    "sandbox_type": "bubblewrap",
                    "network": "none",
                }
                res_blocked = check_sandbox_with_fallback(image=PINNED_IMG, allow_bwrap_fallback=True)
                self.assertFalse(res_blocked["ok"])
                self.assertEqual(res_blocked["status"], "BLOCKED")
                self.assertIsNone(res_blocked["isolation_tier"])
                self.assertFalse(res_blocked["fallback_used"])
                self.assertFalse(res_blocked["unsandboxed_host_fallback_allowed"])
                self.assertEqual(len(res_blocked["attempts"]), 2)
                self.assertIn("bwrap_not_found", res_blocked["reason"])

    def test_cli_preflight_placeholder_and_fallback_exit_blocked(self) -> None:
        import subprocess
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "zyrquen_autonomous_miner.cli",
                "preflight",
                "--image",
                "<repo>/<image>@sha256:<digest>",
                "--allow-bwrap-fallback",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        payload = json.loads(proc.stdout)
        if payload["sandbox"]["ok"]:
            self.assertEqual(proc.returncode, 0)
        else:
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(payload["sandbox"]["status"], "BLOCKED")
            self.assertFalse(payload["sandbox"]["unsandboxed_host_fallback_allowed"])
            self.assertEqual(payload["sandbox"].get("image_ref_warning"), "image_ref_placeholder_detected")
            self.assertTrue(
                any("placeholder" in tip.lower() for tip in payload["sandbox"]["remediation"])
            )
            self.assertEqual(len(payload["sandbox"]["attempts"]), 2)


if __name__ == "__main__":
    unittest.main()
