"""Exact, structural, and semantic Jaccard deduplicator for task datasets."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from dataset_builder import load_jsonl
from evidence_manager import sha256_file, sha256_text, utc_now, write_and_verify_json

COMMENT_RE = re.compile(r"#[^\n]*")
WS_RE = re.compile(r"\s+")
TOKEN_RE = re.compile(r"[a-z0-9_]+")


def structural_fingerprint(text: str) -> str:
    cleaned = COMMENT_RE.sub("", text.lower())
    cleaned = WS_RE.sub(" ", cleaned).strip()
    return sha256_text(cleaned)


def token_shingles(text: str, k: int = 3) -> set[str]:
    tokens = TOKEN_RE.findall(COMMENT_RE.sub("", text.lower()))
    if not tokens:
        return set()
    if len(tokens) < k:
        return {" ".join(tokens)}
    return {" ".join(tokens[i : i + k]) for i in range(len(tokens) - k + 1)}


def jaccard_similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def deduplicate_records(
    records: list[dict[str, Any]],
    *,
    semantic_threshold: float = 0.85,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, str]] = []
    seen_exact: set[str] = set()
    seen_structural: set[str] = set()
    kept_shingles: list[tuple[str, set[str]]] = []

    for rec in records:
        task_id = str(rec.get("task_id", ""))
        prompt = str(rec.get("prompt", ""))
        target = str(rec.get("target", ""))
        exact = sha256_text(f"{rec.get('task_type', '')}\n{prompt.strip()}\n---\n{target.strip()}")
        if exact in seen_exact:
            dropped.append({"task_id": task_id, "reason": "EXACT_DUPLICATE"})
            continue

        struct_fp = structural_fingerprint(f"{prompt}\n{target}")
        if struct_fp in seen_structural:
            dropped.append({"task_id": task_id, "reason": "STRUCTURAL_DUPLICATE"})
            continue

        shingles = token_shingles(f"{prompt} {target}")
        duplicate_of: str | None = None
        if shingles:
            for prev_id, prev_shingles in kept_shingles:
                if jaccard_similarity(shingles, prev_shingles) >= semantic_threshold:
                    duplicate_of = prev_id
                    break
        if duplicate_of is not None:
            dropped.append({"task_id": task_id, "reason": f"SEMANTIC_DUPLICATE:{duplicate_of}"})
            continue

        seen_exact.add(exact)
        seen_structural.add(struct_fp)
        kept_shingles.append((task_id, shingles))
        kept.append(rec)

    return kept, dropped


def deduplicate_file(
    input_path: Path,
    output_path: Path,
    *,
    semantic_threshold: float = 0.85,
    report_path: Path | None = None,
) -> dict[str, Any]:
    records = load_jsonl(input_path)
    kept, dropped = deduplicate_records(records, semantic_threshold=semantic_threshold)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for item in kept:
            handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
    report = {
        "status": "PASS",
        "timestamp": utc_now(),
        "input_file": str(input_path),
        "output_file": str(output_path),
        "output_sha256": sha256_file(output_path),
        "semantic_threshold": semantic_threshold,
        "input_count": len(records),
        "kept_count": len(kept),
        "dropped_count": len(dropped),
        "dropped": dropped[:200],
    }
    if report_path:
        write_and_verify_json(report_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Deduplicate ZYRQUEN JSONL dataset")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--threshold", type=float, default=0.85)
    parser.add_argument("--report", type=Path, required=False)
    args = parser.parse_args()
    report = deduplicate_file(args.input, args.output, semantic_threshold=args.threshold, report_path=args.report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
