from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
PYTHON_CORE_DIR = TESTS_DIR.parent
REPO_ROOT = PYTHON_CORE_DIR.parent
for path in (str(REPO_ROOT), str(PYTHON_CORE_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

from repo_repair import (  # noqa: E402
    isolated_repo_worktree,
    plan_repo_patch,
    repository_preflight,
    verify_repo_patch_in_isolated_worktree,
)


class RepositoryPreflightAndIsolationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="zyrquen_preflight_")
        self.repo = Path(self.tmp.name) / "repo"
        (self.repo / "pkg").mkdir(parents=True)
        (self.repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
        (self.repo / "pkg" / "mod.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
        (self.repo / "pkg" / "test_mod.py").write_text(
            "from pkg.mod import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n",
            encoding="utf-8",
        )
        self._git("init", "-q")
        self._git("config", "user.email", "test@zyrquen.local")
        self._git("config", "user.name", "ZYRQUEN Tests")
        self._git("checkout", "-qb", "main")
        self._git("add", ".")
        self._git("commit", "-qm", "fixture")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(self.repo), *args],
            check=True,
            capture_output=True,
            text=True,
        )

    def test_clean_git_repo_passes_preflight(self) -> None:
        result = repository_preflight(self.repo, expected_branch="main")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["context"]["working_tree_status"], "CLEAN")
        self.assertTrue(result["context"]["head"])

    def test_dirty_worktree_is_blocked_before_isolation(self) -> None:
        (self.repo / "pkg" / "mod.py").write_text("# local edit\n", encoding="utf-8")
        result = repository_preflight(self.repo)
        self.assertFalse(result["ok"])
        self.assertIn("DIRTY_WORKTREE", " ".join(result["blockers"]))

        with isolated_repo_worktree(self.repo) as isolated:
            self.assertFalse(isolated["ok"])
            self.assertEqual(isolated["status"], "BLOCKED")

    def test_worktree_is_removed_and_source_is_unchanged_after_pass(self) -> None:
        before = (self.repo / "pkg" / "mod.py").read_text(encoding="utf-8")
        plan = plan_repo_patch(
            self.repo,
            "pkg",
            {"pkg/mod.py": "def add(a, b):\n    return a + b\n"},
            ["pkg/test_mod.py"],
        )
        self.assertTrue(plan["ok"], plan)

        result = verify_repo_patch_in_isolated_worktree(self.repo, "pkg", plan)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["tests"]["status"], "PASS")
        self.assertFalse(Path(result["isolated"]["path"]).exists())
        self.assertEqual((self.repo / "pkg" / "mod.py").read_text(encoding="utf-8"), before)
        self.assertEqual(self._git("status", "--porcelain").stdout, "")

    def test_failed_candidate_is_discarded_without_source_mutation(self) -> None:
        before = (self.repo / "pkg" / "mod.py").read_text(encoding="utf-8")
        plan = plan_repo_patch(
            self.repo,
            "pkg",
            {"pkg/mod.py": "def add(a, b):\n    return a * b\n"},
            ["pkg/test_mod.py"],
        )
        result = verify_repo_patch_in_isolated_worktree(self.repo, "pkg", plan)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["tests"]["status"], "FAIL")
        self.assertFalse(Path(result["isolated"]["path"]).exists())
        self.assertEqual((self.repo / "pkg" / "mod.py").read_text(encoding="utf-8"), before)
        self.assertEqual(self._git("status", "--porcelain").stdout, "")


if __name__ == "__main__":
    unittest.main()
