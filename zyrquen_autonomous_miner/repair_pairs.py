import difflib
import hashlib
import json
import os
import subprocess
from pathlib import Path

from .git_discovery import SOURCE_EXTENSIONS, discover


FORMAT = "zyrquen.miner.repair_pair.v1"
DEFAULT_MAX_FILE_BYTES = 256 * 1024


class ExtractionError(RuntimeError):
    pass


def _git_blob_size(repo, revision, path):
    spec = f"{revision}:{path}"
    result = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-s", spec],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode:
        return None
    try:
        return int(result.stdout.strip())
    except ValueError:
        raise ExtractionError("Git returned an invalid blob size")


def _git_bytes(repo, revision, path):
    # Use argv (never a shell); caller checks blob size before reading content.
    spec = f"{revision}:{path}"
    result = subprocess.run(
        ["git", "-C", str(repo), "show", spec],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        return None
    return result.stdout


def _decode_source(data, max_file_bytes):
    if data is None or len(data) > max_file_bytes or b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def extract_repair_pairs(repo, max_commits=100,
                         max_file_bytes=DEFAULT_MAX_FILE_BYTES):
    """Extract real parent/commit source pairs; never execute or verify patches."""
    repo = Path(repo).resolve()
    if max_file_bytes < 1:
        raise ValueError("max_file_bytes must be positive")

    candidates = discover(repo, max_commits=max_commits)
    rows = []
    counts = {
        "candidates_seen": len(candidates),
        "pairs_extracted": 0,
        "skipped_unsupported_extension": 0,
        "skipped_missing_version": 0,
        "skipped_binary_or_non_utf8": 0,
        "skipped_too_large": 0,
        "skipped_unchanged": 0,
    }

    for candidate in candidates:
        print("[EXTRACT]", candidate.commit[:8], candidate.subject[:70], flush=True)
        for path in candidate.changed_files:
            if Path(path).suffix.lower() not in SOURCE_EXTENSIONS:
                counts["skipped_unsupported_extension"] += 1
                continue

            before_size = _git_blob_size(repo, candidate.parent, path)
            after_size = _git_blob_size(repo, candidate.commit, path)
            if before_size is None or after_size is None:
                counts["skipped_missing_version"] += 1
                continue

            if before_size > max_file_bytes or after_size > max_file_bytes:
                counts["skipped_too_large"] += 1
                continue

            before_bytes = _git_bytes(repo, candidate.parent, path)
            after_bytes = _git_bytes(repo, candidate.commit, path)
            if before_bytes is None or after_bytes is None:
                counts["skipped_missing_version"] += 1
                continue

            before = _decode_source(before_bytes, max_file_bytes)
            after = _decode_source(after_bytes, max_file_bytes)
            if before is None or after is None:
                counts["skipped_binary_or_non_utf8"] += 1
                continue

            if before == after:
                counts["skipped_unchanged"] += 1
                continue

            patch = "".join(difflib.unified_diff(
                before.splitlines(keepends=True),
                after.splitlines(keepends=True),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
            ))
            pair_id = hashlib.sha256(
                f"{candidate.candidate_id}\0{path}".encode("utf-8")
            ).hexdigest()

            rows.append({
                "format": FORMAT,
                "pair_id": pair_id,
                "candidate_id": candidate.candidate_id,
                "commit": candidate.commit,
                "parent": candidate.parent,
                "subject": candidate.subject,
                "path": path,
                "before": before,
                "after": after,
                "patch": patch,
                "before_sha256": hashlib.sha256(before_bytes).hexdigest(),
                "after_sha256": hashlib.sha256(after_bytes).hexdigest(),
                "status": "UNVERIFIED",
                "verification": {
                    "tests_executed": False,
                    "patch_applied": False,
                    "reason": "Extraction only; no repair or test execution performed."
                }
            })
            counts["pairs_extracted"] += 1

    return rows, counts


def write_pairs_jsonl(rows, output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(output.suffix + ".tmp")

    with temp.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())

    os.replace(temp, output)
    return output
