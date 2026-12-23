import hashlib
import re
from pathlib import Path

TEST_PARTS = {"tests", "test", "testing"}
NOISE_SUFFIXES = {".md", ".rst", ".txt", ".toml", ".cfg", ".ini",
                  ".yaml", ".yml", ".json"}
MAX_DIFF_LINES = 200
MIN_DIFF_LINES = 1

def _is_test_path(path):
    parts = set(Path(path).parts)
    name = Path(path).name
    return bool(parts & TEST_PARTS) or name.startswith("test_")

def _diff_lines(patch):
    added = removed = 0
    for line in patch.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return added, removed

def _normalized_patch_hash(row):
    body = []
    for line in row["patch"].splitlines():
        if line.startswith(("---", "+++", "@@")):
            continue
        body.append(re.sub(r"\s+", " ", line).strip())
    return hashlib.sha256(
        (row["path"] + "\0" + "\n".join(body)).encode()).hexdigest()

def filter_pairs(rows):
    kept = []
    counts = {"input": len(rows), "kept": 0,
              "dropped_duplicate": 0, "dropped_test_file": 0,
              "dropped_noise_file": 0, "dropped_whitespace_only": 0,
              "dropped_too_large_diff": 0, "dropped_empty_diff": 0}
    seen_content = set()
    seen_patch = set()
    for row in rows:
        path = row["path"]
        if Path(path).suffix.lower() in NOISE_SUFFIXES:
            counts["dropped_noise_file"] += 1
            continue
        if _is_test_path(path):
            counts["dropped_test_file"] += 1
            continue
        added, removed = _diff_lines(row["patch"])
        if added + removed < MIN_DIFF_LINES:
            counts["dropped_empty_diff"] += 1
            continue
        if added + removed > MAX_DIFF_LINES:
            counts["dropped_too_large_diff"] += 1
            continue
        if (re.sub(r"\s+", "", row["before"])
                == re.sub(r"\s+", "", row["after"])):
            counts["dropped_whitespace_only"] += 1
            continue
        content_key = (path, row["before_sha256"], row["after_sha256"])
        patch_key = _normalized_patch_hash(row)
        if content_key in seen_content or patch_key in seen_patch:
            counts["dropped_duplicate"] += 1
            continue
        seen_content.add(content_key)
        seen_patch.add(patch_key)
        row = dict(row)
        row["diff_added"] = added
        row["diff_removed"] = removed
        kept.append(row)
    counts["kept"] = len(kept)
    return kept, counts
