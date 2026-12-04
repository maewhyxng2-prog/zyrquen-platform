"""Read-only preflight for the fresh 1,000/50/100 coding learnability experiment."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from apps.core.native.config import MAX_V10_PARAMETERS, coding_learnability_config
from apps.core.native.model import ZyrquenModel

EXPECTED_COUNTS = {"train": 1000, "val": 50, "unseen": 100}


def _read_split(dataset_dir: Path, manifest: dict[str, Any], split: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    entry = manifest["files"].get(split) or manifest["files"].get(f"{split}.jsonl")
    assert entry is not None, f"missing manifest entry for {split}"
    _fname = entry.get("filename") or f"{split}.jsonl"
    path = (dataset_dir / str(_fname)).resolve()
    if not path.is_relative_to(dataset_dir.resolve()) or not path.is_file() or path.is_symlink():
        raise ValueError(f"invalid or missing {split} file")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != str(entry.get("sha256", "")).lower():
        raise ValueError(f"SHA-256 mismatch for {split}")

    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or any(
            not isinstance(row.get(field), str) or not row[field].strip()
            for field in ("task_id", "instruction", "fixed_code", "test_code")
        ):
            raise ValueError(f"invalid coding record at {split}:{line_number}")
        rows.append(row)
    return rows, {"filename": path.name, "sha256": digest, "count": len(rows)}


def preflight(dataset_dir: Path, vocab_size: int) -> dict[str, Any]:
    manifest_path = dataset_dir / "manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("manifest.json is missing or symlinked")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
        raise ValueError("unsupported dataset manifest")

    split_details: dict[str, Any] = {}
    split_rows: dict[str, list[dict[str, Any]]] = {}
    count_checks: dict[str, str] = {}
    for split, expected in EXPECTED_COUNTS.items():
        rows, detail = _read_split(dataset_dir, manifest, split)
        split_rows[split] = rows
        detail["expected_count"] = expected
        detail["unique_prompts"] = len({row["instruction"].strip() for row in rows})
        detail["unique_targets"] = len({row["fixed_code"].strip() for row in rows})
        detail["duplicate_prompt_target_pairs"] = len(rows) - len(
            {(row["instruction"].strip(), row["fixed_code"].strip()) for row in rows}
        )
        split_details[split] = detail
        count_checks[split] = "PASS" if len(rows) == expected else "FAIL"

    prompt_sets = {
        split: {row["instruction"].strip() for row in rows}
        for split, rows in split_rows.items()
    }
    cross_split_prompt_overlap = {
        f"{left}/{right}": len(prompt_sets[left] & prompt_sets[right])
        for left, right in (("train", "val"), ("train", "unseen"), ("val", "unseen"))
    }
    missing_multi_file_support = [
        str(row.get("task_id") or "")
        for rows in split_rows.values()
        for row in rows
        if row.get("category") == "multi_file" and not row.get("support_files")
    ]
    data_status = (
        "PASS"
        if all(value == "PASS" for value in count_checks.values())
        and not any(cross_split_prompt_overlap.values())
        and not missing_multi_file_support
        else "FAIL"
    )

    config = coding_learnability_config(vocab_size=vocab_size)
    model = ZyrquenModel(config)
    actual_parameters = model.num_parameters()
    budget_status = "PASS" if actual_parameters <= MAX_V10_PARAMETERS else "FAIL"

    checks = {
        "dataset_integrity_and_counts": {
            "status": data_status,
            "splits": split_details,
            "cross_split_prompt_overlap": cross_split_prompt_overlap,
            "multi_file_records_missing_support": missing_multi_file_support,
        },
        "parameter_budget": {
            "status": budget_status,
            "architecture": config.to_dict(),
            "estimated_parameters": config.estimated_num_parameters,
            "actual_parameters": actual_parameters,
            "maximum_parameters": MAX_V10_PARAMETERS,
        },
    }
    overall = "PASS" if all(check["status"] == "PASS" for check in checks.values()) else "FAIL"
    return {
        "schema": "zyrquen.coding_learnability_preflight.v1",
        "status": overall,
        "training_status": "BLOCKED_PENDING_TIER2_SINGLE_USE_HMAC",
        "training_performed": False,
        "checkpoint_access": "READ_ONLY_NOT_OPENED",
        "checks": checks,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=Path("data/coding_hard_v2"))
    parser.add_argument("--vocab-size", type=int, required=True)
    args = parser.parse_args()
    try:
        result = preflight(args.dataset_dir, args.vocab_size)
    except Exception as exc:
        result = {
            "schema": "zyrquen.coding_learnability_preflight.v1",
            "status": "ERROR",
            "training_status": "BLOCKED_PENDING_TIER2_SINGLE_USE_HMAC",
            "training_performed": False,
            "checkpoint_access": "READ_ONLY_NOT_OPENED",
            "error": f"{type(exc).__name__}: {exc}",
        }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())