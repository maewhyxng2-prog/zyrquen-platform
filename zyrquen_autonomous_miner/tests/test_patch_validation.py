import difflib
import hashlib
import json

import pytest

from zyrquen_autonomous_miner.patch_validation import (
    PatchValidationError,
    validate_pair_patch,
    validate_pairs_jsonl,
)


def make_pair(path="sample.py"):
    before = "def value():\n    return 1\n"
    after = "def value():\n    return 2\n"
    patch = "".join(difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
    ))
    return {
        "pair_id": "test-pair",
        "path": path,
        "before": before,
        "after": after,
        "patch": patch,
        "before_sha256": hashlib.sha256(before.encode()).hexdigest(),
        "after_sha256": hashlib.sha256(after.encode()).hexdigest(),
        "status": "UNVERIFIED",
    }


def test_patch_validation_reconstructs_after_image(tmp_path):
    result = validate_pair_patch(make_pair())
    assert result["validation_status"] == "PATCH_APPLY_VERIFIED"
    assert result["patch_applied_in_temporary_directory"] is True
    assert result["actual_after_sha256"] == result["expected_after_sha256"]
    assert result["tests_executed"] is False
    assert result["repair_correctness_verified"] is False


def test_patch_validation_rejects_hash_mismatch():
    pair = make_pair()
    pair["before_sha256"] = "0" * 64
    with pytest.raises(PatchValidationError, match="SHA-256 mismatch"):
        validate_pair_patch(pair)


def test_patch_validation_rejects_path_traversal():
    pair = make_pair("../outside.py")
    with pytest.raises(PatchValidationError, match="Unsafe source path"):
        validate_pair_patch(pair)


def test_patch_validation_rejects_wrong_patch():
    pair = make_pair()
    pair["patch"] = pair["patch"].replace("return 2", "return 3")
    with pytest.raises(PatchValidationError):
        validate_pair_patch(pair)


def test_validate_pairs_jsonl_records_result(tmp_path):
    source = tmp_path / "pairs.jsonl"
    output = tmp_path / "validation.jsonl"
    source.write_text(json.dumps(make_pair()) + "\n", encoding="utf-8")

    counts = validate_pairs_jsonl(source, output)

    rows = [json.loads(line) for line in output.read_text().splitlines()]
    assert counts == {
        "pairs_seen": 1,
        "patch_apply_verified": 1,
        "failed": 0,
    }
    assert rows[0]["validation_status"] == "PATCH_APPLY_VERIFIED"
