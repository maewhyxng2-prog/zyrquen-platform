"""R1 failure intelligence: AttributeError typo and unexpected-keyword TypeError, on pytest-style tracebacks.

Real temp repositories, real test runs. Patches must (a) touch only the faulty file, (b) pass the tests for real;
ambiguous or non-typo cases must be refused (no candidate patch).
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PYTHON_CORE_DIR = Path(__file__).resolve().parent.parent
for _p in (str(PYTHON_CORE_DIR), str(PYTHON_CORE_DIR.parent)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import repo_repair  # noqa: E402
from tool_center.software_engineering import _collect_diagnosis_findings, _parse_trace_locations  # noqa: E402


def _t(imp: str, call: str, expect: str) -> str:
    return f"import unittest\n{imp}\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual({call}, {expect})\n"


class R1AttrKwargTests(unittest.TestCase):
    def _repo(self, files: dict[str, str]) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="zyrquen_r1_")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for rel, body in files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body, encoding="utf-8")
        return root

    def _diagnose(self, root: Path, tests: list[str]):
        pre = repo_repair.run_repo_tests(root, tests)
        self.assertEqual(pre["status"], "FAIL", pre)
        diag, _locs, _trace, extra = _collect_diagnosis_findings(pre["tail"], root)
        return pre, diag, extra

    def _apply_and_verify(self, root: Path, diag: dict, tests: list[str], faulty: str) -> None:
        patch = diag["patch"]
        self.assertEqual(list(patch), [faulty], "patch must touch only the faulty file")
        before_other = {p.relative_to(root).as_posix(): p.read_text() for p in root.rglob("*.py") if p.relative_to(root).as_posix() != faulty}
        (root / faulty).write_text(patch[faulty], encoding="utf-8")
        post = repo_repair.run_repo_tests(root, tests)
        self.assertEqual(post["status"], "PASS", post)
        for rel, txt in before_other.items():
            self.assertEqual((root / rel).read_text(), txt, f"{rel} must be untouched")

    def test_pytest_style_traceback_frames_are_parsed(self) -> None:
        root = self._repo({"pkg/a.py": "x = 1\n"})
        err = "pkg/a.py:7: AttributeError\n  pkg/a.py:3: in f\npkg/missing.py:9: in g\n"
        self.assertEqual(_parse_trace_locations(err, root), [("pkg/a.py", 7), ("pkg/a.py", 3)])

    def test_unittest_style_traceback_frames_still_parsed(self) -> None:
        root = self._repo({"pkg/a.py": "x = 1\n"})
        err = 'Traceback (most recent call last):\n  File "pkg/a.py", line 5, in f\n'
        self.assertEqual(_parse_trace_locations(err, root), [("pkg/a.py", 5)])

    def test_attribute_typo_is_localized_patched_and_verified(self) -> None:
        files = {
            "net/__init__.py": "",
            "net/config.py": "class Config:\n    def __init__(self):\n        self.timeout_seconds = 30\n",
            "net/client.py": "from net.config import Config\n\ndef timeout():\n    return Config().timeout_second\n",
            "net/test_client.py": _t("from net.client import timeout", "timeout()", "30"),
        }
        root = self._repo(files)
        pre, diag, extra = self._diagnose(root, ["net/test_client.py"])
        self.assertEqual(diag["root_cause"], "localized_attribute_typo")
        self.assertTrue(diag["repairable"])
        self._apply_and_verify(root, diag, ["net/test_client.py"], "net/client.py")

    def test_kwarg_typo_is_patched_and_verified(self) -> None:
        files = {
            "svc/__init__.py": "",
            "svc/store.py": "def save(key, value, ttl_seconds=60):\n    return (key, value, ttl_seconds)\n",
            "svc/api.py": "from svc.store import save\n\ndef put(k, v):\n    return save(k, v, ttl_second=5)\n",
            "svc/test_api.py": _t("from svc.api import put", 'put("a", 1)', '("a", 1, 5)'),
        }
        root = self._repo(files)
        pre, diag, extra = self._diagnose(root, ["svc/test_api.py"])
        self.assertEqual(diag["root_cause"], "cross_file_kwarg_mismatch")
        self._apply_and_verify(root, diag, ["svc/test_api.py"], "svc/api.py")

    def test_kwarg_rename_that_is_not_a_typo_is_refused(self) -> None:
        files = {
            "svc/__init__.py": "",
            "svc/store.py": "def save(key, value, ttl=60):\n    return (key, value, ttl)\n",
            "svc/api.py": "from svc.store import save\n\ndef put(k, v):\n    return save(k, v, timeout=5)\n",
            "svc/test_api.py": _t("from svc.api import put", 'put("a", 1)', '("a", 1, 5)'),
        }
        root = self._repo(files)
        pre, diag, extra = self._diagnose(root, ["svc/test_api.py"])
        self.assertFalse(diag["repairable"], diag)
        self.assertNotIn("patch", diag)

    def test_ambiguous_attribute_candidates_are_refused(self) -> None:
        files = {
            "net/__init__.py": "",
            "net/config.py": (
                "class Config:\n    def __init__(self):\n"
                "        self.timeout_secs = 30\n        self.timeout_sec = 31\n"
            ),
            "net/client.py": "from net.config import Config\n\ndef timeout():\n    return Config().timeout_sec_\n",
            "net/test_client.py": _t("from net.client import timeout", "timeout()", "30"),
        }
        root = self._repo(files)
        pre, diag, extra = self._diagnose(root, ["net/test_client.py"])
        self.assertFalse(diag["repairable"], diag)

    def test_attribute_with_no_similar_name_is_refused(self) -> None:
        files = {
            "net/__init__.py": "",
            "net/config.py": "class Config:\n    def __init__(self):\n        self.retries = 3\n",
            "net/client.py": "from net.config import Config\n\ndef timeout():\n    return Config().deadline\n",
            "net/test_client.py": _t("from net.client import timeout", "timeout()", "3"),
        }
        root = self._repo(files)
        pre, diag, extra = self._diagnose(root, ["net/test_client.py"])
        self.assertFalse(diag["repairable"], diag)


if __name__ == "__main__":
    unittest.main()
