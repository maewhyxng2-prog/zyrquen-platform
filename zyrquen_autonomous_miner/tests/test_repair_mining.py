import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from zyrquen_autonomous_miner.repair_mining import _test_count, mine_candidates


class RepairMiningTests(unittest.TestCase):
    def test_test_count_requires_unittest_ran_line(self):
        self.assertEqual(_test_count({"log": "Ran 21 tests in 0.1s"}), 21)
        self.assertEqual(_test_count({"log": "OK"}), 0)

    def test_miner_selects_commits_with_source_and_test_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            (repo / ".git").mkdir()
            log = "a" * 40 + "\t" + "b" * 40 + "\tfix: example\n"
            changed = "pkg/module.py\ntests/test_module.py\nREADME.md\n"
            with patch("zyrquen_autonomous_miner.repair_mining.git", return_value=log), \
                 patch("zyrquen_autonomous_miner.repair_mining._changed", return_value=changed.splitlines()):
                rows = mine_candidates(repo)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_files"], ["pkg/module.py"])
        self.assertEqual(rows[0]["test_files"], ["tests/test_module.py"])

    def test_miner_ignores_commits_without_test_changes(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            (repo / ".git").mkdir()
            log = "a" * 40 + "\t" + "b" * 40 + "\trefactor\n"
            with patch("zyrquen_autonomous_miner.repair_mining.git", return_value=log), \
                 patch("zyrquen_autonomous_miner.repair_mining._changed", return_value=["pkg/module.py"]):
                rows = mine_candidates(repo)
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
