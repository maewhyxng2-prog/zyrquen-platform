"""Unit & integration tests for Failure-Investigation fixes and R8 Unseen Multi-File + Hidden-Test Gate."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
for _p in (str(REPO_ROOT), str(PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bug_localization as bl  # noqa: E402
import native_patch_generator as npg  # noqa: E402
import r8_verified_repair_eval as r8  # noqa: E402
import repo_repair  # noqa: E402
from v4.core.structural_state import StructuralStateTracker  # noqa: E402
from v4.core.syntax_decoder import ConstrainedSyntaxDecoder  # noqa: E402


class FailureFixAndR8Tests(unittest.TestCase):
    def test_repo_repair_disables_external_pytest_plugins_when_pytest_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            ws.mkdir()
            fake_proc = mock.Mock(returncode=0, stdout="1 passed", stderr="")
            with mock.patch("repo_repair.importlib.util.find_spec", return_value=object()), mock.patch(
                "repo_repair.subprocess.run", return_value=fake_proc
            ) as run_mock:
                res = repo_repair.run_repo_tests(ws, ["queue/test_pool_reg.py"])
            self.assertEqual(res["status"], "PASS")
            env_passed = run_mock.call_args.kwargs.get("env") or {}
            self.assertEqual(env_passed.get("PYTEST_DISABLE_PLUGIN_AUTOLOAD"), "1")
            self.assertEqual(env_passed.get("PYTHONDONTWRITEBYTECODE"), "1")
            self.assertEqual(run_mock.call_args.kwargs.get("cwd"), str(ws.resolve().parent))
            bootstrap = repo_repair._pytest_queue_safe_bootstrap()
            compile(bootstrap, "<pytest_bootstrap>", "exec")
            self.assertIn("import queue as _stdlib_queue", bootstrap)
            self.assertLess(bootstrap.index("import queue as _stdlib_queue"), bootstrap.index("os.chdir(_repo)"))

    def test_repo_repair_preserves_stdlib_queue_alongside_local_queue_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            (ws / "queue").mkdir(parents=True)
            (ws / "queue" / "__init__.py").write_text("", encoding="utf-8")
            (ws / "queue" / "pool.py").write_text(
                "def enqueue_task(max_retries: int = 2) -> dict:\n    return {'max_retries': max_retries}\n",
                encoding="utf-8",
            )
            (ws / "queue" / "test_pool_reg.py").write_text(
                "import queue, unittest\n"
                "from queue.pool import enqueue_task\n\n"
                "class T(unittest.TestCase):\n"
                "    def test_both_stdlib_and_local_pkg(self):\n"
                "        q = queue.LifoQueue()\n"
                "        q.put(enqueue_task(3)['max_retries'])\n"
                "        self.assertEqual(q.get(), 3)\n",
                encoding="utf-8",
            )
            res = repo_repair.run_repo_tests(ws, ["queue/test_pool_reg.py"])
            self.assertEqual(res["status"], "PASS", res)

    def test_bug_localization_parses_pytest_short_traceback_frames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "pipeline").mkdir(parents=True)
            (ws / "pipeline" / "__init__.py").write_text("", encoding="utf-8")
            (ws / "pipeline" / "registry.py").write_text(
                "class Registry:\n    def resolve_handler_name(self, route: str) -> str:\n        return route\n",
                encoding="utf-8",
            )
            (ws / "pipeline" / "runner.py").write_text(
                "from pipeline.registry import Registry\n\n"
                "def dispatch(route: str) -> str:\n"
                "    return Registry().resolve_handler_nam(route)\n",
                encoding="utf-8",
            )
            (ws / "pipeline" / "test_runner.py").write_text(
                "from pipeline.runner import dispatch\n\ndef test_dispatch():\n    assert dispatch('x') == 'x'\n",
                encoding="utf-8",
            )
            pytest_stderr = (
                "pipeline/test_runner.py:4: in test_dispatch\n"
                "    assert dispatch('x') == 'x'\n"
                "pipeline/runner.py:4: AttributeError\n"
                "E   AttributeError: 'Registry' object has no attribute 'resolve_handler_nam'\n"
            )
            loc = bl.localize_bug(ws, stderr=pytest_stderr, query="Fix AttributeError", top_k=3)
            self.assertEqual(loc["candidates"][0]["file"], "pipeline/runner.py")

    def test_syntax_decoder_forbids_col0_non_whitespace_when_indent_expected(self) -> None:
        tr = StructuralStateTracker()
        tr.feed_text("def f(x: int) -> int:\n")
        dec = ConstrainedSyntaxDecoder()
        masked = dec.apply_syntax_mask([0.0] * 258, tr, current_text=tr.text)
        self.assertEqual(masked[ord(" ")], 0.0)
        self.assertEqual(masked[ord("\t")], 0.0)
        self.assertLess(masked[ord("r")], -1e6)
        self.assertLess(masked[ord("1")], -1e6)
        self.assertLess(masked[257], -1e6)

    def test_missing_safe_stdlib_import_supported_by_native_synthesis_splice(self) -> None:
        before_src = (
            "from audit_log.canonical import canonical_record\n\n"
            "def sign_event(actor: str) -> str:\n"
            "    return hashlib.sha256(canonical_record(actor).encode()).hexdigest()\n"
        )
        spliced, err = npg._splice_synthesized_python(
            before_src,
            "import hashlib\nfrom audit_log.canonical import canonical_record\n",
            root_cause="missing_safe_stdlib_import",
            target_symbol="sign_event",
            start_ln=3,
            end_ln=4,
            syntax_prefix="from audit_log.canonical import canonical_record\n",
        )
        self.assertIsNone(err)
        self.assertIsNotNone(spliced)
        self.assertTrue(spliced.startswith("import hashlib\n"))

    def test_r8_blocks_when_training_corpus_missing_or_leaked(self) -> None:
        blocked_empty = r8.evaluate_r8_verified_repair(
            training_texts=[],
            require_training_corpus=True,
            include_native_synthesis=False,
        )
        self.assertEqual(blocked_empty["overall_status"], "BLOCKED")

        suite = r8.build_r8_verified_repair_suite()
        leaked_train = [suite[0]["files"]["audit_log/signer.py"]]
        blocked_leak = r8.evaluate_r8_verified_repair(
            cases=suite[:1],
            training_texts=leaked_train,
            require_training_corpus=True,
            include_native_synthesis=False,
        )
        self.assertEqual(blocked_leak["overall_status"], "BLOCKED")
        self.assertEqual(blocked_leak["block_reason"], "BLOCKED_LEAKAGE_DETECTED")
        self.assertGreaterEqual(blocked_leak["leak_audit"]["leak_count"], 1)

    def test_r8_hidden_tests_withheld_during_repair_and_caught_post_repair(self) -> None:
        suite = r8.build_r8_verified_repair_suite()
        all_hidden_rels = [hrel for c in suite for hrel in (c.get("hidden_files") or {}).keys()]
        saw_hidden_during_r4: list[bool] = []
        orig_r4 = npg.generate_and_rank_repo_patches

        def spy_r4(ws, *args, **kwargs):
            saw_hidden_during_r4.append(any((Path(ws) / hrel).exists() for hrel in all_hidden_rels))
            return orig_r4(ws, *args, **kwargs)

        # Verify full R8 suite pipeline passes with hidden tests & signed report,
        # while overall_status stays UNVERIFIED when include_native_synthesis=False (no fake PASS).
        with tempfile.TemporaryDirectory() as tmp:
            report_p = Path(tmp) / "r8_report.json"
            with mock.patch.object(npg, "generate_and_rank_repo_patches", side_effect=spy_r4):
                res = r8.evaluate_r8_verified_repair(
                    cases=suite,
                    training_texts=["def unrelated_train_fn(x: int) -> int:\n    return x + 123456\n"],
                    include_native_synthesis=False,
                    report_path=report_p,
                )
            self.assertEqual(len(saw_hidden_during_r4), len(suite))
            self.assertEqual(saw_hidden_during_r4, [False] * len(suite))
            self.assertEqual(res["pipeline_status"], "PASS", json.dumps(res, indent=2))
            self.assertEqual(res["hidden_test_status"], "PASS")
            self.assertEqual(res["regression_safety_status"], "PASS")
            self.assertEqual(res["neural_synthesis_status"], "NOT RUN")
            self.assertEqual(res["overall_status"], "UNVERIFIED")
            self.assertEqual(res["metrics"]["repair_success_rate"], 1.0)
            self.assertEqual(res["metrics"]["hidden_test_pass_rate"], 1.0)
            self.assertEqual(res["metrics"]["regression_break_rate"], 0.0)
            self.assertEqual(res["metrics"]["negative_abstention_rate"], 1.0)
            self.assertEqual(res["metrics"]["root_cause_accuracy"], 1.0)
            self.assertEqual(res["metrics"]["evidence_completeness_rate"], 1.0)
            self.assertTrue(report_p.is_file())
            self.assertTrue(Path(f"{report_p}.sha256").is_file())

    def test_r8_flags_fail_when_hidden_test_fails_after_visible_pass(self) -> None:
        bad_hidden_case = dict(r8.build_r8_verified_repair_suite()[0])
        bad_hidden_case["hidden_files"] = {
            "audit_log/test_signer_hidden.py": (
                "import unittest\nfrom audit_log.signer import sign_event\n\n"
                "class FailingHidden(unittest.TestCase):\n"
                "    def test_strict_contract(self):\n"
                "        self.assertEqual(sign_event('x', 'y'), 'unexpected_contract')\n"
            )
        }
        res = r8.evaluate_r8_verified_repair(
            cases=[bad_hidden_case],
            training_texts=["def unrelated_train_fn(x: int) -> int:\n    return x + 123456\n"],
            include_native_synthesis=False,
        )
        self.assertEqual(res["metrics"]["repair_success_rate"], 1.0)
        self.assertEqual(res["metrics"]["hidden_test_pass_rate"], 0.0)
        self.assertEqual(res["hidden_test_status"], "FAIL")
        self.assertEqual(res["overall_status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
