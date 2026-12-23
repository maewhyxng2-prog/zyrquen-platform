import tempfile
import unittest
from pathlib import Path

from zyrquen_autonomous_miner.verified_repair import ensure_repo_dependencies

class AutoDepsTests(unittest.TestCase):
    def test_installed_dependency_not_reinstalled(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "pyproject.toml").write_text(
                '[project]\nname = "x"\nversion = "0"\n'
                'dependencies = ["pytest"]\n', encoding="utf-8")
            self.assertEqual(ensure_repo_dependencies(tmp), [])

    def test_no_pyproject_no_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(ensure_repo_dependencies(tmp), [])

if __name__ == "__main__":
    unittest.main()
