"""Unit tests for tools/zyrquen_repair_miner_v7.py (stdlib unittest, no pytest required)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import zyrquen_repair_miner_v7 as miner  # noqa: E402


class TestRepairMinerV7(unittest.TestCase):
    def test_missing_pytest_is_env_blocked_not_fail_before(self) -> None:
        raw = {
            "timeout": False,
            "rc": 1,
            "results": {},
            "msgs": {},
            "error_types": {},
            "log": "/home/user/venv_httpx/bin/python: No module named pytest\n",
        }
        res = miner.evaluate_test_outcome(
            raw,
            new_symbols=set(),
            added_file_stems=set(),
            repo_top_pkgs={"httpx"},
        )
        self.assertEqual(res["outcome"], "ENV_BLOCKED")
        self.assertEqual(res["failure_kinds"], ["env_error"])
        self.assertEqual(res["failing_ids"], [])

    def test_pytest_exit_codes_2_to_5_are_env_blocked(self) -> None:
        for rc in (2, 3, 4, 5):
            res = miner.evaluate_test_outcome(
                {"timeout": False, "rc": rc, "results": {}, "msgs": {}, "error_types": {}, "log": "error"},
                new_symbols=set(),
                added_file_stems=set(),
                repo_top_pkgs={"pkg"},
            )
            self.assertEqual(res["outcome"], "ENV_BLOCKED", f"rc={rc} should be ENV_BLOCKED")

    def test_nonzero_exit_without_junit_failures_is_env_blocked(self) -> None:
        res = miner.evaluate_test_outcome(
            {"timeout": False, "rc": 1, "results": {}, "msgs": {}, "error_types": {}, "log": "internal boom"},
            new_symbols=set(),
            added_file_stems=set(),
            repo_top_pkgs={"pkg"},
        )
        self.assertEqual(res["outcome"], "ENV_BLOCKED")
        self.assertEqual(res["failure_kinds"], ["collection_error"])

    def test_failure_kind_never_defaults_to_assertion(self) -> None:
        kind, _ = miner.classify_failure_text(
            "CustomWeirdBoom: something unexpected happened",
            "CustomWeirdBoom",
            new_symbols=set(),
            added_file_stems=set(),
            repo_top_pkgs={"pkg"},
        )
        self.assertEqual(kind, "unknown")

    def test_new_symbol_and_feature_commit_classification(self) -> None:
        kind, detail = miner.classify_failure_text(
            "ImportError: cannot import name 'NoSuchCommand' from 'click'",
            "ImportError",
            new_symbols={"NoSuchCommand"},
            added_file_stems=set(),
            repo_top_pkgs={"click"},
        )
        self.assertEqual(kind, "new_symbol")
        self.assertIn("NoSuchCommand", detail or "")

        res = miner.evaluate_test_outcome(
            {
                "timeout": False,
                "rc": 1,
                "results": {"tests/test_cli.py::test_suggest": "FAIL"},
                "msgs": {"tests/test_cli.py::test_suggest": "AttributeError: module 'click' has no attribute 'NoSuchCommand'"},
                "error_types": {"tests/test_cli.py::test_suggest": "AttributeError"},
                "log": "",
            },
            new_symbols={"NoSuchCommand"},
            added_file_stems=set(),
            repo_top_pkgs={"click"},
        )
        self.assertEqual(res["outcome"], "FAIL_NEW_SYMBOL")
        self.assertEqual(res["failure_kinds"], ["new_symbol"])
        self.assertEqual(
            miner.classify_change_kind(
                "Add NoSuchCommand exception with suggestions",
                [],
                ["src/click/exceptions.py"],
                res["failure_kinds"],
            ),
            "likely_feature",
        )

    def test_real_assertion_failure_classified_as_bug_fix(self) -> None:
        res = miner.evaluate_test_outcome(
            {
                "timeout": False,
                "rc": 1,
                "results": {"tests/test_math.py::test_add": "FAIL", "tests/test_math.py::test_sub": "PASS"},
                "msgs": {"tests/test_math.py::test_add": "AssertionError: assert 3 == 4"},
                "error_types": {"tests/test_math.py::test_add": "AssertionError"},
                "log": "",
            },
            new_symbols=set(),
            added_file_stems=set(),
            repo_top_pkgs={"pkg"},
        )
        self.assertEqual(res["outcome"], "TEST_FAIL")
        self.assertEqual(res["failure_kinds"], ["assertion"])
        self.assertEqual(
            miner.classify_change_kind("Fix off-by-one in add()", [], ["pkg/math.py"], res["failure_kinds"]),
            "likely_bug_fix",
        )

    def test_search_replace_roundtrip_and_comment_leak(self) -> None:
        before = "def f(uri):\n    return None # quote(uri, safe=safe_without_percent)\n\ndef g():\n    return 0\n"
        after = "def f(uri):\n    return quote(uri, safe=safe_without_percent)\n\ndef g():\n    return 0\n"
        blocks = miner.build_search_replace_blocks(before, after)
        applied, ok = miner.apply_search_replace_blocks(before, blocks)
        self.assertTrue(ok)
        self.assertEqual(applied, after)
        self.assertTrue(miner.detect_fix_in_comment(before, after))

        clean_before = "def f(uri):\n    return quote(uri)\n"
        self.assertFalse(miner.detect_fix_in_comment(clean_before, after))

    def test_preflight_blocks_missing_module(self) -> None:
        res = miner.preflight_python(sys.executable, runner="unittest", required_modules=["definitely_nonexistent_xyz_mod"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "ENVIRONMENT_BLOCKED")
        self.assertIn("definitely_nonexistent_xyz_mod", res["missing_modules"])

    def test_parse_junit_xml(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            xml_path = Path(td) / "junit.xml"
            xml_path.write_text(
                '<testsuite tests="3">'
                '<testcase classname="t" name="ok"/>'
                '<testcase classname="t" name="bad"><failure type="AssertionError" message="assert 1 == 2">tb</failure></testcase>'
                '<testcase classname="t" name="sk"><skipped/></testcase>'
                '</testsuite>',
                encoding="utf-8",
            )
            statuses, msgs, etypes = miner.parse_junit_xml(xml_path)
            self.assertEqual(statuses, {"t::ok": "PASS", "t::bad": "FAIL", "t::sk": "SKIP"})
            self.assertIn("assert 1 == 2", msgs["t::bad"])
            self.assertEqual(etypes["t::bad"], "AssertionError")

    def test_cli_preflight_exit_code_when_pytest_missing(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "zyrquen_repair_miner_v7.py"), "preflight", "--python", sys.executable],
            capture_output=True,
            text=True,
        )
        # In containers without pytest, must fail-closed with exit code 2 and ENVIRONMENT_BLOCKED JSON
        payload = json.loads(proc.stdout)
        if payload["ok"]:
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(payload["status"], "READY")
        else:
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(payload["status"], "ENVIRONMENT_BLOCKED")
            self.assertIn("pytest", payload["missing_modules"])

    def test_contamination_and_require_tests_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "click"
            repo.mkdir()
            def g(*args: str) -> None:
                subprocess.check_call(["git", "-C", str(repo), *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            g("init")
            g("config", "user.email", "test@example.com")
            g("config", "user.name", "Test")
            (repo / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
            (repo / "test_app.py").write_text("def test_add():\n    assert True\n", encoding="utf-8")
            g("add", ".")
            g("commit", "-m", "initial")

            # Commit without test file (should be skipped when require_tests=True)
            (repo / "app.py").write_text("def add(a, b):\n    return a * b\n", encoding="utf-8")
            g("add", "app.py")
            g("commit", "-m", "Fix multiply instead")

            # Commit with test file (should be kept)
            (repo / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
            (repo / "test_app.py").write_text("from app import add\ndef test_add():\n    assert add(1, 2) == 3\n", encoding="utf-8")
            g("add", ".")
            g("commit", "-m", "Fix add bug")

            cands = list(
                miner.iter_candidates(
                    repo,
                    max_commits=20,
                    min_src=1,
                    max_src=5,
                    require_tests=True,
                    require_fix_subject=True,
                )
            )
            self.assertEqual(len(cands), 1)
            self.assertEqual(cands[0]["subject"], "Fix add bug")


if __name__ == "__main__":
    unittest.main()
