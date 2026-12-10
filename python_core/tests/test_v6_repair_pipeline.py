import json
import tempfile
import unittest
from pathlib import Path

from python_core.ci_repair.v6_pipeline import (
    RepairPair, load_verified_pairs, repository_group_split,
    write_canonical_jsonl,
)


def pair(repo="org/repo-a", commit="a" * 40, task="case-1", **overrides):
    data = dict(
        repo=repo, base_commit=commit, task_id=task, defect_family="kwarg_mismatch",
        before_sha256="1" * 64, patch_sha256="2" * 64, after_sha256="3" * 64,
        test_command="python -m pytest -q", baseline_failure_count=1,
        post_failure_count=0, regression_exit_code=0,
    )
    data.update(overrides)
    return RepairPair(**data)


class V6PipelineTests(unittest.TestCase):
    def test_verified_pair_round_trip_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pairs.jsonl"
            digest = write_canonical_jsonl([pair()], path)
            self.assertEqual(len(digest), 64)
            loaded, rejected = load_verified_pairs(path)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(rejected, [])
            self.assertEqual(loaded[0].pair_id, pair().pair_id)

    def test_rejects_pair_without_passing_post_tests(self):
        candidate = pair(post_failure_count=1)
        self.assertIn("POST_REPAIR_TESTS_MUST_PASS", candidate.validate())

    def test_single_repository_cannot_claim_held_out(self):
        result = repository_group_split([pair()])
        self.assertEqual(result["status"], "NO_HELD_OUT_POSSIBLE")
        self.assertEqual(result["partitions"]["unseen"], [])

    def test_duplicate_pair_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pairs.jsonl"
            write_canonical_jsonl([pair()], path)
            with path.open("a", encoding="utf-8") as f:
                f.write(path.read_text(encoding="utf-8"))
            loaded, rejected = load_verified_pairs(path)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(rejected[0]["reason"], "DUPLICATE_PAIR")

    def test_repository_groups_are_not_split_across_partitions(self):
        pairs = [
            pair(repo="org/a", commit="a" * 40, task="a1"),
            pair(repo="org/b", commit="b" * 40, task="b1"),
            pair(repo="org/c", commit="c" * 40, task="c1"),
            pair(repo="org/d", commit="d" * 40, task="d1"),
        ]
        result = repository_group_split(pairs)
        self.assertEqual(result["status"], "READY")
        partitions = result["partitions"]
        all_groups = partitions["train"] + partitions["validation"] + partitions["unseen"]
        self.assertEqual(len(all_groups), len(set(all_groups)))
        self.assertEqual(set(all_groups), {f"{p.repo}@{p.base_commit}" for p in pairs})


if __name__ == "__main__":
    unittest.main()
