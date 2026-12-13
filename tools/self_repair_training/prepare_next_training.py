#!/usr/bin/env python3
"""Prepare the next Native training dataset from real Omega mining outputs.

Fail-closed guarantees:
- reads existing mining artifacts only; never clones, fetches, or fabricates pairs
- accepts only rows with status=VERIFIED and synthetic=false
- checks commit/patch uniqueness and repository-level split leakage
- never overwrites an existing run; writes a timestamped immutable directory
- writes manifest.json/train.jsonl/validation.jsonl/unseen.jsonl only when all gates pass
- otherwise writes readiness.json and exits with status 2
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = "zyrquen.native.verified-repair-dataset.v1"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def now_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(value, fh, indent=2, ensure_ascii=False, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def load_mining(root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    manifests: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for manifest_path in sorted(root.rglob("*_manifest.json")):
        try:
            value = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(value, dict):
                value["_path"] = str(manifest_path)
                manifests.append(value)
        except Exception as exc:
            errors.append(f"manifest {manifest_path}: {type(exc).__name__}: {exc}")
    for pair_path in sorted(root.rglob("*_pairs.jsonl")):
        try:
            for line_no, line in enumerate(pair_path.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue
                value = json.loads(line)
                if not isinstance(value, dict):
                    errors.append(f"pair {pair_path}:{line_no}: row is not an object")
                    continue
                value["_path"] = str(pair_path)
                rows.append(value)
        except Exception as exc:
            errors.append(f"pairs {pair_path}: {type(exc).__name__}: {exc}")
    return manifests, rows, errors


def normalise_verified(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    accepted: list[dict[str, Any]] = []
    errors: list[str] = []
    seen_commits: set[tuple[str, str]] = set()
    seen_patches: set[str] = set()
    for idx, row in enumerate(rows):
        status = str(row.get("status", "")).upper()
        if status != "VERIFIED":
            continue
        if row.get("synthetic") is True:
            errors.append(f"synthetic VERIFIED row rejected: {row.get('repo')}:{row.get('commit')}")
            continue
        repo = str(row.get("repo", "")).strip()
        commit = str(row.get("commit", "")).strip()
        parent = str(row.get("parent", "")).strip()
        files = row.get("files")
        if not repo or not commit or not parent or not isinstance(files, list) or not files:
            errors.append(f"incomplete VERIFIED row {idx} from {row.get('_path')}")
            continue
        patch = "\n".join(str(item.get("diff", "")) for item in files if isinstance(item, dict))
        if not patch.strip():
            errors.append(f"missing patch in VERIFIED row {repo}:{commit}")
            continue
        patch_sha = sha256_text(patch)
        key = (repo, commit)
        if key in seen_commits:
            errors.append(f"duplicate commit rejected: {repo}:{commit}")
            continue
        if patch_sha in seen_patches:
            errors.append(f"duplicate patch rejected: {repo}:{commit}:{patch_sha}")
            continue
        seen_commits.add(key)
        seen_patches.add(patch_sha)
        verification = {
            "status": "VERIFIED",
            "reason": row.get("reason"),
            "fail_to_pass": row.get("fail_to_pass"),
            "regression": row.get("regression"),
            "evidence": row.get("evidence"),
            "source_pair_file": row.get("_path"),
        }
        accepted.append({
            "repo": repo,
            "source_commit": commit,
            "parent_commit": parent,
            "subject": str(row.get("subject", "")),
            "diff": patch,
            "diff_sha256": patch_sha,
            "source_files": row.get("source_files", []),
            "test_files": row.get("test_files", []),
            "verification": verification,
            "source_pair_file": row.get("_path"),
        })
    return accepted, errors


def split_by_repo(rows: list[dict[str, Any]]) -> tuple[dict[str, list[dict[str, Any]]], str | None]:
    by_repo: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_repo[row["repo"]].append(row)
    repos = sorted(by_repo)
    if len(repos) < 3:
        return {"train": [], "validation": [], "unseen_test": []}, "at least 3 distinct repositories are required"
    # Deterministic repository holdout. The held-out repositories never occur in train.
    unseen_repo = repos[-1]
    validation_repo = repos[-2]
    splits = {
        "train": [r for repo in repos[:-2] for r in by_repo[repo]],
        "validation": list(by_repo[validation_repo]),
        "unseen_test": list(by_repo[unseen_repo]),
    }
    return splits, None


def write_dataset(output_root: Path, rows: list[dict[str, Any]], source_manifests: list[dict[str, Any]], source_errors: list[str]) -> dict[str, Any]:
    run_dir = output_root / f"native_training_{now_id()}"
    if run_dir.exists():
        raise RuntimeError(f"refusing to overwrite existing run: {run_dir}")
    splits, split_error = split_by_repo(rows)
    counts = {name: len(value) for name, value in splits.items()}
    repos = {name: sorted({r["repo"] for r in value}) for name, value in splits.items()}
    leakage = bool(set(repos["train"]) & set(repos["validation"]) or set(repos["train"]) & set(repos["unseen_test"]) or set(repos["validation"]) & set(repos["unseen_test"]))
    gates = {
        "verified_rows": len(rows) >= 6,
        "train_minimum": counts["train"] >= 3,
        "validation_minimum": counts["validation"] >= 1,
        "unseen_minimum": counts["unseen_test"] >= 1,
        "repository_split": split_error is None,
        "leakage_free": not leakage,
        "source_errors": not source_errors,
    }
    ready = all(gates.values())
    readiness = {
        "schema": SCHEMA,
        "status": "READY" if ready else "BLOCKED",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "source_root": str(output_root.parent),
        "counts": counts,
        "repositories": repos,
        "gates": gates,
        "split_error": split_error,
        "source_errors": source_errors,
        "source_manifest_count": len(source_manifests),
        "training_executed": False,
    }
    if not ready:
        output_root.mkdir(parents=True, exist_ok=True)
        atomic_json(output_root / "readiness.json", readiness)
        return {**readiness, "run_dir": None}

    run_dir.mkdir(parents=True)
    for split, values in splits.items():
        lines = "".join(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n" for value in values)
        atomic_text(run_dir / ("unseen.jsonl" if split == "unseen_test" else f"{split}.jsonl"), lines)
    hashes = {name: sha256_bytes((run_dir / name).read_bytes()) for name in ("train.jsonl", "validation.jsonl", "unseen.jsonl")}
    manifest = {
        **readiness,
        "status": "READY",
        "dataset_dir": str(run_dir),
        "files": hashes,
        "manifest_sha256": None,
        "training_authorization": "REQUIRED_SEPARATELY",
    }
    raw = json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True).encode("utf-8")
    manifest["manifest_sha256"] = sha256_bytes(raw)
    atomic_json(run_dir / "manifest.json", manifest)
    return {**manifest, "run_dir": str(run_dir)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mining-root", default="/content/drive/MyDrive/ZYRQUEN_REGISTRY/mining_store")
    ap.add_argument("--output-root", default="/content/drive/MyDrive/ZYRQUEN_R8_SELF_REPAIR/verified_repair_dataset")
    args = ap.parse_args()
    mining_root = Path(args.mining_root).expanduser().resolve()
    output_root = Path(args.output_root).expanduser().resolve()
    if not mining_root.is_dir():
        print(json.dumps({"status": "BLOCKED", "reason": "MINING_ROOT_MISSING", "path": str(mining_root)}, indent=2))
        return 2
    manifests, raw_rows, load_errors = load_mining(mining_root)
    rows, row_errors = normalise_verified(raw_rows)
    result = write_dataset(output_root, rows, manifests, load_errors + row_errors)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] == "READY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
