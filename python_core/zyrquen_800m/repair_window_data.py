"""Create patch-focused repair windows without truncating changed code.

Each output example contains a complete changed region plus bounded surrounding
context. Context is reduced symmetrically only when needed; changed lines are
never cut. Examples that still exceed max_seq_len are rejected with a reason.
Only source records already accepted by repair_data.py should be supplied.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def changed_groups(buggy: list[str], fixed: list[str], merge_gap: int) -> list[tuple[int, int, int, int]]:
    matcher = difflib.SequenceMatcher(a=buggy, b=fixed, autojunk=False)
    changes = [op for op in matcher.get_opcodes() if op[0] != "equal"]
    if not changes:
        return []
    groups = []
    a0, b0, a1, b1 = changes[0][1], changes[0][3], changes[0][2], changes[0][4]
    for tag, i1, i2, j1, j2 in changes[1:]:
        gap_a = i1 - a1
        gap_b = j1 - b1
        if gap_a <= merge_gap and gap_b <= merge_gap:
            a1, b1 = i2, j2
        else:
            groups.append((a0, a1, b0, b1))
            a0, a1, b0, b1 = i1, i2, j1, j2
    groups.append((a0, a1, b0, b1))
    return groups


def make_window(row: dict, file_item: dict, group: tuple[int, int, int, int],
                hunk_index: int, max_seq_len: int, max_context_lines: int) -> tuple[dict | None, dict]:
    buggy_lines = file_item["buggy"].splitlines()
    fixed_lines = file_item["fixed"].splitlines()
    a0, a1, b0, b1 = group

    for context in range(max_context_lines, -1, -1):
        old_start = max(0, a0 - context)
        old_end = min(len(buggy_lines), a1 + context)
        new_start = max(0, b0 - context)
        new_end = min(len(fixed_lines), b1 + context)
        old_window = "\n".join(buggy_lines[old_start:old_end])
        new_window = "\n".join(fixed_lines[new_start:new_end])
        prompt = (
            f"REPOSITORY: {row.get('repo', 'unknown')}\n"
            f"FILE: {file_item['path']}\n"
            f"REPAIR THE COMPLETE CHANGED REGION. Preserve surrounding behavior.\n"
            f"BUGGY WINDOW (lines {old_start + 1}-{old_end}):\n"
            f"{old_window}\n"
            f"FIXED WINDOW:\n"
        )
        token_count = len(prompt.encode("utf-8")) + len(new_window.encode("utf-8")) + 1
        if token_count <= max_seq_len:
            task_seed = f"{row['task_id']}:{file_item['path']}:{hunk_index}:{old_start}:{old_end}:{new_start}:{new_end}"
            example = {
                "task_id": hashlib.sha256(task_seed.encode()).hexdigest()[:20],
                "source_task_id": row["task_id"],
                "repo": row.get("repo", "unknown"),
                "commit": row["commit"],
                "parent": row.get("parent"),
                "path": file_item["path"],
                "input": prompt,
                "target": new_window,
                "verification": row.get("verification", {}),
                "window": {
                    "hunk_index": hunk_index,
                    "buggy_changed_lines": [a0 + 1, a1],
                    "fixed_changed_lines": [b0 + 1, b1],
                    "buggy_window_lines": [old_start + 1, old_end],
                    "fixed_window_lines": [new_start + 1, new_end],
                    "context_lines_each_side": context,
                    "token_count_utf8_bytes_plus_eos": token_count,
                    "max_seq_len": max_seq_len,
                },
            }
            return example, {"accepted": True, "context_lines": context, "tokens": token_count}
    return None, {
        "accepted": False,
        "reason": "complete_changed_region_exceeds_context_even_without_context",
        "minimum_context_tokens": (
            len((f"REPOSITORY: {row.get('repo', 'unknown')}\nFILE: {file_item['path']}\n"
                 "REPAIR THE COMPLETE CHANGED REGION. Preserve surrounding behavior.\n"
                 f"BUGGY WINDOW (lines {a0 + 1}-{a1}):\n"
                 + "\n".join(buggy_lines[a0:a1]) + "\nFIXED WINDOW:\n").encode("utf-8"))
            + len("\n".join(fixed_lines[b0:b1]).encode("utf-8")) + 1
        ),
        "max_seq_len": max_seq_len,
    }


def build(input_path: Path, output_path: Path, report_path: Path,
          max_seq_len: int, max_context_lines: int, merge_gap: int) -> dict:
    rows = read_jsonl(input_path)
    accepted, audit = [], []
    for row in rows:
        if row.get("status") == "VERIFIED":
            raise ValueError("Input must be converted SFT JSONL, not raw mining records")
        if not row.get("commit") or not row.get("task_id"):
            raise ValueError("Each SFT row must include task_id and commit")
        for file_item in [{"path": row.get("path", ""), "buggy": None, "fixed": None}]:
            pass
        buggy = row.get("input", "")
        marker = "\nFIXED CODE:\n"
        if "BUGGY CODE:\n" not in buggy or marker not in buggy:
            raise ValueError(f"Unexpected SFT input format for {row['task_id']}")
        before = buggy.split("BUGGY CODE:\n", 1)[1].split(marker, 1)[0]
        fixed = row.get("target", "")
        source = {"path": row.get("path", ""), "buggy": before, "fixed": fixed}
        groups = changed_groups(before.splitlines(), fixed.splitlines(), merge_gap)
        if not groups:
            audit.append({"task_id": row["task_id"], "accepted": False, "reason": "no_source_diff"})
            continue
        for index, group in enumerate(groups, 1):
            example, result = make_window(row, source, group, index, max_seq_len, max_context_lines)
            audit.append({"task_id": row["task_id"], "hunk_index": index, **result})
            if example:
                accepted.append(example)

    write_jsonl(output_path, accepted)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "format": "zyrquen.real_repair_window_sft.v1",
        "source": str(input_path),
        "source_sha256": sha256_file(input_path),
        "output": str(output_path),
        "output_sha256": sha256_file(output_path),
        "max_seq_len": max_seq_len,
        "max_context_lines": max_context_lines,
        "merge_gap_lines": merge_gap,
        "source_examples": len(rows),
        "hunks_total": len(audit),
        "accepted_windows": len(accepted),
        "rejected_windows": sum(not item["accepted"] for item in audit),
        "commit_count": len({item["commit"] for item in accepted}),
        "commit_ids": sorted({item["commit"] for item in accepted}),
        "audit": audit,
        "training_status": "WINDOWS_PREPARED_NOT_TRAINED",
    }
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {key: value for key, value in report.items() if key != "audit"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--max-seq-len", type=int, default=2048)
    parser.add_argument("--max-context-lines", type=int, default=24)
    parser.add_argument("--merge-gap-lines", type=int, default=24)
    args = parser.parse_args()
    result = build(Path(args.input), Path(args.output), Path(args.report),
                   args.max_seq_len, args.max_context_lines, args.merge_gap_lines)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
