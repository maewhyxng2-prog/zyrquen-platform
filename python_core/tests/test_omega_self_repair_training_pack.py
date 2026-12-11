from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from tools.self_repair_training.omega_pack import (
    authorization_snapshot,
    mine_repository,
    run_training,
    split_pairs,
    write_dataset,
)


def test_authorization_fails_closed_without_ticket_or_merge() -> None:
    result = authorization_snapshot(
        requested_context=256,
        require_gpu=False,
        env={"ZYRQUEN_PR_MERGED": "false", "ZYRQUEN_ADMIN_APPROVED": "false"},
    )
    assert result["status"] == "BLOCKED"
    assert not result["checks"]["training_ticket_present"]
    assert not result["checks"]["pr_merged"]


def test_context_above_governance_limit_is_blocked() -> None:
    result = authorization_snapshot(requested_context=512, require_gpu=False, env={
        "ZYRQUEN_PR_MERGED": "true",
        "ZYRQUEN_ADMIN_APPROVED": "true",
        "ZYRQUEN_TRAINING_TICKET": "training.execute/test",
    })
    assert result["status"] == "BLOCKED"
    assert not result["checks"]["context_within_governance"]


def test_split_deduplicates_identical_repairs() -> None:
    pair = {"pair_sha256": "a", "changed_files": ["x.py"], "diff": "same"}
    splits = split_pairs([pair, dict(pair, pair_sha256="b")])
    assert sum(map(len, splits.values())) == 1


def test_dataset_manifest_has_file_sha256(tmp_path: Path) -> None:
    manifest = write_dataset({"train": [], "validation": [], "unseen": []}, tmp_path, [])
    assert manifest["manifest_sha256"]
    assert manifest["files"]["train.jsonl"]["sha256"]
    assert json.loads((tmp_path / "manifest.json").read_text())["leakage_detected"] is False


def test_training_never_starts_without_authorization(tmp_path: Path, monkeypatch) -> None:
    manifest = write_dataset({"train": [], "validation": [], "unseen": []}, tmp_path, [])
    monkeypatch.delenv("ZYRQUEN_TRAINING_TICKET", raising=False)
    monkeypatch.setenv("ZYRQUEN_PR_MERGED", "false")
    monkeypatch.setenv("ZYRQUEN_ADMIN_APPROVED", "false")
    result = run_training(dataset_manifest=tmp_path / "manifest.json", requested_context=256, require_gpu=False)
    assert result["status"] == "BLOCKED"
    assert result["training_executed"] is False


def test_mine_real_git_history_requires_before_fail_after_pass(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "test"], cwd=repo, check=True)
    (repo / "math_ops.py").write_text("def mean(values):\n    return sum(values) / len(values)\n")
    (repo / "test_math.py").write_text("from math_ops import mean\ndef test_empty():\n    assert mean([]) == 0.0\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "bug"], cwd=repo, check=True)
    (repo / "math_ops.py").write_text("def mean(values):\n    return 0.0 if not values else sum(values) / len(values)\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "fix"], cwd=repo, check=True)
    result = mine_repository(repo, test_command=f"{sys.executable} -m pytest -q", max_commits=5, timeout=30)
    assert len(result["verified_pairs"]) == 1
    assert result["verified_pairs"][0]["verification"]["verified"] is True
