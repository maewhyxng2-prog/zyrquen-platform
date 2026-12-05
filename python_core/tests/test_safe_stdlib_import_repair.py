"""Missing-import repair only auto-adds pure stdlib modules; I/O, process and nondeterministic modules are refused."""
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
from tool_center.software_engineering import _collect_diagnosis_findings  # noqa: E402


def _repo(case: unittest.TestCase, module_src: str, call: str, expect: str) -> Path:
    tmp = tempfile.TemporaryDirectory(prefix="zyrquen_imp_")
    case.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    (root / "pk").mkdir()
    (root / "pk" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pk" / "m.py").write_text(module_src, encoding="utf-8")
    (root / "pk" / "test_m.py").write_text(
        f"import unittest\nfrom pk.m import f\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual({call}, {expect})\n",
        encoding="utf-8",
    )
    return root


class SafeStdlibImportTests(unittest.TestCase):
    def _diag(self, root: Path):
        pre = repo_repair.run_repo_tests(root, ["pk/test_m.py"])
        self.assertEqual(pre["status"], "FAIL", pre)
        return _collect_diagnosis_findings(pre["tail"], root)[0]

    def test_pure_stdlib_modules_are_added_and_verified(self) -> None:
        cases = {
            "base64": ("def f(x):\n    return base64.b64encode(x).decode()\n", 'f(b"hi")', '"aGk="'),
            "itertools": ("def f(x):\n    return list(itertools.chain(x, x))\n", "f([1])", "[1, 1]"),
            "functools": ("def f(x):\n    return functools.reduce(lambda a, b: a + b, x)\n", "f([1, 2])", "3"),
            "textwrap": ("def f(x):\n    return textwrap.dedent(x)\n", 'f("  a")', '"a"'),
        }
        for mod, (src, call, exp) in cases.items():
            with self.subTest(module=mod):
                root = _repo(self, src, call, exp)
                diag = self._diag(root)
                self.assertEqual(diag["root_cause"], "missing_safe_stdlib_import", diag)
                (root / "pk" / "m.py").write_text(diag["patch"]["pk/m.py"], encoding="utf-8")
                self.assertIn(f"import {mod}", (root / "pk" / "m.py").read_text())
                self.assertEqual(repo_repair.run_repo_tests(root, ["pk/test_m.py"])["status"], "PASS")

    def test_io_process_and_random_modules_are_refused(self) -> None:
        for mod in ("os", "subprocess", "shutil", "socket", "sys", "random", "time", "pathlib"):
            with self.subTest(module=mod):
                root = _repo(self, f"def f(x):\n    return {mod}.something(x)\n", "f(1)", "1")
                diag = self._diag(root)
                self.assertFalse(diag["repairable"], diag)
                self.assertNotEqual(diag["root_cause"], "missing_safe_stdlib_import")


if __name__ == "__main__":
    unittest.main()
