import json
import subprocess

import pytest

from zyrquen_autonomous_miner.models import Candidate, Status
from zyrquen_autonomous_miner.git_discovery import discover
from zyrquen_autonomous_miner.evidence import EvidenceStore, sha256_file
from zyrquen_autonomous_miner.scheduler import run_parallel


def test_candidate_is_unverified_by_default():
    item = Candidate.create(
        "abc123", "parent123", "example fix", ["src/example.py"]
    )
    assert item.status == Status.UNVERIFIED.value
    assert len(item.candidate_id) == 64


def test_candidate_id_is_deterministic():
    a = Candidate.create("a", "b", "fix", ["x.py", "y.py"])
    b = Candidate.create("a", "b", "fix", ["y.py", "x.py"])
    assert a.candidate_id == b.candidate_id


def test_evidence_store_appends(tmp_path):
    path = tmp_path / "evidence.jsonl"
    store = EvidenceStore(path)
    store.append({"status": "UNVERIFIED", "id": 1})
    store.append({"status": "FAILED", "id": 2})

    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(rows) == 2
    assert rows[0]["status"] == "UNVERIFIED"
    assert rows[1]["status"] == "FAILED"
    assert len(sha256_file(path)) == 64


def test_parallel_worker_records_errors():
    def worker(value):
        if value == 2:
            raise RuntimeError("expected test error")
        return value * 2

    results = run_parallel([1, 2, 3], worker, max_workers=2)
    assert len(results) == 3
    assert sum(x["status"] == "COMPLETED" for x in results) == 2
    assert sum(x["status"] == "ERROR" for x in results) == 1


def test_discovery_finds_real_git_commit(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    def command(*args):
        subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    command("init")
    command("config", "user.email", "test@example.invalid")
    command("config", "user.name", "V2 Test")

    source = repo / "sample.py"
    source.write_text("value = 1\n")
    command("add", "sample.py")
    command("commit", "-m", "initial source")

    source.write_text("value = 2\n")
    command("commit", "-am", "change source")

    found = discover(repo, max_commits=10)
    assert len(found) == 1
    assert found[0].subject == "change source"
    assert found[0].changed_files == ("sample.py",)
    assert found[0].status == "UNVERIFIED"



def test_extract_repair_pairs_from_real_git_history(tmp_path):
    from zyrquen_autonomous_miner.repair_pairs import extract_repair_pairs

    repo = tmp_path / "repair-repo"
    repo.mkdir()

    def command(*args):
        subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    command("init")
    command("config", "user.email", "test@example.invalid")
    command("config", "user.name", "Miner V2 Test")

    source = repo / "sample.py"
    source.write_text("def value():\n    return 1\n", encoding="utf-8")
    command("add", "sample.py")
    command("commit", "-m", "initial source")

    source.write_text("def value():\n    return 2\n", encoding="utf-8")
    command("commit", "-am", "fix sample value")

    rows, counts = extract_repair_pairs(repo, max_commits=10)

    assert len(rows) == 1
    assert counts["pairs_extracted"] == 1
    assert rows[0]["before"] == "def value():\n    return 1\n"
    assert rows[0]["after"] == "def value():\n    return 2\n"
    assert "return 1" in rows[0]["patch"]
    assert "return 2" in rows[0]["patch"]
    assert rows[0]["status"] == "UNVERIFIED"
    assert rows[0]["verification"]["tests_executed"] is False
    assert len(rows[0]["before_sha256"]) == 64
    assert len(rows[0]["after_sha256"]) == 64


def test_extract_repair_pairs_skips_oversized_files(tmp_path):
    from zyrquen_autonomous_miner.repair_pairs import extract_repair_pairs

    repo = tmp_path / "large-repo"
    repo.mkdir()

    def command(*args):
        subprocess.run(
            ["git", "-C", str(repo), *args],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    command("init")
    command("config", "user.email", "test@example.invalid")
    command("config", "user.name", "Miner V2 Test")

    source = repo / "large.py"
    source.write_text("value = 1\n", encoding="utf-8")
    command("add", "large.py")
    command("commit", "-m", "initial source")

    source.write_text("value = 2\n", encoding="utf-8")
    command("commit", "-am", "change large source")

    rows, counts = extract_repair_pairs(
        repo, max_commits=10, max_file_bytes=4
    )

    assert rows == []
    assert counts["skipped_too_large"] == 1
