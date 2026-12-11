#!/usr/bin/env python3
"""ZYRQUEN Ω∞ Self-Repair Training Pack.

This module is intentionally fail-closed. It mines only evidence-backed repair
pairs from real git history, never invents a repair pair, and refuses training
until authorization, GPU, context, dataset, and integrity gates all pass.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Iterable

SCHEMA = "zyrquen.omega.self-repair-training.v1"
MAX_CONTEXT = 256


def canonical_sha(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(args: list[str], cwd: Path | None = None, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)


def _git(repo: Path, *args: str, timeout: int = 60) -> str:
    p = _run(["git", *args], cwd=repo, timeout=timeout)
    if p.returncode:
        raise RuntimeError(f"git failed in {repo}: {p.stderr.strip()[:500]}")
    return p.stdout.strip()


def authorization_snapshot(*, requested_context: int, require_gpu: bool = True, env: dict[str, str] | None = None) -> dict[str, Any]:
    e = env or os.environ
    ticket = str(e.get("ZYRQUEN_TRAINING_TICKET", "")).strip()
    admin = str(e.get("ZYRQUEN_ADMIN_APPROVED", "")).strip().lower() == "true"
    merged = str(e.get("ZYRQUEN_PR_MERGED", "")).strip().lower() == "true"
    context_ok = int(requested_context) <= MAX_CONTEXT
    gpu_available = False
    gpu_detail = "not checked"
    if require_gpu:
        try:
            import torch  # type: ignore
            gpu_available = bool(torch.cuda.is_available())
            gpu_detail = str(torch.cuda.get_device_name(0)) if gpu_available else "CUDA unavailable"
        except Exception as exc:
            gpu_detail = f"GPU check unavailable: {exc}"
    else:
        gpu_available, gpu_detail = True, "GPU not required"
    checks = {
        "pr_merged": merged,
        "training_ticket_present": bool(ticket),
        "admin_approved": admin,
        "context_within_governance": context_ok,
        "gpu_available": gpu_available,
    }
    return {
        "status": "AUTHORIZED" if all(checks.values()) else "BLOCKED",
        "checks": checks,
        # Raw ticket values must never be returned in status output.
        "requested_context": int(requested_context),
        "max_context": MAX_CONTEXT,
        "gpu_detail": gpu_detail,
    }


def _archive(repo: Path, commit: str, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    p1 = subprocess.Popen(["git", "archive", "--format=tar", commit], cwd=repo, stdout=subprocess.PIPE)
    p2 = subprocess.Popen(["tar", "-xf", "-", "-C", str(target)], stdin=p1.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert p1.stdout is not None
    p1.stdout.close()
    _, err = p2.communicate(timeout=120)
    rc = p1.wait()
    if rc or p2.returncode:
        raise RuntimeError(f"could not archive {commit}: {err[:400]}")


def verify_commit_pair(repo: Path, parent: str, child: str, test_command: str, timeout: int = 120) -> dict[str, Any]:
    command = shlex.split(test_command)
    if not command:
        return {"verified": False, "reason": "missing_test_command"}
    with tempfile.TemporaryDirectory(prefix="zyrquen_pair_") as td:
        root = Path(td)
        before, after = root / "before", root / "after"
        _archive(repo, parent, before)
        _archive(repo, child, after)
        results = {}
        for label, cwd in (("before", before), ("after", after)):
            try:
                p = _run(command, cwd=cwd, timeout=timeout)
                results[label] = {"returncode": p.returncode, "passed": p.returncode == 0, "stdout": p.stdout[-4000:], "stderr": p.stderr[-4000:]}
            except subprocess.TimeoutExpired:
                results[label] = {"returncode": None, "passed": False, "timed_out": True}
        verified = not results["before"]["passed"] and results["after"]["passed"]
        return {"verified": verified, "test_command": command, "results": results}


def mine_repository(repo_path: str | Path, *, test_command: str, max_commits: int = 50, timeout: int = 120) -> dict[str, Any]:
    repo = Path(repo_path).resolve()
    if not (repo / ".git").exists():
        raise ValueError(f"not a git repository: {repo}")
    commits = _git(repo, "rev-list", "--max-count", str(max_commits), "--all").splitlines()
    pairs: list[dict[str, Any]] = []
    examined = 0
    for child in commits:
        parents = _git(repo, "rev-list", "--parents", "-n", "1", child).split()
        if len(parents) < 2:
            continue
        parent = parents[1]
        changed = _git(repo, "diff", "--name-only", parent, child).splitlines()
        py_changed = [p for p in changed if p.endswith(".py")]
        if not py_changed:
            continue
        examined += 1
        verification = verify_commit_pair(repo, parent, child, test_command, timeout)
        if not verification.get("verified"):
            continue
        diff = _git(repo, "diff", "--binary", parent, child, "--", *py_changed)
        pair = {
            "schema": "zyrquen.verified-repair-pair.v1",
            "repo": str(repo),
            "parent_commit": parent,
            "child_commit": child,
            "changed_files": py_changed,
            "diff": diff,
            "diff_sha256": hashlib.sha256(diff.encode()).hexdigest(),
            "verification": verification,
        }
        pair["pair_sha256"] = canonical_sha({k: pair[k] for k in ("repo", "parent_commit", "child_commit", "changed_files", "diff_sha256")})
        pairs.append(pair)
    return {"repo": str(repo), "commits_seen": len(commits), "candidate_commits": examined, "verified_pairs": pairs}


def split_pairs(pairs: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out = {"train": [], "validation": [], "unseen": []}
    seen: set[str] = set()
    for pair in sorted(pairs, key=lambda x: x["pair_sha256"]):
        signature = canonical_sha({"changed_files": pair["changed_files"], "diff": pair["diff"]})
        if signature in seen:
            continue
        seen.add(signature)
        bucket = int(signature[:8], 16) % 10
        split = "unseen" if bucket == 0 else "validation" if bucket in (1, 2) else "train"
        item = dict(pair)
        item["split"] = split
        item["leakage_key"] = signature
        out[split].append(item)
    return out


def write_dataset(splits: dict[str, list[dict[str, Any]]], output_dir: str | Path, source_manifests: list[dict[str, Any]]) -> dict[str, Any]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, Any]] = {}
    for split, rows in splits.items():
        path = out / f"{split}.jsonl"
        with path.open("w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        files[path.name] = {"records": len(rows), "sha256": file_sha256(path)}
    leakage = len(set(r["leakage_key"] for rows in splits.values() for r in rows)) != sum(len(v) for v in splits.values())
    manifest = {
        "schema": "zyrquen.verified-repair-dataset.v1",
        "created_at": int(time.time()),
        "files": files,
        "source_manifests": source_manifests,
        "counts": {k: len(v) for k, v in splits.items()},
        "leakage_detected": leakage,
    }
    manifest["manifest_sha256"] = canonical_sha(manifest)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def run_training(*, dataset_manifest: str | Path, requested_context: int, require_gpu: bool = True) -> dict[str, Any]:
    auth = authorization_snapshot(requested_context=requested_context, require_gpu=require_gpu)
    if auth["status"] != "AUTHORIZED":
        return {"status": "BLOCKED", "training_executed": False, "authorization": auth}
    manifest = json.loads(Path(dataset_manifest).read_text(encoding="utf-8"))
    if manifest.get("leakage_detected") or not manifest.get("counts", {}).get("train") or not manifest.get("counts", {}).get("unseen"):
        return {"status": "BLOCKED", "training_executed": False, "reason": "verified non-leaking train and unseen pairs are required", "manifest": manifest}
    # A real model backend must be explicitly supplied and versioned; do not
    # turn a language-model trainer into a self-repair claim implicitly.
    return {"status": "BLOCKED", "training_executed": False, "reason": "repair trainer backend is not configured; no fake training run was started", "authorization": auth, "manifest_sha256": manifest.get("manifest_sha256")}


def readiness(*, repos: list[dict[str, str]], requested_context: int, require_gpu: bool = True) -> dict[str, Any]:
    auth = authorization_snapshot(requested_context=requested_context, require_gpu=require_gpu)
    repo_checks = [{"path": str(Path(r["path"]).resolve()), "test_command": r.get("test_command", ""), "exists": Path(r["path"]).exists()} for r in repos]
    return {"schema": SCHEMA, "status": "READY" if auth["status"] == "AUTHORIZED" and all(x["exists"] for x in repo_checks) else "NOT_READY", "authorization": auth, "repositories": repo_checks, "training_execution": "NOT_RUN"}


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("readiness")
    p.add_argument("--context", type=int, default=256)
    p.add_argument("--cpu", action="store_true")
    p.add_argument("--repo", action="append", default=[], help="PATH::TEST_COMMAND")
    m = sub.add_parser("mine")
    m.add_argument("repo")
    m.add_argument("--test-command", required=True)
    m.add_argument("--max-commits", type=int, default=50)
    m.add_argument("--output", required=True)
    args = ap.parse_args()
    if args.command == "readiness":
        repos = [{"path": x.split("::", 1)[0], "test_command": x.split("::", 1)[1] if "::" in x else ""} for x in args.repo]
        print(json.dumps(readiness(repos=repos, requested_context=args.context, require_gpu=not args.cpu), indent=2, ensure_ascii=False))
        return 0
    result = mine_repository(args.repo, test_command=args.test_command, max_commits=args.max_commits)
    splits = split_pairs(result["verified_pairs"])
    manifest = write_dataset(splits, args.output, [{"repo": result["repo"], "commits_seen": result["commits_seen"], "verified_pairs": len(result["verified_pairs"])}])
    print(json.dumps({"mining": result, "dataset": manifest}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
