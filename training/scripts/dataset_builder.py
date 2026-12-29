"""Build verified, provenance-tracked task-oriented training JSONL datasets."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evidence_manager import sha256_file, sha256_text, utc_now, write_and_verify_json

ALLOWED_TASK_TYPES = (
    "python_bug_repair",
    "python_code_gen",
    "repo_analysis_repair",
    "test_failure_diagnosis",
    "tool_use_planning",
    "verification_recovery",
)

FORBIDDEN_SOURCES = ("random_repo_chunk", "unverified_model_output", "raw_text_dump")


def build_example(
    *,
    task_id: str,
    group_id: str,
    task_type: str,
    prompt: str,
    target: str,
    source: str,
    verification_status: str,
    verification_evidence: str | None = None,
    tags: list[str] | None = None,
    is_replay_candidate: bool = False,
) -> dict[str, Any]:
    if task_type not in ALLOWED_TASK_TYPES:
        raise ValueError(f"UNSUPPORTED_TASK_TYPE:{task_type}")
    src_clean = source.strip().lower()
    if not src_clean or src_clean in FORBIDDEN_SOURCES:
        raise ValueError(f"FORBIDDEN_DATA_SOURCE:{source}")
    ver = verification_status.strip().upper()
    if ver != "VERIFIED":
        raise ValueError(f"UNVERIFIED_EXAMPLE_REJECTED:{verification_status}")
    if not verification_evidence or not verification_evidence.strip():
        raise ValueError("VERIFICATION_EVIDENCE_REQUIRED")
    if not task_id.strip() or not group_id.strip():
        raise ValueError("TASK_AND_GROUP_ID_REQUIRED")
    if not prompt.strip() or not target.strip():
        raise ValueError("PROMPT_AND_TARGET_REQUIRED")

    content_sha256 = sha256_text(f"{task_type}\n{prompt.strip()}\n---\n{target.strip()}")
    return {
        "task_id": task_id.strip(),
        "group_id": group_id.strip(),
        "task_type": task_type,
        "prompt": prompt.strip(),
        "target": target.strip(),
        "source": source.strip(),
        "verification_status": "VERIFIED",
        "verification_evidence": verification_evidence.strip(),
        "tags": sorted(set(t.strip() for t in (tags or []) if t.strip())),
        "is_replay_candidate": bool(is_replay_candidate),
        "content_sha256": content_sha256,
        "created_at": utc_now(),
    }


def build_dataset_from_records(
    raw_records: list[dict[str, Any]],
    output_jsonl: Path,
    manifest_out: Path | None = None,
) -> dict[str, Any]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    counts_by_type: dict[str, int] = {}

    for idx, rec in enumerate(raw_records):
        try:
            ex = build_example(
                task_id=str(rec.get("task_id", "")),
                group_id=str(rec.get("group_id", rec.get("task_id", ""))),
                task_type=str(rec.get("task_type", "")),
                prompt=str(rec.get("prompt", "")),
                target=str(rec.get("target", "")),
                source=str(rec.get("source", "")),
                verification_status=str(rec.get("verification_status", "")),
                verification_evidence=rec.get("verification_evidence"),
                tags=rec.get("tags") if isinstance(rec.get("tags"), list) else [],
                is_replay_candidate=bool(rec.get("is_replay_candidate", False)),
            )
            accepted.append(ex)
            counts_by_type[ex["task_type"]] = counts_by_type.get(ex["task_type"], 0) + 1
        except ValueError as err:
            rejected.append({"index": str(idx), "task_id": str(rec.get("task_id", "")), "reason": str(err)})

    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with output_jsonl.open("w", encoding="utf-8") as handle:
        for item in accepted:
            handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")

    dataset_sha = sha256_file(output_jsonl)
    manifest = {
        "status": "PASS" if accepted and not rejected else ("PREPARED" if accepted else "BLOCKED"),
        "timestamp": utc_now(),
        "output_file": str(output_jsonl),
        "dataset_sha256": dataset_sha,
        "accepted_count": len(accepted),
        "rejected_count": len(rejected),
        "counts_by_task_type": counts_by_type,
        "rejected": rejected,
    }
    if manifest_out:
        write_and_verify_json(manifest_out, manifest)
    return manifest


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, raw in enumerate(handle, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            parsed = json.loads(stripped)
            if not isinstance(parsed, dict):
                raise ValueError(f"LINE_{line_no}_NOT_OBJECT")
            records.append(parsed)
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description="Build verified ZYRQUEN task dataset")
    parser.add_argument("--input", type=Path, required=True, help="Input JSON array or JSONL file")
    parser.add_argument("--output", type=Path, required=True, help="Output verified JSONL path")
    parser.add_argument("--manifest", type=Path, required=False, help="Output manifest JSON path")
    args = parser.parse_args()

    text = args.input.read_text(encoding="utf-8").strip()
    raw_records = json.loads(text) if text.startswith("[") else load_jsonl(args.input)
    report = build_dataset_from_records(raw_records, args.output, args.manifest)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["accepted_count"] > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
