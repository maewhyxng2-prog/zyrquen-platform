"""Leakage-free stratified replay dataset builder for continual training."""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any

from dataset_builder import ALLOWED_TASK_TYPES, load_jsonl
from dataset_splitter import detect_split_leakage
from dataset_validator import validate_record
from evidence_manager import sha256_file, utc_now, write_and_verify_json


def build_replay_records(
    candidates: list[dict[str, Any]],
    *,
    max_samples: int,
    seed: int = 42,
    validation_records: list[dict[str, Any]] | None = None,
    unseen_records: list[dict[str, Any]] | None = None,
    prefer_flagged: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if max_samples <= 0:
        raise ValueError("MAX_SAMPLES_MUST_BE_POSITIVE")

    valid_candidates: list[dict[str, Any]] = []
    rejected_invalid = 0
    for rec in candidates:
        if validate_record(rec):
            rejected_invalid += 1
            continue
        valid_candidates.append(rec)

    rng = random.Random(seed)
    by_type: dict[str, list[dict[str, Any]]] = {}
    for rec in valid_candidates:
        t = str(rec["task_type"])
        by_type.setdefault(t, []).append(rec)

    for task_type in by_type:
        items = by_type[task_type]
        if prefer_flagged:
            flagged = [r for r in items if r.get("is_replay_candidate")]
            other = [r for r in items if not r.get("is_replay_candidate")]
            rng.shuffle(flagged)
            rng.shuffle(other)
            by_type[task_type] = flagged + other
        else:
            rng.shuffle(items)

    # Round-robin stratified selection across task types so older skills stay balanced.
    selected: list[dict[str, Any]] = []
    selected_ids: set[str] = set()
    active_types = [t for t in ALLOWED_TASK_TYPES if by_type.get(t)]
    while len(selected) < max_samples and active_types:
        next_active: list[str] = []
        for task_type in active_types:
            if len(selected) >= max_samples:
                break
            pool = by_type[task_type]
            while pool and str(pool[0].get("task_id", "")) in selected_ids:
                pool.pop(0)
            if pool:
                item = pool.pop(0)
                selected.append(item)
                selected_ids.add(str(item.get("task_id", "")))
            if pool:
                next_active.append(task_type)
        active_types = next_active

    held_out: dict[str, list[dict[str, Any]]] = {"replay": selected}
    if validation_records:
        held_out["validation"] = validation_records
    if unseen_records:
        held_out["unseen_test"] = unseen_records
    leakage_errors = detect_split_leakage(held_out)

    counts_by_type: dict[str, int] = {}
    for rec in selected:
        t = str(rec["task_type"])
        counts_by_type[t] = counts_by_type.get(t, 0) + 1

    stats = {
        "status": "FAILED" if leakage_errors else ("PASS" if selected else "BLOCKED"),
        "candidate_count": len(candidates),
        "valid_candidate_count": len(valid_candidates),
        "rejected_invalid_count": rejected_invalid,
        "selected_count": len(selected),
        "counts_by_task_type": counts_by_type,
        "seed": seed,
        "leakage_errors": leakage_errors,
    }
    return selected, stats


def build_replay_file(
    inputs: list[Path],
    output_path: Path,
    *,
    max_samples: int = 100,
    seed: int = 42,
    validation_path: Path | None = None,
    unseen_path: Path | None = None,
    manifest_out: Path | None = None,
) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    source_hashes: dict[str, str] = {}
    for path in inputs:
        if not path.is_file():
            raise FileNotFoundError(f"REPLAY_INPUT_MISSING:{path}")
        source_hashes[str(path)] = sha256_file(path)
        candidates.extend(load_jsonl(path))

    val_records = load_jsonl(validation_path) if validation_path and validation_path.is_file() else []
    unseen_records = load_jsonl(unseen_path) if unseen_path and unseen_path.is_file() else []

    selected, stats = build_replay_records(
        candidates,
        max_samples=max_samples,
        seed=seed,
        validation_records=val_records,
        unseen_records=unseen_records,
    )

    if stats["leakage_errors"]:
        report = {
            **stats,
            "timestamp": utc_now(),
            "output_file": str(output_path),
            "source_sha256s": source_hashes,
            "replay_sha256": None,
        }
        if manifest_out:
            write_and_verify_json(manifest_out, report)
        return report

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for item in selected:
            handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")

    report = {
        **stats,
        "timestamp": utc_now(),
        "output_file": str(output_path),
        "source_sha256s": source_hashes,
        "replay_sha256": sha256_file(output_path),
    }
    if manifest_out:
        write_and_verify_json(manifest_out, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Build stratified replay JSONL without held-out leakage")
    parser.add_argument("--input", type=Path, action="append", required=True, help="Verified source JSONL (repeatable)")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-samples", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--validation", type=Path, required=False)
    parser.add_argument("--unseen-test", type=Path, required=False)
    parser.add_argument("--manifest", type=Path, required=False)
    args = parser.parse_args()

    report = build_replay_file(
        args.input,
        args.output,
        max_samples=args.max_samples,
        seed=args.seed,
        validation_path=args.validation,
        unseen_path=args.unseen_test,
        manifest_out=args.manifest,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
