"""Strict converter for independently verified real repository repairs.

Input is the HTTPX-style mining JSONL plus an explicit allowlist of commits
whose linked tests and sibling regression tests passed. Unverified or
incomplete records are excluded; this module never invents target code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_allowlist(path: Path) -> set[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    values = data.get("verified_commits", [])
    if not isinstance(values, list):
        raise ValueError("verified_commits must be a JSON list")
    return {str(x).strip() for x in values if str(x).strip()}


def convert(input_path: Path, allowlist_path: Path, output_path: Path) -> dict:
    verified = load_allowlist(allowlist_path)
    accepted = []
    rejected = []
    seen = set()

    with input_path.open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            commit = str(row.get("commit", "")).strip()
            if commit not in verified:
                rejected.append({"line": line_no, "commit": commit, "reason": "commit_not_allowlisted"})
                continue
            files = row.get("files")
            if not isinstance(files, list) or not files:
                rejected.append({"line": line_no, "commit": commit, "reason": "missing_files"})
                continue
            for item in files:
                path = str(item.get("path", "")).strip()
                buggy = item.get("buggy")
                fixed = item.get("fixed")
                key = (commit, path)
                if not path or not isinstance(buggy, str) or not isinstance(fixed, str) or not buggy or not fixed:
                    rejected.append({"line": line_no, "commit": commit, "path": path, "reason": "missing_buggy_or_fixed"})
                    continue
                if key in seen:
                    rejected.append({"line": line_no, "commit": commit, "path": path, "reason": "duplicate_commit_file"})
                    continue
                seen.add(key)
                accepted.append({
                    "task_id": hashlib.sha256((commit + ":" + path).encode()).hexdigest()[:16],
                    "repo": row.get("repo", "unknown"),
                    "commit": commit,
                    "parent": row.get("parent"),
                    "path": path,
                    "input": "REPAIR FILE: " + path + "\nBUGGY CODE:\n" + buggy + "\n\nFIXED CODE:\n",
                    "target": fixed,
                    "evidence": "verified_commit_allowlist",
                })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as out:
        for item in accepted:
            out.write(json.dumps(item, ensure_ascii=False) + "\n")

    return {
        "format": "zyrquen.real_repair_sft.v1",
        "input": str(input_path),
        "input_sha256": sha256_file(input_path),
        "allowlist": str(allowlist_path),
        "allowlist_sha256": sha256_file(allowlist_path),
        "output": str(output_path),
        "output_sha256": sha256_file(output_path),
        "verified_commit_count": len(verified),
        "accepted_examples": len(accepted),
        "rejected_records": len(rejected),
        "rejections": rejected,
        "training_status": "DATA_PREPARED_NOT_TRAINED",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--allowlist", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()
    report = convert(Path(args.input), Path(args.allowlist), Path(args.output))
    Path(args.manifest).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rejections"}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
