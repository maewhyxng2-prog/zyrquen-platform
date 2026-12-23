#!/usr/bin/env python3
"""Connect an Omega verified-repair manifest to ZYRQUEN's Native Tier-2 trainer.

Fail-closed guarantees:
  1. Recomputes & verifies `manifest_sha256` and per-split (`train.jsonl`,
     `validation.jsonl`, `unseen.jsonl`) SHA-256 digests and record counts.
  2. Rejects leakage (`leakage_detected` or cross-split signature overlap) and
     empty `train` / `unseen` splits.
  3. Enforces Tier-2 governance (`ZYRQUEN_PR_MERGED`, `ZYRQUEN_TRAINING_TICKET`,
     `ZYRQUEN_ADMIN_APPROVED`, `requested_context <= 256`).
  4. Defaults to GPU (`pytorch_cuda`) and refuses silent CPU fallback
     (`WAITING_FOR_CUDA` / `BLOCKED`) unless `--cpu` (`allow_cpu=True`) is
     explicitly passed.
  5. Feeds verified examples into `verified_learning_queue` and calls
     `train_candidate_checkpoint_tier2(...)`.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

_THIS_FILE = Path(__file__).resolve()
_PROJECT_ROOT = _THIS_FILE.parents[2]
_PYTHON_CORE = _PROJECT_ROOT / "python_core"
for _p in (str(_PROJECT_ROOT), str(_PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from native_neural import probe_native_cuda_capability, resolve_native_training_backend  # noqa: E402
from tools.self_repair_training.omega_pack import (  # noqa: E402
    MAX_CONTEXT,
    authorization_snapshot,
    canonical_sha,
    verify_dataset_manifest,
)

SCHEMA = "zyrquen.native-training-adapter.v1"


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        rows.append(json.loads(s))
    return rows


def _format_repair_pair_text(row: dict[str, Any]) -> tuple[str, str]:
    repo_name = Path(str(row.get("repo") or "repo")).name
    files = ", ".join(row.get("changed_files") or [])
    parent = str(row.get("parent_commit") or "")[:12]
    prompt = f"REPAIR repo={repo_name} parent={parent} files=[{files}]"
    target = str(row.get("diff") or "").strip()
    return prompt, target


def _safe_auth_summary(auth: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": auth.get("status"),
        "checks": auth.get("checks") or {},
        "ticket_present": bool((auth.get("checks") or {}).get("training_ticket_present")),
        "requested_context": auth.get("requested_context"),
        "max_context": auth.get("max_context"),
        "gpu_detail": auth.get("gpu_detail"),
    }


def execute_adapter_training(
    *,
    manifest_path: str | Path,
    requested_context: int = 256,
    allow_cpu: bool = False,
    epochs: int = 4,
    seed: int = 42,
    dry_run: bool = False,
    record_db: bool = True,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    e = env if env is not None else dict(os.environ)
    mpath = Path(manifest_path).resolve()

    # 1. Verify manifest + split JSONL SHA-256 integrity
    verified = verify_dataset_manifest(mpath)
    if not verified.get("ok"):
        return {
            "schema": SCHEMA,
            "ok": False,
            "status": "BLOCKED",
            "reason": verified.get("reason") or "MANIFEST_VERIFICATION_FAILED",
            "training_executed": False,
            "fallback_to_cpu": False,
            "error": verified.get("error") or "Manifest verification failed.",
            "verification": verified,
        }

    manifest = verified["manifest"]
    manifest_dir = mpath.parent
    train_rows = _load_jsonl(manifest_dir / "train.jsonl")
    val_rows = _load_jsonl(manifest_dir / "validation.jsonl")
    unseen_rows = _load_jsonl(manifest_dir / "unseen.jsonl")

    if not train_rows or not unseen_rows:
        return {
            "schema": SCHEMA,
            "ok": False,
            "status": "BLOCKED",
            "reason": "EMPTY_VERIFIED_SPLITS",
            "training_executed": False,
            "fallback_to_cpu": False,
            "counts": {"train": len(train_rows), "validation": len(val_rows), "unseen": len(unseen_rows)},
            "error": "Blocked: non-empty verified train and unseen splits are required before training.",
        }

    # Verify zero cross-split leakage
    def _sig_set(rows: list[dict[str, Any]]) -> set[str]:
        return {
            str(r.get("leakage_key") or canonical_sha({"changed_files": r.get("changed_files"), "diff": r.get("diff")}))
            for r in rows
        }

    tr_sigs = _sig_set(train_rows)
    va_sigs = _sig_set(val_rows)
    un_sigs = _sig_set(unseen_rows)
    if (tr_sigs & va_sigs) or (tr_sigs & un_sigs) or (va_sigs & un_sigs):
        return {
            "schema": SCHEMA,
            "ok": False,
            "status": "BLOCKED",
            "reason": "CROSS_SPLIT_LEAKAGE_DETECTED",
            "training_executed": False,
            "fallback_to_cpu": False,
            "error": "Blocked: cross-split leakage detected between train/validation/unseen.",
        }

    # 2. Enforce Tier-2 governance checks (fail-closed)
    auth = authorization_snapshot(
        requested_context=requested_context,
        require_gpu=not allow_cpu,
        env=e,
    )
    gov_checks = {
        k: v
        for k, v in (auth.get("checks") or {}).items()
        if k != "gpu_available"
    }
    if not all(gov_checks.values()):
        return {
            "schema": SCHEMA,
            "ok": False,
            "status": "BLOCKED",
            "reason": "TIER2_AUTHORIZATION_FAILED",
            "training_executed": False,
            "fallback_to_cpu": False,
            "authorization": _safe_auth_summary(auth),
            "manifest_sha256": verified["manifest_sha256"],
            "error": "Blocked: missing ZYRQUEN_PR_MERGED, ZYRQUEN_TRAINING_TICKET, ZYRQUEN_ADMIN_APPROVED, or context exceeds 256.",
        }

    # 3. Hardware backend gate: PyTorch CUDA required unless explicit --cpu
    requested_backend = "pure_python" if allow_cpu else "pytorch_cuda"
    backend_res = resolve_native_training_backend(
        requested_backend,
        require_cuda=not allow_cpu,
        allow_cpu=allow_cpu,
    )
    if not backend_res.get("ok"):
        return {
            "schema": SCHEMA,
            "ok": False,
            "status": backend_res.get("status") or "WAITING_FOR_CUDA",
            "reason": backend_res.get("reason") or "CUDA_REQUIRED_NOT_AVAILABLE",
            "training_executed": False,
            "fallback_to_cpu": False,
            "backend": backend_res.get("backend"),
            "cuda_probe": backend_res.get("cuda_probe"),
            "authorization": _safe_auth_summary(auth),
            "manifest_sha256": verified["manifest_sha256"],
            "error": backend_res.get("error") or "Blocked: CUDA required and unavailable.",
        }

    if dry_run:
        return {
            "schema": SCHEMA,
            "ok": True,
            "status": "READY",
            "training_executed": False,
            "backend": backend_res["backend"],
            "device": backend_res.get("device"),
            "cuda_probe": backend_res.get("cuda_probe"),
            "authorization": _safe_auth_summary(auth),
            "manifest_sha256": verified["manifest_sha256"],
            "counts": {"train": len(train_rows), "validation": len(val_rows), "unseen": len(unseen_rows)},
        }

    # 4. Feed verified examples into verified_learning_queue & run real Tier-2 trainer
    from intelligence_workflow import (
        _now_iso,
        init_workflow_intelligence_schema,
        record_self_repair_pipeline_run,
        train_candidate_checkpoint_tier2,
    )
    from zyrquen_core import CHECKPOINT_DIR, get_db, init_db

    init_db()
    conn = get_db()
    try:
        init_workflow_intelligence_schema(conn)
        ts = _now_iso()
        inserted_counts = {"train": 0, "validation": 0, "unseen_test": 0}
        split_map = (
            ("train", train_rows),
            ("validation", val_rows),
            ("unseen_test", unseen_rows),
        )
        with conn:
            for db_split, rows in split_map:
                for row in rows:
                    prompt, target = _format_repair_pair_text(row)
                    if not target:
                        continue
                    dedup_hash = str(row.get("pair_sha256") or canonical_sha({"prompt": prompt, "target": target}))
                    exists = conn.execute(
                        "SELECT 1 FROM verified_learning_queue WHERE dedup_hash = ? LIMIT 1",
                        (dedup_hash,),
                    ).fetchone()
                    if exists:
                        continue
                    conn.execute(
                        """
                        INSERT INTO verified_learning_queue (
                            id, run_id, record_kind, input_text, expected_output, actual_output,
                            root_cause, verification_status, source_origin, split_assignment,
                            ohem_weight, dedup_hash, near_dup_score, leakage_blocked,
                            evidence_sha256, dataset_id, created_by, created_at
                        )
                        VALUES (?, NULL, 'verified_example', ?, ?, ?, ?, 'VERIFIED', 'Workflow Engine', ?, 1.5, ?, 0.0, 0, ?, NULL, 'native_training_adapter', ?)
                        """,
                        (
                            f"vlq_sr_{str(uuid.uuid4())[:10]}",
                            prompt,
                            target,
                            "verified_repair",
                            "git_history_verified_pair",
                            db_split,
                            dedup_hash,
                            str(row.get("diff_sha256") or verified["manifest_sha256"]),
                            ts,
                        ),
                    )
                    inserted_counts[db_split] += 1

        train_res = train_candidate_checkpoint_tier2(
            conn,
            CHECKPOINT_DIR,
            {
                "user_role": "admin",
                "user_id": "native_training_adapter",
                "actor_email": "adapter@zyrquen.local",
                "tier2_authorized": True,
                "epochs": max(2, min(12, int(epochs))),
                "seed": int(seed),
                "backend": backend_res["backend"],
                "require_cuda": not allow_cpu,
                "allow_cpu": allow_cpu,
                "dataset_name": f"omega-verified-repair-{verified['manifest_sha256'][:10]}",
                # Preserve the verified repair context instead of the model's
                # 32-token generic default; authorization caps this at 256.
                "max_seq_len": int(requested_context),
            },
        )
        if not train_res.get("ok"):
            return {
                "schema": SCHEMA,
                "ok": False,
                "status": train_res.get("status") or "FAIL",
                "reason": train_res.get("reason"),
                "training_executed": False,
                "fallback_to_cpu": False,
                "error": train_res.get("error"),
                "manifest_sha256": verified["manifest_sha256"],
            }

        ckpt = train_res.get("candidate_checkpoint") or {}
        ret_eval = train_res.get("retention_evaluation") or {}
        if record_db:
            record_self_repair_pipeline_run(
                conn,
                {
                    "repo_path": str(manifest_dir),
                    "repo_name": "omega-verified-repair",
                    "lifecycle_stage": "TRAINING",
                    "commits_seen": sum(int(s.get("commits_seen") or 0) for s in manifest.get("source_manifests") or []),
                    "candidate_commits": sum(int(s.get("candidate_commits") or 0) for s in manifest.get("source_manifests") or []),
                    "filtered_test_only_commits": sum(int(s.get("filtered_test_only_commits") or 0) for s in manifest.get("source_manifests") or []),
                    "test_before_count": sum(int(s.get("test_before_total") or 0) for s in manifest.get("source_manifests") or []),
                    "test_after_count": sum(int(s.get("test_after_total") or 0) for s in manifest.get("source_manifests") or []),
                    "verified_pairs_count": len(train_rows) + len(val_rows) + len(unseen_rows),
                    "verification_status": "PASS",
                    "backend": backend_res["backend"],
                    "cuda_available": bool((backend_res.get("cuda_probe") or {}).get("cuda_available")),
                    "manifest_sha256": verified["manifest_sha256"],
                    "checkpoint_sha256": ret_eval.get("checkpoint_sha256"),
                    "training": {
                        "backend": backend_res["backend"],
                        "device": backend_res.get("device"),
                        "candidate_checkpoint_id": ckpt.get("id"),
                        "checkpoint_version": ckpt.get("version"),
                        "train_loss": ckpt.get("train_loss"),
                        "val_loss": ckpt.get("val_loss"),
                        "eval_accuracy": ckpt.get("eval_accuracy"),
                        "retention_score": ret_eval.get("retention_score"),
                        "queued_inserted": inserted_counts,
                    },
                    "security": {
                        **_safe_auth_summary(auth),
                        "manifest_sha256_verified": True,
                        "leakage_detected": False,
                    },
                },
            )

        return {
            "schema": SCHEMA,
            "ok": True,
            "status": "TRAINED",
            "training_executed": True,
            "backend": backend_res["backend"],
            "device": backend_res.get("device"),
            "cuda_probe": backend_res.get("cuda_probe"),
            "authorization": _safe_auth_summary(auth),
            "manifest_sha256": verified["manifest_sha256"],
            "queued_inserted": inserted_counts,
            "candidate_checkpoint": ckpt,
            "retention_evaluation": ret_eval,
        }
    finally:
        conn.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="Connect Omega verified-repair manifest to Native Tier-2 trainer.")
    ap.add_argument("--manifest", required=True, help="Path to verified repair dataset manifest.json")
    ap.add_argument("--context", type=int, default=MAX_CONTEXT, help="Requested context window (<= 256)")
    ap.add_argument("--cpu", action="store_true", help="Explicitly allow pure_python CPU training when CUDA is unavailable")
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--dry-run", action="store_true", help="Validate integrity, governance, and CUDA gate without training")
    ap.add_argument("--no-record-db", action="store_true", help="Do not write training summary to self_repair_pipeline_runs")
    args = ap.parse_args()

    res = execute_adapter_training(
        manifest_path=args.manifest,
        requested_context=args.context,
        allow_cpu=bool(args.cpu),
        epochs=args.epochs,
        seed=args.seed,
        dry_run=bool(args.dry_run),
        record_db=not args.no_record_db,
    )
    # CLI result printed for the operator who ran the training
    # codeql[py/clear-text-logging-sensitive-data]
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("status") in {"READY", "TRAINED"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
