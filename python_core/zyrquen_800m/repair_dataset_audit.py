"""CPU-only audit and commit-disjoint split for ZYRQUEN 800M repair data.

Tokenizer contract: UTF-8 bytes map to token IDs 0..255; 256 is PAD and
257 is EOS. This tool measures lengths only; it never truncates examples.
Examples longer than max_seq_len remain in split files but are marked
ineligible so no training code can silently consume truncated data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


PAD_ID = 256
EOS_ID = 257
VOCAB_SIZE = 258


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_jsonl(path: Path, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def audit_and_split(input_path: Path, output_dir: Path, max_seq_len: int) -> dict:
    rows = read_jsonl(input_path)
    if not rows:
        raise ValueError("Input dataset is empty")

    commits = sorted({str(row.get("commit", "")) for row in rows if row.get("commit")})
    if len(commits) < 2:
        raise ValueError("Need at least two distinct commits for a leakage-free holdout")

    ranked = sorted(commits, key=lambda value: hashlib.sha256(value.encode()).hexdigest())
    validation_count = max(1, round(len(ranked) * 0.2))
    validation_count = min(validation_count, len(ranked) - 1)
    validation_commits = set(ranked[:validation_count])

    train_rows, validation_rows, audit_rows = [], [], []
    for row in rows:
        commit = str(row.get("commit", ""))
        input_text = row.get("input", "")
        target_text = row.get("target", "")
        if not isinstance(input_text, str) or not isinstance(target_text, str):
            raise ValueError("Every example must have string input and target")
        input_bytes = len(input_text.encode("utf-8"))
        target_bytes = len(target_text.encode("utf-8"))
        total_tokens = input_bytes + target_bytes + 1
        eligible = total_tokens <= max_seq_len
        item = dict(row)
        item["sequence_audit"] = {
            "tokenizer": "utf8_byte_v1",
            "input_tokens": input_bytes,
            "target_tokens": target_bytes,
            "total_tokens_with_eos": total_tokens,
            "max_seq_len": max_seq_len,
            "eligible_without_truncation": eligible,
        }
        (validation_rows if commit in validation_commits else train_rows).append(item)
        audit_rows.append({
            "task_id": row.get("task_id"),
            "commit": commit,
            "split": "validation" if commit in validation_commits else "train",
            "input_tokens": input_bytes,
            "target_tokens": target_bytes,
            "total_tokens_with_eos": total_tokens,
            "eligible_without_truncation": eligible,
        })

    output_dir.mkdir(parents=True, exist_ok=True)
    train_path = output_dir / "train.jsonl"
    validation_path = output_dir / "validation.jsonl"
    audit_path = output_dir / "sequence_audit.json"
    manifest_path = output_dir / "manifest.json"
    write_jsonl(train_path, train_rows)
    write_jsonl(validation_path, validation_rows)

    train_commits = sorted({row["commit"] for row in train_rows})
    validation_commits_actual = sorted({row["commit"] for row in validation_rows})
    audit = {
        "format": "zyrquen.repair_dataset_audit.v1",
        "source": str(input_path),
        "source_sha256": sha256_file(input_path),
        "tokenizer": {"name": "utf8_byte_v1", "byte_ids": "0..255", "pad_id": PAD_ID, "eos_id": EOS_ID, "vocab_size": VOCAB_SIZE},
        "max_seq_len": max_seq_len,
        "split_method": "deterministic_commit_disjoint_sha256",
        "train": {"examples": len(train_rows), "commits": train_commits, "sha256": sha256_file(train_path)},
        "validation": {"examples": len(validation_rows), "commits": validation_commits_actual, "sha256": sha256_file(validation_path)},
        "commit_overlap": sorted(set(train_commits) & set(validation_commits_actual)),
        "examples_total": len(rows),
        "eligible_without_truncation": sum(item["eligible_without_truncation"] for item in audit_rows),
        "over_context_limit": sum(not item["eligible_without_truncation"] for item in audit_rows),
        "sequence_audit": audit_rows,
        "training_status": "AUDITED_SPLIT_NOT_TRAINED",
    }
    audit_path.write_text(json.dumps(audit, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    manifest = {key: value for key, value in audit.items() if key != "sequence_audit"}
    manifest["sequence_audit_file"] = str(audit_path)
    manifest["sequence_audit_sha256"] = sha256_file(audit_path)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--max-seq-len", type=int, default=2048)
    args = parser.parse_args()
    result = audit_and_split(Path(args.input), Path(args.output_dir), args.max_seq_len)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
