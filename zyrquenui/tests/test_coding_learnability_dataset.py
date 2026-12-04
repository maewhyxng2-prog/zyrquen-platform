"""Verification tests for the AST-verified Coding Learnability Dataset."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from apps.core.native.coding_learnability_dataset import (
    DEFAULT_SEED,
    MAX_TOKEN_LENGTH,
    TARGET_COUNTS,
    audit_dataset_splits,
    check_missing_return_ast_diff,
    check_support_files,
    compute_canonical_ast_signature,
    compute_exact_record_digest,
    generate_coding_learnability_dataset,
    validate_persisted_dataset,
)
from apps.core.native.sft import SFT_SEP, encode_sft_pair
from apps.core.native.tokenizer import SCHEMA_V2, ZyrquenTokenizer

DATASET_DIR = Path("data/coding_learnability_v1")


def test_persisted_dataset_files_and_counts():
    required_files = [
        "train.jsonl",
        "val.jsonl",
        "unseen.jsonl",
        "manifest.json",
        "generation_report.json",
        "rejected_examples.jsonl",
    ]
    for fname in required_files:
        assert (DATASET_DIR / fname).is_file(), f"missing {fname}"

    manifest = json.loads((DATASET_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["seed"] == DEFAULT_SEED
    assert manifest["task_family"] == "missing_return"
    assert manifest["acceptance"]["dataset_integrity"] == "PASS"

    for split, expected_count in TARGET_COUNTS.items():
        rows = [
            json.loads(line)
            for line in (DATASET_DIR / manifest["splits"][split]["path"])
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        assert len(rows) == expected_count
        assert manifest["splits"][split]["count"] == expected_count
        assert manifest["splits"][split]["multifile_count"] > 0


def test_records_schema_ast_support_files_and_zero_leakage():
    splits: dict[str, list[dict]] = {}
    seen_exact: set[str] = set()
    seen_ast: set[str] = set()
    families_by_split: dict[str, set[str]] = {}

    for sp in ("train", "val", "unseen"):
        fname = "val.jsonl" if sp == "val" else f"{sp}.jsonl"
        rows = [
            json.loads(line)
            for line in (DATASET_DIR / fname).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        splits[sp] = rows
        families_by_split[sp] = set()
        for row in rows:
            for key in ("instruction", "buggy_code", "fixed_code", "test_code"):
                assert isinstance(row[key], str) and row[key].strip()
            assert isinstance(row["support_files"], dict)
            assert row["task_family"] == "missing_return"
            sup_ok, missing = check_support_files(
                row["buggy_code"], row["fixed_code"], row["test_code"], row["support_files"]
            )
            assert sup_ok, f"missing support files: {missing}"
            ast_ok, ast_err = check_missing_return_ast_diff(row["buggy_code"], row["fixed_code"])
            assert ast_ok, f"AST diff failed: {ast_err}"

            ex = compute_exact_record_digest(row)
            assert ex not in seen_exact
            seen_exact.add(ex)

            ast_sig = compute_canonical_ast_signature(row["fixed_code"], row["support_files"])
            assert ast_sig not in seen_ast
            seen_ast.add(ast_sig)
            families_by_split[sp].add(row["template_family"])

    assert not (families_by_split["train"] & families_by_split["val"])
    assert not (families_by_split["train"] & families_by_split["unseen"])
    assert not (families_by_split["val"] & families_by_split["unseen"])

    audit = audit_dataset_splits(splits)
    assert audit["acceptance"]["dataset_integrity"] == "PASS"
    assert audit["acceptance"]["leakage_count"] == 0
    assert audit["acceptance"]["duplicate_count"] == 0
    assert audit["acceptance"]["missing_support_files"] == 0


def test_token_length_under_256_on_train_only_tokenizer():
    train_rows = [
        json.loads(line)
        for line in (DATASET_DIR / "train.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    tok = ZyrquenTokenizer.train(
        [f"{r['input']}{SFT_SEP}{r['target']}" for r in train_rows],
        vocab_size=1000,
        version="1.0.0",
        schema=SCHEMA_V2,
    )
    for fname in ("train.jsonl", "val.jsonl", "unseen.jsonl"):
        for line in (DATASET_DIR / fname).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            x, _ = encode_sft_pair(tok, row["input"], row["target"], max_seq_len=MAX_TOKEN_LENGTH)
            assert len(x) <= MAX_TOKEN_LENGTH


def test_independent_persisted_validation_and_determinism():
    res = validate_persisted_dataset(DATASET_DIR)
    assert res["status"] == "PASS"
    assert res["hash_mismatches"] == []
    assert res["exec_failures"] == []

    # Determinism check with fresh temporary output directory
    with tempfile.TemporaryDirectory() as tmp_dir:
        out_b = Path(tmp_dir) / "regen"
        generate_coding_learnability_dataset(out_b, overwrite=False)
        for fname in ("train.jsonl", "val.jsonl", "unseen.jsonl"):
            assert (DATASET_DIR / fname).read_text(encoding="utf-8") == (
                out_b / fname
            ).read_text(encoding="utf-8")


class CodingLearnabilityDatasetTests(unittest.TestCase):
    def test_files_and_counts(self):
        test_persisted_dataset_files_and_counts()

    def test_schema_ast_support_and_leakage(self):
        test_records_schema_ast_support_files_and_zero_leakage()

    def test_token_length(self):
        test_token_length_under_256_on_train_only_tokenizer()

    def test_validation_and_determinism(self):
        test_independent_persisted_validation_and_determinism()


if __name__ == "__main__":
    unittest.main(verbosity=2)
