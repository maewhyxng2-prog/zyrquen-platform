"""Leakage-free deterministic dataset splitter for Train / Replay / Validation / Unseen Test."""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path
from typing import Any

from dataset_builder import load_jsonl
from dataset_deduplicator import structural_fingerprint
from evidence_manager import sha256_file, utc_now, write_and_verify_json

SPLIT_NAMES = ("train", "replay", "validation", "unseen_test")


def detect_split_leakage(splits: dict[str, list[dict[str, Any]]]) -> list[str]:
    """Detect any overlap of task_id, group_id, content_sha256, or normalized prompt across splits."""
    errors: list[str] = []
    seen_task_ids: dict[str, str] = {}
    seen_groups: dict[str, str] = {}
    seen_hashes: dict[str, str] = {}
    seen_prompts: dict[str, str] = {}

    for split_name, records in splits.items():
        for rec in records:
            tid = str(rec.get("task_id", ""))
            gid = str(rec.get("group_id", tid))
            sha = str(rec.get("content_sha256", ""))
            pfp = structural_fingerprint(str(rec.get("prompt", "")))

            if tid and tid in seen_task_ids and seen_task_ids[tid] != split_name:
                errors.append(f"TASK_ID_LEAK:{tid}:{seen_task_ids[tid]}->{split_name}")
            elif tid:
                seen_task_ids[tid] = split_name

            if gid and gid in seen_groups and seen_groups[gid] != split_name:
                errors.append(f"GROUP_ID_LEAK:{gid}:{seen_groups[gid]}->{split_name}")
            elif gid:
                seen_groups[gid] = split_name

            if sha and sha in seen_hashes and seen_hashes[sha] != split_name:
                errors.append(f"CONTENT_HASH_LEAK:{tid}:{seen_hashes[sha]}->{split_name}")
            elif sha:
                seen_hashes[sha] = split_name

            if pfp in seen_prompts and seen_prompts[pfp] != split_name:
                errors.append(f"PROMPT_FINGERPRINT_LEAK:{tid}:{seen_prompts[pfp]}->{split_name}")
            else:
                seen_prompts[pfp] = split_name

    return errors


def split_records(
    records: list[dict[str, Any]],
    *,
    seed: int = 42,
    train_ratio: float = 0.65,
    replay_ratio: float = 0.15,
    val_ratio: float = 0.10,
    unseen_ratio: float = 0.10,
) -> dict[str, list[dict[str, Any]]]:
    total_ratio = train_ratio + replay_ratio + val_ratio + unseen_ratio
    if abs(total_ratio - 1.0) > 1e-6:
        raise ValueError(f"SPLIT_RATIOS_MUST_SUM_TO_1:{total_ratio}")

    groups: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        gid = str(rec.get("group_id") or rec.get("task_id") or "")
        groups.setdefault(gid, []).append(rec)

    group_keys = sorted(groups.keys())
    rng = random.Random(seed)
    rng.shuffle(group_keys)

    n = len(group_keys)
    n_unseen = int(round(n * unseen_ratio))
    n_val = int(round(n * val_ratio))
    n_replay = int(round(n * replay_ratio))
    if n >= 4:
        n_unseen = max(1, n_unseen)
        n_val = max(1, n_val)
        n_replay = max(1, n_replay)
    n_train = max(0, n - n_unseen - n_val - n_replay)

    buckets: dict[str, list[str]] = {
        "train": group_keys[:n_train],
        "replay": group_keys[n_train : n_train + n_replay],
        "validation": group_keys[n_train + n_replay : n_train + n_replay + n_val],
        "unseen_test": group_keys[n_train + n_replay + n_val :],
    }

    splits: dict[str, list[dict[str, Any]]] = {name: [] for name in SPLIT_NAMES}
    for name, keys in buckets.items():
        for k in keys:
            splits[name].extend(groups[k])

    leakage = detect_split_leakage(splits)
    if leakage:
        raise RuntimeError("SPLIT_LEAKAGE_DETECTED:" + ",".join(leakage[:5]))
    return splits


def split_dataset_file(
    input_path: Path,
    output_dir: Path,
    *,
    seed: int = 42,
    manifest_out: Path | None = None,
) -> dict[str, Any]:
    records = load_jsonl(input_path)
    splits = split_records(records, seed=seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, Any]] = {}
    for name, items in splits.items():
        out_path = output_dir / f"{name}.jsonl"
        with out_path.open("w", encoding="utf-8") as handle:
            for item in items:
                handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
        files[name] = {
            "path": str(out_path),
            "count": len(items),
            "sha256": sha256_file(out_path),
        }

    manifest = {
        "status": "PASS",
        "timestamp": utc_now(),
        "source_file": str(input_path),
        "source_sha256": sha256_file(input_path),
        "seed": seed,
        "total_count": len(records),
        "leakage_errors": detect_split_leakage(splits),
        "splits": files,
    }
    if manifest_out:
        write_and_verify_json(manifest_out, manifest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Split dataset into Train/Replay/Validation/Unseen Test")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--manifest", type=Path, required=False)
    args = parser.parse_args()
    report = split_dataset_file(args.input, args.output_dir, seed=args.seed, manifest_out=args.manifest)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
