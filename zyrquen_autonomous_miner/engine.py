"""End-to-end orchestrator for ZYRQUEN Autonomous Repair Miner v8.

Connects:
- Durable SQLite WAL background queue (`MinerQueueStore`)
- Hardened Docker sandbox verification (`--network=none`, fail-closed `BLOCKED`)
- Deduplication & zero-leakage `train` / `validation` / `unseen` splitting
- Append-only immutable checkpoints + SHA-256 dataset manifests
- Reuses proven diff/classification/SEARCH-REPLACE helpers from `tools/zyrquen_repair_miner_v7.py`
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import hashlib
import json
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set

from .connectors import get_connector_status, redact_secrets
from .dedup_split import (
    DEFAULT_LOCKED_HELDOUT,
    build_repair_task,
    deduplicate_tasks,
    split_tasks_no_leakage,
)
from .queue_store import MinerQueueStore
from .sandbox import check_docker_sandbox, run_pytest_in_docker_sandbox

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "tools"))

import zyrquen_repair_miner_v7 as v7  # noqa: E402

SCHEMA_VERSION = "zyrquen.autonomous_miner.v8"


def _utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_jsonl_with_sha256(path: Path, rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    path.write_text(text, encoding="utf-8")
    digest = _sha256_file(path)
    sha_path = path.with_suffix(path.suffix + ".sha256")
    sha_path.write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return {
        "file": path.name,
        "path": str(path),
        "rows": len(rows),
        "sha256": digest,
        "sha256_file": str(sha_path),
    }


def _verify_one_in_docker(
    repo: Path,
    cand: Dict[str, Any],
    *,
    docker_bin: str,
    image: str,
    timeout: int,
    skip_regression: bool,
    parallel_pairs: bool,
    require_digest: bool,
) -> Dict[str, Any]:
    sha = cand["commit_sha"]
    parent = cand["parent_sha"]
    subject = cand["subject"]
    modified_src: List[str] = cand["modified_source_files"]
    added_src: List[str] = cand["added_source_files"]
    src_files: List[str] = cand["source_files"]
    tst_files: List[str] = cand["test_files"]
    runnable_tests: List[str] = cand["runnable_tests"]

    if not runnable_tests:
        return {
            "status": "UNVERIFIED",
            "reason": "no_runnable_test_files",
            "repo": repo.name,
            "commit_sha": sha,
            "subject": subject,
            "tasks": [],
        }

    diff_proc = v7.run_cmd(["git", "-C", str(repo), "diff", parent, sha, "--", *src_files], timeout=60)
    src_diff = diff_proc.stdout if diff_proc.returncode == 0 else ""
    sym_info = v7.extract_diff_symbol_info(src_diff, src_files, added_src)
    repo_top_pkgs = v7.detect_repo_top_packages(repo, sha) | v7.detect_repo_top_packages(repo, parent)

    dir_a = Path(tempfile.mkdtemp(prefix="zyrq_v8_A_"))
    dir_b = Path(tempfile.mkdtemp(prefix="zyrq_v8_B_"))
    try:
        if not (v7.extract_commit_tree(repo, parent, dir_a) and v7.extract_commit_tree(repo, sha, dir_b)):
            return {
                "status": "BLOCKED",
                "reason": "git_archive_failed",
                "repo": repo.name,
                "commit_sha": sha,
                "subject": subject,
                "tasks": [],
            }

        # Overlay commit's test files onto parent tree (dir_a)
        for rel in tst_files:
            src_fp = dir_b / rel
            if src_fp.exists():
                dst_fp = dir_a / rel
                dst_fp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_fp, dst_fp)

        def _run_dir(ws: Path, files: Sequence[str]) -> Dict[str, Any]:
            return run_pytest_in_docker_sandbox(
                docker_bin=docker_bin,
                image=image,
                workspace=ws,
                test_files=files,
                timeout=timeout,
                require_digest=require_digest,
            )

        if parallel_pairs:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                fa = pool.submit(_run_dir, dir_a, runnable_tests)
                fb = pool.submit(_run_dir, dir_b, runnable_tests)
                raw_a = fa.result()
                raw_b = fb.result()
        else:
            raw_a = _run_dir(dir_a, runnable_tests)
            raw_b = _run_dir(dir_b, runnable_tests)

        eval_a = v7.evaluate_test_outcome(
            raw_a,
            new_symbols=sym_info["new_symbols"],
            added_file_stems=sym_info["added_file_stems"],
            repo_top_pkgs=repo_top_pkgs,
        )
        eval_b = v7.evaluate_test_outcome(
            raw_b,
            new_symbols=set(),
            added_file_stems=set(),
            repo_top_pkgs=repo_top_pkgs,
        )
        change_kind = v7.classify_change_kind(subject, added_src, modified_src, eval_a["failure_kinds"])

        if eval_a["outcome"] == "TIMEOUT" or eval_b["outcome"] == "TIMEOUT":
            return {
                "status": "FAILED",
                "transient": True,
                "reason": "sandbox_timeout",
                "repo": repo.name,
                "commit_sha": sha,
                "subject": subject,
                "tasks": [],
            }
        if eval_b["outcome"] == "ENV_BLOCKED" or eval_a["outcome"] == "ENV_BLOCKED":
            return {
                "status": "BLOCKED",
                "reason": "sandbox_env_blocked:" + ",".join(
                    (eval_b["details"] if eval_b["outcome"] == "ENV_BLOCKED" else eval_a["details"]) or ["env_error"]
                ),
                "repo": repo.name,
                "commit_sha": sha,
                "subject": subject,
                "tasks": [],
            }
        if eval_b["outcome"] != "PASS":
            return {
                "status": "FAILED",
                "reason": "tests_still_fail_after_fix",
                "repo": repo.name,
                "commit_sha": sha,
                "subject": subject,
                "tasks": [],
            }
        if eval_a["outcome"] == "PASS":
            return {
                "status": "UNVERIFIED",
                "reason": "tests_already_pass_before_fix",
                "repo": repo.name,
                "commit_sha": sha,
                "subject": subject,
                "tasks": [],
            }

        before_text = raw_a["log"] + "\n" + "\n".join(raw_a.get("msgs", {}).values())
        linked_symbols = sorted(s for s in sym_info["all_symbols"] if s in before_text)
        if not linked_symbols:
            return {
                "status": "UNVERIFIED",
                "reason": "failure_not_linked_to_diff",
                "repo": repo.name,
                "commit_sha": sha,
                "subject": subject,
                "tasks": [],
            }

        # Reject feature additions / non-bug commits from VERIFIED dataset
        if eval_a["outcome"] == "FAIL_NEW_SYMBOL" or change_kind in ("likely_feature", "refactor_or_docs"):
            return {
                "status": "UNVERIFIED",
                "reason": f"non_bug_change_kind:{change_kind}",
                "repo": repo.name,
                "commit_sha": sha,
                "subject": subject,
                "tasks": [],
            }
        if not any(k in ("assertion", "runtime_error") for k in eval_a["failure_kinds"]):
            return {
                "status": "UNVERIFIED",
                "reason": "unknown_failure_kind",
                "repo": repo.name,
                "commit_sha": sha,
                "subject": subject,
                "tasks": [],
            }

        # Sibling regression checks inside Docker sandbox
        reg_info: Dict[str, Any] = {"checked": not skip_regression, "files": [], "newly_failing": []}
        if not skip_regression:
            sibs: Set[str] = set()
            for t in runnable_tests:
                d = (dir_b / t).parent
                if not d.exists():
                    continue
                for p in sorted(d.glob("test_*.py"))[:6]:
                    rp = str(p.relative_to(dir_b))
                    if rp not in tst_files:
                        sibs.add(rp)
            sib_list = sorted(sibs)[:6]
            reg_info["files"] = sib_list
            if sib_list:
                if parallel_pairs:
                    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                        fsa = pool.submit(_run_dir, dir_a, sib_list)
                        fsb = pool.submit(_run_dir, dir_b, sib_list)
                        sa = fsa.result()
                        sb = fsb.result()
                else:
                    sa = _run_dir(dir_a, sib_list)
                    sb = _run_dir(dir_b, sib_list)
                if sa["timeout"] or sb["timeout"]:
                    return {
                        "status": "FAILED",
                        "transient": True,
                        "reason": "regression_timeout",
                        "repo": repo.name,
                        "commit_sha": sha,
                        "subject": subject,
                        "tasks": [],
                    }
                newly_failing = [
                    k for k, v in sa["results"].items()
                    if v == "PASS" and sb["results"].get(k) != "PASS"
                ]
                reg_info["newly_failing"] = newly_failing
                if newly_failing:
                    return {
                        "status": "FAILED",
                        "reason": "regression_in_sibling_tests",
                        "repo": repo.name,
                        "commit_sha": sha,
                        "subject": subject,
                        "regression_tests": reg_info,
                        "tasks": [],
                    }

        tasks: List[Dict[str, Any]] = []
        for rel in modified_src:
            b_bytes = v7.git_show_bytes(repo, parent, rel)
            a_bytes = v7.git_show_bytes(repo, sha, rel)
            if b_bytes is None or a_bytes is None:
                continue
            try:
                bt = b_bytes.decode("utf-8")
                at = a_bytes.decode("utf-8")
            except UnicodeDecodeError:
                continue
            blocks = v7.build_search_replace_blocks(bt, at)
            reconstructed, rt_ok = v7.apply_search_replace_blocks(bt, blocks)
            rt_exact = rt_ok and (reconstructed == at)
            if not rt_exact:
                continue
            sr_text = v7.format_search_replace(blocks)
            file_diff_proc = v7.run_cmd(["git", "-C", str(repo), "diff", parent, sha, "--", rel], timeout=30)
            file_diff = file_diff_proc.stdout if file_diff_proc.returncode == 0 else ""
            leak = v7.detect_fix_in_comment(bt, at)
            tasks.append(
                build_repair_task(
                    repo=repo.name,
                    commit_sha=sha,
                    parent_sha=parent,
                    date=cand.get("date", ""),
                    subject=subject,
                    source_path=rel,
                    original_code=bt,
                    repair_code=at,
                    unified_diff=file_diff,
                    search_replace=sr_text,
                    roundtrip_ok=rt_exact,
                    fix_in_comment=leak,
                    expected_behavior={
                        "failing_test_ids": eval_a["failing_ids"],
                        "failure_kinds": eval_a["failure_kinds"],
                        "failure_excerpt": redact_secrets(before_text)[:1000],
                        "linked_symbols": linked_symbols,
                        "verification_level": "DOCKER_SANDBOX_FAIL_BEFORE_PASS_AFTER",
                    },
                    regression_tests=reg_info,
                    sandbox_evidence={
                        "mode": "docker_sandbox",
                        "network": "none",
                        "read_only": True,
                        "image": image,
                        "before_rc": raw_a["rc"],
                        "after_rc": raw_b["rc"],
                        "after_passing_count": eval_b["passing_count"],
                    },
                )
            )

        if not tasks:
            return {
                "status": "UNVERIFIED",
                "reason": "no_roundtrip_verified_patch_tasks",
                "repo": repo.name,
                "commit_sha": sha,
                "subject": subject,
                "tasks": [],
            }
        return {
            "status": "VERIFIED",
            "reason": "docker_sandbox_verified_fail_before_pass_after",
            "repo": repo.name,
            "commit_sha": sha,
            "subject": subject,
            "change_kind": change_kind,
            "tasks": tasks,
        }
    finally:
        shutil.rmtree(dir_a, ignore_errors=True)
        shutil.rmtree(dir_b, ignore_errors=True)


def run_autonomous_mining(
    *,
    repo: Path,
    output_dir: Path,
    image: str,
    max_commits: int = 500,
    limit: int = 40,
    timeout_seconds: int = 180,
    workers: int = 1,
    skip_regression: bool = False,
    require_digest: bool = True,
    locked_heldout: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Run the full durable mining pipeline. Strictly returns BLOCKED if Docker is absent."""
    t0 = time.monotonic()
    repo = Path(repo).resolve()
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    db_path = output_dir / "miner_queue.sqlite3"
    ckpt_dir = output_dir / "checkpoints"
    store = MinerQueueStore(db_path)

    # 1. Fail-closed sandbox check BEFORE touching git history or claiming tasks
    sandbox_status = check_docker_sandbox(image=image, require_digest=require_digest)
    if not sandbox_status["ok"]:
        store.log_event(
            "sandbox_blocked",
            f"Docker sandbox unavailable: {sandbox_status['reason']}",
            level="ERROR",
            meta=sandbox_status,
        )
        manifest = {
            "schema": SCHEMA_VERSION,
            "generated_utc": _utc_now(),
            "status": "BLOCKED",
            "blocked_reason": sandbox_status["reason"],
            "sandbox": sandbox_status,
            "repo": str(repo),
            "verified_tasks": 0,
            "counts": {"VERIFIED": 0, "BLOCKED": 1},
            "connectors": get_connector_status(),
            "constraints": {
                "read_only_repo": True,
                "mock_or_simulated_tests_used": False,
                "host_fallback_used": False,
                "training_executed": False,
                "git_push_executed": False,
                "git_merge_executed": False,
                "approval_gate_modified": False,
                "overwrite_existing_checkpoints": False,
            },
        }
        ckpt_info = store.write_checkpoint(ckpt_dir, manifest)
        manifest["checkpoint"] = ckpt_info
        manifest_path = output_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        manifest_sha = _sha256_file(manifest_path)
        (output_dir / "manifest.json.sha256").write_text(f"{manifest_sha}  manifest.json\n", encoding="utf-8")
        manifest["manifest_path"] = str(manifest_path)
        manifest["manifest_sha256"] = manifest_sha
        return manifest

    if not (repo / ".git").exists():
        store.log_event("repo_blocked", f"Not a git repository: {repo}", level="ERROR")
        return {
            "schema": SCHEMA_VERSION,
            "status": "BLOCKED",
            "blocked_reason": "not_a_git_repository",
            "repo": str(repo),
            "verified_tasks": 0,
        }

    # 2. Recover stale/crashed RUNNING jobs from prior runs
    recovery = store.recover_stale_jobs()

    # 3. Discover real git fix candidates with runnable tests & enqueue durably
    cands: List[Dict[str, Any]] = []
    for cand in v7.iter_candidates(
        repo,
        max_commits=max_commits,
        min_src=1,
        max_src=5,
        require_tests=True,
        require_fix_subject=True,
    ):
        cands.append(cand)
        if limit and len(cands) >= limit:
            break
    enqueue_stats = store.enqueue_jobs(cands, repo_name=repo.name)

    # 4. Process queue concurrently across bounded workers with retries
    num_workers = max(1, min(8, int(workers)))
    parallel_pairs = num_workers >= 2
    stop_event = threading.Event()

    def _worker_loop(wid: str) -> None:
        while not stop_event.is_set():
            job = store.claim_next(wid, lease_seconds=max(120.0, float(timeout_seconds) * 2.5))
            if job is None:
                break
            try:
                res = _verify_one_in_docker(
                    repo,
                    job["payload"],
                    docker_bin=str(sandbox_status["docker_bin"]),
                    image=image,
                    timeout=timeout_seconds,
                    skip_regression=skip_regression,
                    parallel_pairs=parallel_pairs,
                    require_digest=require_digest,
                )
            except Exception as exc:
                store.retry_or_fail(job["job_id"], redact_secrets(str(exc)), transient=True)
                continue
            if res.get("transient"):
                store.retry_or_fail(job["job_id"], str(res.get("reason", "transient")), transient=True)
            else:
                store.complete_job(job["job_id"], str(res["status"]), res)

    with concurrent.futures.ThreadPoolExecutor(max_workers=num_workers) as pool:
        futs = [pool.submit(_worker_loop, f"worker-{i + 1}") for i in range(num_workers)]
        for f in futs:
            f.result()

    # 5. Collect only VERIFIED tasks, deduplicate, and split without data leakage
    all_results = store.list_results()
    raw_verified_tasks: List[Dict[str, Any]] = []
    blocked_rows: List[Dict[str, Any]] = []
    for r in all_results:
        if r.get("status") == "VERIFIED":
            raw_verified_tasks.extend(r.get("tasks") or [])
        elif r.get("status") == "BLOCKED":
            blocked_rows.append(r)

    deduped_tasks, dedup_report = deduplicate_tasks(raw_verified_tasks)
    splits, leak_report = split_tasks_no_leakage(
        deduped_tasks,
        locked_heldout=locked_heldout if locked_heldout is not None else DEFAULT_LOCKED_HELDOUT,
    )

    datasets = {
        "verified_tasks": _write_jsonl_with_sha256(output_dir / "verified_tasks.jsonl", deduped_tasks),
        "verified_train": _write_jsonl_with_sha256(output_dir / "verified_train.jsonl", splits["train"]),
        "verified_validation": _write_jsonl_with_sha256(output_dir / "verified_validation.jsonl", splits["validation"]),
        "verified_unseen": _write_jsonl_with_sha256(output_dir / "verified_unseen.jsonl", splits["unseen"]),
        "blocked_tasks": _write_jsonl_with_sha256(output_dir / "blocked_tasks.jsonl", blocked_rows),
        "all_candidates": _write_jsonl_with_sha256(output_dir / "all_candidates.jsonl", all_results),
    }

    counts = store.get_counts()
    manifest = {
        "schema": SCHEMA_VERSION,
        "generated_utc": _utc_now(),
        "status": "COMPLETE",
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "repo": str(repo),
        "sandbox": sandbox_status,
        "recovery": recovery,
        "enqueue": enqueue_stats,
        "queue_counts": counts,
        "counts": {
            "VERIFIED": len(deduped_tasks),
            "BLOCKED": len(blocked_rows),
            "FAILED": counts.get("FAILED", 0),
            "UNVERIFIED": counts.get("UNVERIFIED", 0),
            "DEAD_LETTER": counts.get("DEAD_LETTER", 0),
        },
        "verified_tasks": len(deduped_tasks),
        "deduplication": dedup_report,
        "leakage_and_split": leak_report,
        "datasets": datasets,
        "connectors": get_connector_status(),
        "constraints": {
            "read_only_repo": True,
            "mock_or_simulated_tests_used": False,
            "host_fallback_used": False,
            "training_executed": False,
            "git_push_executed": False,
            "git_merge_executed": False,
            "approval_gate_modified": False,
            "overwrite_existing_checkpoints": False,
        },
    }
    ckpt_info = store.write_checkpoint(ckpt_dir, manifest)
    manifest["checkpoint"] = ckpt_info
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    manifest_sha = _sha256_file(manifest_path)
    (output_dir / "manifest.json.sha256").write_text(f"{manifest_sha}  manifest.json\n", encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    manifest["manifest_sha256"] = manifest_sha
    return manifest
