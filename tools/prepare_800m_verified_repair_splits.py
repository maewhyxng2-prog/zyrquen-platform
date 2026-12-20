"""Prepare leakage-separated SFT splits from verified real-repair evidence.

No synthetic examples are generated. The source record must pass repair_data's
fail-before/pass-after and sibling-regression checks. Windows are split by
commit so files from the same change cannot cross train/validation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from python_core.zyrquen_800m.repair_data import convert, sha256_file
from python_core.zyrquen_800m.repair_window_data import build, write_jsonl


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_json_atomic(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", required=True, help="Raw real-repair mining JSONL.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--max-seq-len", type=int, default=2048)
    parser.add_argument("--max-context-lines", type=int, default=12)
    parser.add_argument("--merge-gap-lines", type=int, default=8)
    parser.add_argument("--validation-fraction", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    raw_path = Path(args.raw).resolve()
    out_dir = Path(args.output_dir).resolve()
    if not raw_path.is_file():
        raise FileNotFoundError(raw_path)
    if not 0.05 <= args.validation_fraction <= 0.4:
        raise ValueError("validation-fraction must be between 0.05 and 0.4")

    out_dir.mkdir(parents=True, exist_ok=True)
    sft_path = out_dir / "verified_repairs.jsonl"
    sft_manifest = out_dir / "verified_repairs_manifest.json"
    window_path = out_dir / "all_repair_windows.jsonl"
    window_report = out_dir / "window_report.json"
    train_path = out_dir / "train.jsonl"
    val_path = out_dir / "validation.jsonl"

    conversion = convert(raw_path, sft_path)
    write_json_atomic(sft_manifest, conversion)
    if conversion["accepted_examples"] < 2:
        raise RuntimeError(
            "INSUFFICIENT_VERIFIED_REPAIRS: fewer than two evidence-backed file repairs; "
            "no training split was created."
        )

    window_summary = build(
        sft_path, window_path, window_report,
        args.max_seq_len, args.max_context_lines, args.merge_gap_lines,
    )
    windows = read_jsonl(window_path)
    commit_ids = sorted({str(row["commit"]) for row in windows})
    if len(commit_ids) < 2:
        raise RuntimeError(
            "INSUFFICIENT_INDEPENDENT_COMMITS: at least two distinct verified commits "
            "are required to create leakage-separated train and validation splits."
        )

    rng = random.Random(args.seed)
    rng.shuffle(commit_ids)
    val_count = max(1, round(len(commit_ids) * args.validation_fraction))
    val_commits = set(commit_ids[:val_count])
    train_rows = [row for row in windows if str(row["commit"]) not in val_commits]
    val_rows = [row for row in windows if str(row["commit"]) in val_commits]
    if not train_rows or not val_rows:
        raise RuntimeError("EMPTY_SPLIT: refusing to create an empty train or validation split.")

    train_commits = sorted({str(row["commit"]) for row in train_rows})
    validation_commits = sorted({str(row["commit"]) for row in val_rows})
    if set(train_commits) & set(validation_commits):
        raise RuntimeError("LEAKAGE: a commit appears in both train and validation.")

    write_jsonl(train_path, train_rows)
    write_jsonl(val_path, val_rows)
    manifest = {
        "format": "zyrquen.800m.verified_repair_splits.v1",
        "status": "DATA_READY_NOT_TRAINED",
        "source_path": str(raw_path),
        "source_sha256": sha256_file(raw_path),
        "source_records": conversion["input_records"],
        "verified_file_repairs": conversion["accepted_examples"],
        "rejected_source_records": conversion["rejected_records"],
        "window_summary": window_summary,
        "train_path": str(train_path),
        "train_sha256": sha256_file(train_path),
        "train_windows": len(train_rows),
        "train_commits": train_commits,
        "validation_path": str(val_path),
        "validation_sha256": sha256_file(val_path),
        "validation_windows": len(val_rows),
        "validation_commits": validation_commits,
        "commit_overlap": sorted(set(train_commits) & set(validation_commits)),
        "holdout_used": False,
        "synthetic_examples_added": 0,
        "seed": args.seed,
    }
    write_json_atomic(out_dir / "dataset_manifest.json", manifest)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
