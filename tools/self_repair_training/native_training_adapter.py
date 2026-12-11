#!/usr/bin/env python3
"""ZYRQUEN native repair-training adapter.

Bridges omega_pack verified-repair JSONL datasets into the existing
intelligence_workflow queue and native candidate-checkpoint trainer.

The native neural engine is pure Python. GPU mode is therefore deliberately
blocked; CPU execution requires an explicit --cpu opt-in. Training requires a
single-use Tier-2 workflow approval bound to the dataset manifest SHA-256.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

SCHEMA = "zyrquen.verified-repair-dataset.v1"
PAIR_SCHEMA = "zyrquen.verified-repair-pair.v1"
REQUIRED_SPLITS = {
    "train": ("train.jsonl", "train"),
    "validation": ("validation.jsonl", "validation"),
    "unseen": ("unseen.jsonl", "unseen_test"),
}


def _canonical_sha(value: Any) -> str:
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_rows(dataset_dir: Path) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    """Validate manifest self-hash, all three file hashes, counts and pair evidence."""
    manifest_path = dataset_dir / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError("manifest.json is missing")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != SCHEMA:
        raise ValueError("unsupported dataset manifest schema")

    expected_manifest_sha = str(manifest.get("manifest_sha256") or "").lower()
    manifest_body = dict(manifest)
    manifest_body.pop("manifest_sha256", None)
    actual_manifest_sha = _canonical_sha(manifest_body)
    if not expected_manifest_sha or actual_manifest_sha != expected_manifest_sha:
        raise ValueError("manifest_sha256 mismatch")

    files = manifest.get("files")
    if not isinstance(files, dict):
        raise ValueError("manifest files map is missing")

    splits: dict[str, list[dict[str, Any]]] = {}
    for split_name, (filename, _queue_split) in REQUIRED_SPLITS.items():
        path = dataset_dir / filename
        file_meta = files.get(filename)
        if not isinstance(file_meta, dict) or not path.is_file():
            raise ValueError(f"{filename} is missing from manifest or filesystem")

        actual_file_sha = _file_sha256(path)
        expected_file_sha = str(file_meta.get("sha256") or "").lower()
        if not expected_file_sha or actual_file_sha != expected_file_sha:
            raise ValueError(f"{filename} SHA-256 mismatch")

        rows: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{filename}:{line_no}: invalid JSON") from exc
                _validate_pair(row, filename, line_no)
                rows.append(row)

        if len(rows) != int(file_meta.get("records", -1)):
            raise ValueError(f"{filename} record count mismatch")
        splits[split_name] = rows

    counts = manifest.get("counts") or {}
    for split_name, rows in splits.items():
        if int(counts.get(split_name, -1)) != len(rows):
            raise ValueError(f"manifest count mismatch for {split_name}")

    if manifest.get("leakage_detected") is not False:
        raise ValueError("dataset leakage flag is not explicitly false")

    if not splits["train"] or not splits["validation"] or not splits["unseen"]:
        raise ValueError("train, validation and unseen splits must all be non-empty")
    if len(splits["train"]) < 3:
        raise ValueError("at least 3 verified training pairs are required")

    return manifest, splits


def _validate_pair(row: dict[str, Any], filename: str, line_no: int) -> None:
    label = f"{filename}:{line_no}"
    if row.get("schema") != PAIR_SCHEMA:
        raise ValueError(f"{label}: invalid repair-pair schema")

    diff = row.get("diff")
    if not isinstance(diff, str) or not diff.strip():
        raise ValueError(f"{label}: repair diff is empty")
    if hashlib.sha256(diff.encode("utf-8")).hexdigest() != row.get("diff_sha256"):
        raise ValueError(f"{label}: diff_sha256 mismatch")

    verification = row.get("verification")
    if not isinstance(verification, dict) or verification.get("verified") is not True:
        raise ValueError(f"{label}: pair is not marked verified")
    results = verification.get("results") or {}
    before = results.get("before") or {}
    after = results.get("after") or {}
    if before.get("passed") is not False or after.get("passed") is not True:
        raise ValueError(f"{label}: parent-fails/child-passes evidence is incomplete")

    canonical_fields = {
        "repo": row.get("repo"),
        "parent_commit": row.get("parent_commit"),
        "child_commit": row.get("child_commit"),
        "changed_files": row.get("changed_files"),
        "diff_sha256": row.get("diff_sha256"),
    }
    if not all(canonical_fields.values()):
        raise ValueError(f"{label}: required provenance fields are missing")
    if _canonical_sha(canonical_fields) != row.get("pair_sha256"):
        raise ValueError(f"{label}: pair_sha256 mismatch")


def _consume_tier2_approval(
    *,
    db_path: Path,
    approval_id: str,
    run_id: str,
    step_key: str,
    manifest_sha256: str,
) -> dict[str, Any]:
    secret = os.environ.get("ZYRQUEN_APPROVAL_SECRET", "").strip()
    if len(secret) < 32:
        raise PermissionError("BLOCKED: explicit ZYRQUEN_APPROVAL_SECRET is required")

    from apps.core.workflow.governance import WorkflowGovernance
    from apps.core.workflow.store import WorkflowStore

    store = WorkflowStore(db_path)
    governance = WorkflowGovernance(
        store, approval_secret=secret, require_explicit_secret=True
    )
    return governance.verify_and_consume_by_id(
        approval_id,
        expected_action_type="training.execute",
        expected_scope=manifest_sha256,
        expected_run_id=run_id,
        expected_step_key=step_key,
    )


def ingest_and_train(
    *,
    dataset_dir: str | Path,
    conn: Any,
    checkpoint_dir: str | Path,
    db_path: str | Path,
    approval_id: str,
    run_id: str,
    step_key: str,
    user_id: str,
    actor_email: str,
    cpu: bool = False,
    epochs: int = 5,
) -> dict[str, Any]:
    """Validate -> consume Tier-2 HMAC -> queue verified pairs -> create candidate."""
    if not cpu:
        return {
            "status": "BLOCKED",
            "training_executed": False,
            "reason": "GPU_BACKEND_UNAVAILABLE: native_neural.py is pure Python; pass --cpu for explicit CPU training.",
        }

    from intelligence_workflow import (
        _insert_learning_record,
        init_workflow_intelligence_schema,
        train_candidate_checkpoint_tier2,
    )

    manifest, splits = _load_rows(Path(dataset_dir).resolve())
    manifest_sha = str(manifest["manifest_sha256"]).lower()

    # The approval is bound to this exact immutable dataset manifest and consumed once.
    approval = _consume_tier2_approval(
        db_path=Path(db_path),
        approval_id=approval_id,
        run_id=run_id,
        step_key=step_key,
        manifest_sha256=manifest_sha,
    )

    init_workflow_intelligence_schema(conn)
    inserted: dict[str, int] = {"train": 0, "validation": 0, "unseen_test": 0}
    rejected: list[dict[str, Any]] = []

    for source_split, rows in splits.items():
        queue_split = REQUIRED_SPLITS[source_split][1]
        for row in rows:
            changed_files = row["changed_files"]
            input_text = (
                f"Repository: {row['repo']}\n"
                f"Parent commit: {row['parent_commit']}\n"
                f"Repair commit: {row['child_commit']}\n"
                f"Changed files: {', '.join(changed_files)}\n"
                "Task: produce the verified repository repair patch."
            )
            result = _insert_learning_record(
                conn,
                run_id=run_id,
                record_kind="verified_example",
                input_text=input_text,
                expected_output=row["diff"],
                actual_output=None,
                root_cause=None,
                verification_status="VERIFIED",
                source_origin="Workflow Engine",
                evidence_sha256=row["pair_sha256"],
                created_by=user_id,
                preferred_split=queue_split,
                hardness_hint=1.0,
            )
            if not result.get("ok"):
                rejected.append({
                    "pair_sha256": row["pair_sha256"],
                    "split": queue_split,
                    "reason": result.get("reason") or result.get("error") or "insert_rejected",
                })
            else:
                inserted[queue_split] += 1

    if rejected:
        return {
            "status": "BLOCKED",
            "training_executed": False,
            "reason": "one or more verified pairs were rejected by the native learning queue",
            "approval_consumed": True,
            "approval_id": approval.get("id"),
            "inserted": inserted,
            "rejected": rejected,
        }

    if inserted["train"] < 3 or not inserted["validation"] or not inserted["unseen_test"]:
        return {
            "status": "BLOCKED",
            "training_executed": False,
            "reason": "native queue does not contain all required non-empty splits",
            "approval_consumed": True,
            "inserted": inserted,
        }

    result = train_candidate_checkpoint_tier2(
        conn,
        Path(checkpoint_dir),
        {
            "user_id": user_id,
            "user_role": "admin",
            "actor_email": actor_email,
            "tier2_authorized": True,  # only after successful single-use HMAC consumption above
            "epochs": max(2, min(12, int(epochs))),
            "dataset_name": f"r8-verified-repair-{manifest_sha[:12]}",
        },
    )
    result["approval_consumed"] = True
    result["approval_id"] = approval.get("id")
    result["dataset_manifest_sha256"] = manifest_sha
    result["inserted"] = inserted
    result["training_executed"] = bool(result.get("ok"))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", required=True)
    parser.add_argument("--approval-id", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--step-key", required=True)
    parser.add_argument("--user-id", required=True)
    parser.add_argument("--actor-email", required=True)
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument(
        "--cpu",
        action="store_true",
        help="Explicitly authorize the existing pure-Python CPU native trainer.",
    )
    args = parser.parse_args()

    if not args.cpu:
        print(json.dumps({
            "status": "BLOCKED",
            "training_executed": False,
            "reason": "GPU_BACKEND_UNAVAILABLE; pass --cpu for explicit CPU mode.",
        }, indent=2))
        return 2

    repo_root = Path(__file__).resolve().parents[2]
    python_core = repo_root / "python_core"
    sys.path.insert(0, str(python_core))
    sys.path.insert(0, str(repo_root))

    import zyrquen_core

    zyrquen_core.init_db()
    conn = zyrquen_core.get_db()
    try:
        result = ingest_and_train(
            dataset_dir=args.dataset_dir,
            conn=conn,
            checkpoint_dir=zyrquen_core.CHECKPOINT_DIR,
            db_path=zyrquen_core.DB_PATH,
            approval_id=args.approval_id,
            run_id=args.run_id,
            step_key=args.step_key,
            user_id=args.user_id,
            actor_email=args.actor_email,
            cpu=args.cpu,
            epochs=args.epochs,
        )
    finally:
        conn.close()

    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
