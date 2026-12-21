"""Server-side Exp B request/approval/execute orchestration.

All identities are supplied by the authenticated server, never by a client payload.
This module uses a dedicated workflow DB under ZYRQUEN_DATA_DIR and the existing
persistent Secret Manager secret. It never creates or rotates approval secrets.
"""
from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from apps.core.workflow.governance import ApprovalViolationError, WorkflowStepSpec
from apps.core.workflow.store import WorkflowStore
from approval_secret import load_approval_secret
from exp_b_gate import (
    consume_before_optimizer,
    decide_approval,
    request_approval,
    verified_binding,
    verify_readonly,
)
from exp_b_evidence import append_event, snapshot_checkpoint, verify_recovery_manifest
from native_neural import NativeTransformerLM
from native_tokenizer import NativeBPETokenizer


def _data_dir() -> Path:
    return Path(os.environ.get("ZYRQUEN_DATA_DIR") or (Path(__file__).resolve().parent.parent / "data"))


def _store() -> WorkflowStore:
    return WorkflowStore(_data_dir() / "workflow_governance.db")


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _write_new(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise ApprovalViolationError(f"Refusing to overwrite Exp B request artifact: {path}")
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with tmp.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def request_exp_b_training(
    conn,
    checkpoint_dir: Path,
    *,
    authenticated_user_id: str,
    dataset_id: str | None,
    epochs: int,
    seed: int,
) -> dict[str, Any]:
    actor = str(authenticated_user_id or "").strip()
    if not actor:
        raise ApprovalViolationError("Authenticated user identity required.")
    if dataset_id:
        ds = conn.execute("SELECT * FROM datasets WHERE id=?", (dataset_id,)).fetchone()
    else:
        ds = conn.execute(
            """SELECT * FROM datasets WHERE leakage_detected=0 AND total_records>=5
               AND (provenance='native_ast_and_sandbox_verified' OR name LIKE '%code%')
               ORDER BY created_at DESC LIMIT 1"""
        ).fetchone()
    if not ds or ds["leakage_detected"]:
        raise ApprovalViolationError("Clean, non-leaking code dataset not found.")
    splits = json.loads(ds["records_json"])
    if not all(splits.get(k) for k in ("train", "val", "test")):
        raise ApprovalViolationError("Train/val/test splits are all required.")

    # Resolve the existing durable key before creating any workflow or artifact state.
    secret = load_approval_secret()
    safe_epochs = max(2, min(8, int(epochs)))
    safe_seed = int(seed)
    train_lines = list(splits["train"])
    prev = conn.execute(
        "SELECT version, weights_path FROM checkpoints WHERE eval_status LIKE 'NEURAL%' ORDER BY version DESC LIMIT 1"
    ).fetchone()
    run_dir_root = _data_dir() / "exp_b" / "runs"
    run_dir_root.mkdir(parents=True, exist_ok=True)

    store = _store()
    step = WorkflowStepSpec(
        step_key="exp_b_training_execute",
        handler_key="exp_b_training_execute",
        tier="tier2_approval",
        action_type="training.execute",
        description="Exp B code-training run bound to checkpoint, dataset, and config SHA-256.",
        lane="governance",
        max_attempts=1,
    )
    run, created = store.create_run(
        workflow_key="zyrquen.exp_b.training",
        workflow_version="1.0.0",
        trigger_type="manual",
        trigger_payload={"dataset_id": str(ds["id"])},
        steps=[step.to_dict()],
        requested_by_user_id=actor,
        trigger_dedup_key=None,
    )
    if not created:
        raise ApprovalViolationError("Unable to create a unique Exp B workflow run.")
    run_id = str(run["id"])
    run_dir = run_dir_root / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    dataset_path = run_dir / "dataset.json"
    checkpoint_path = run_dir / "base_checkpoint.json.gz"

    if prev and prev["weights_path"]:
        source = Path(str(prev["weights_path"]))
        if source.is_symlink() or not source.is_file():
            raise ApprovalViolationError("Latest approved baseline checkpoint is missing or unsafe.")
        model, tokenizer, _ = NativeTransformerLM.load_checkpoint(source)
        base_version = int(prev["version"])
        shutil.copyfile(source, checkpoint_path)
        mode = "checkpoint_continuation"
    else:
        tokenizer = NativeBPETokenizer.train(train_lines, target_vocab_size=310, min_pair_freq=2, version=1)
        model = NativeTransformerLM(
            vocab_size=tokenizer.vocab_size, d_model=16, n_heads=2, n_layers=1,
            d_ff=32, max_seq_len=32, seed=safe_seed,
        )
        base_version = None
        mode = "seeded_initialization"
        model.save_checkpoint(checkpoint_path, tokenizer, metrics={"exp_b_baseline": True, "run_id": run_id})

    dataset_payload = _canonical_bytes(splits)
    if not dataset_path.exists():
        _write_new(dataset_path, dataset_payload)

    val_sequences = [tokenizer.encode(line, add_bos=True, add_eos=True) for line in splits["val"] if line.strip()]
    base_val_loss = float(model.evaluate_sequences(val_sequences)["loss"]) if val_sequences else None
    config = {
        "protocol": "zyrquen-expb-tier2-v1",
        "dataset_id": str(ds["id"]),
        "base_checkpoint_val_loss": base_val_loss,
        "epochs": safe_epochs,
        "seed": safe_seed,
        "training_mode": mode,
        "base_checkpoint_version": base_version,
        "model_config": dict(model.config),
        "lr": 0.014,
        "grad_accum_steps": 2,
        "anchor_l2_lambda": 0.01,
        "optimizer": "adamw",
    }
    binding = verified_binding(
        run_id=run_id,
        checkpoint_path=checkpoint_path,
        dataset_path=dataset_path,
        config=config,
    )
    metadata = {
        "schema": "zyrquen.expb.request.v1",
        "run_id": run_id,
        "requested_by_user_id": actor,
        "dataset_id": str(ds["id"]),
        "run_dir": str(run_dir),
        "dataset_path": str(dataset_path),
        "checkpoint_path": str(checkpoint_path),
        "config": config,
        "binding": binding,
        "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _write_new(run_dir / "request.json", _canonical_bytes(metadata))
    ticket = request_approval(
        store,
        authenticated_user_id=actor,
        binding=binding,
        approval_secret=secret,
        ttl_seconds=3600,
    )
    append_event(run_dir / "events.jsonl", {
        "event": "approval_requested",
        "run_id": run_id,
        "ticket_id": ticket["ticket_id"],
        "checkpoint_sha256": binding["checkpoint_sha256"],
        "dataset_sha256": binding["dataset_sha256"],
        "config_sha256": binding["config_sha256"],
    })
    return {
        "ok": True,
        "status": "PENDING_APPROVAL",
        "run_id": run_id,
        "ticket_id": ticket["ticket_id"],
        "expires_at": ticket["expires_at"],
        "binding": binding,
        "message": "No optimizer step has run. Approval is required before execution.",
    }


def decide_exp_b_approval(
    *,
    approval_id: str,
    authenticated_user_id: str,
    configured_owner_user_id: str,
    authenticated_role: str,
    approve: bool,
    reason: str = "",
) -> dict[str, Any]:
    store = _store()
    secret = load_approval_secret()
    result = decide_approval(
        store,
        approval_id=approval_id,
        authenticated_user_id=authenticated_user_id,
        configured_owner_user_id=configured_owner_user_id,
        authenticated_role=authenticated_role,
        approve=approve,
        reason=reason,
        approval_secret=secret,
    )
    return {"ok": True, **result}


def execute_exp_b_training(
    conn,
    checkpoint_dir: Path,
    *,
    run_id: str,
    approval_id: str,
    authenticated_user_id: str,
    authenticated_role: str,
) -> dict[str, Any]:
    from code_problem_training import run_code_problem_experiment

    actor = str(authenticated_user_id or "").strip()
    store = _store()
    run = store.get_run(str(run_id))
    if not run or run.get("workflow_key") != "zyrquen.exp_b.training":
        raise ApprovalViolationError("Exp B workflow run not found.")
    if run.get("requested_by_user_id") != actor and str(authenticated_role).lower() != "admin":
        raise ApprovalViolationError("Only the requesting user or authenticated admin may execute this run.")
    run_dir = _data_dir() / "exp_b" / "runs" / str(run_id)
    meta_path = run_dir / "request.json"
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ApprovalViolationError("Exp B request manifest is missing or unreadable.") from exc
    if meta.get("schema") != "zyrquen.expb.request.v1" or meta.get("run_id") != str(run_id):
        raise ApprovalViolationError("Exp B request manifest identity mismatch.")
    dataset_path = Path(meta["dataset_path"])
    checkpoint_path = Path(meta["checkpoint_path"])
    config = meta["config"]
    current_ds = conn.execute("SELECT * FROM datasets WHERE id=?", (meta["dataset_id"],)).fetchone()
    if not current_ds or current_ds["leakage_detected"]:
        raise ApprovalViolationError("Training dataset is missing or marked as leaking.")
    current_splits = json.loads(current_ds["records_json"])
    if _canonical_bytes(current_splits) != dataset_path.read_bytes():
        raise ApprovalViolationError("Dataset changed after approval request.")
    binding = verified_binding(
        run_id=str(run_id),
        checkpoint_path=checkpoint_path,
        dataset_path=dataset_path,
        config=config,
    )
    if binding != meta.get("binding"):
        raise ApprovalViolationError("Checkpoint, dataset, or config binding changed after approval.")
    secret = load_approval_secret()
    verify_readonly(
        store,
        approval_id=approval_id,
        binding=binding,
        approval_secret=secret,
    )
    consumed = {"done": False}

    def before_optimizer_step(step_number: int) -> None:
        current = verified_binding(
            run_id=str(run_id),
            checkpoint_path=checkpoint_path,
            dataset_path=dataset_path,
            config=config,
        )
        if current != meta["binding"]:
            raise ApprovalViolationError("Exp B artifact binding changed at optimizer boundary.")
        if not consumed["done"]:
            consume_before_optimizer(
                store,
                approval_id=approval_id,
                binding=current,
                approval_secret=secret,
            )
            consumed["done"] = True
            append_event(run_dir / "events.jsonl", {
                "event": "approval_consumed_before_optimizer",
                "run_id": run_id,
                "ticket_id": approval_id,
                "optimizer_step": int(step_number),
            })
    def after_optimizer_step(step_number: int, model, tokenizer) -> None:
        append_event(run_dir / "events.jsonl", {
            "event": "optimizer_step_completed",
            "run_id": run_id,
            "optimizer_step": int(step_number),
        })
        if int(step_number) % 10 == 0:
            live_path = run_dir / f"live_step_{int(step_number):08d}.json.gz"
            model.save_checkpoint(
                live_path,
                tokenizer,
                metrics={"run_id": run_id, "optimizer_step": int(step_number), "recovery_snapshot": True},
            )
            snapshot = snapshot_checkpoint(
                live_path,
                _data_dir() / "exp_b" / "recovery",
                run_id=str(run_id),
                step=int(step_number),
                metrics={"optimizer_step": int(step_number), "snapshot_kind": "periodic"},
                config_sha256=binding["config_sha256"],
                dataset_sha256=binding["dataset_sha256"],
            )
            snapshot["verified"] = verify_recovery_manifest(snapshot["manifest_path"])
            live_path.unlink()
            append_event(run_dir / "events.jsonl", {
                "event": "periodic_recovery_snapshot_verified",
                "run_id": run_id,
                "optimizer_step": int(step_number),
                "checkpoint_sha256": snapshot["checkpoint_sha256"],
            })

    store.update_run(str(run_id), status="RUNNING", started_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    try:
        result = run_code_problem_experiment(
            conn,
            checkpoint_dir,
            actor,
            dataset_id=str(meta["dataset_id"]),
            epochs=int(config["epochs"]),
            seed=int(config["seed"]),
            continue_from_latest=False,
            base_checkpoint_path=checkpoint_path,
            base_checkpoint_version=config.get("base_checkpoint_version"),
            base_checkpoint_val_loss=config.get("base_checkpoint_val_loss"),
            before_optimizer_step=before_optimizer_step,
            after_optimizer_step=after_optimizer_step,
        )
        if not result.get("ok"):
            raise ApprovalViolationError(str(result.get("error") or "Exp B training failed."))
        if not consumed["done"]:
            raise ApprovalViolationError("No optimizer update occurred; approval was not consumed.")
        experiment = result.get("experiment") or {}
        candidate_path = result.get("candidate_checkpoint_path")
        if not candidate_path or not Path(str(candidate_path)).is_file():
            raise ApprovalViolationError("Training completed without a verifiable candidate checkpoint.")
        recovery_dir = _data_dir() / "exp_b" / "recovery"
        final_step = int(result.get("metrics", {}).get("optimizer_steps", 0))
        final_manifest = recovery_dir / f"expb_{run_id}_step_{final_step:08d}.gz.manifest.json"
        if final_manifest.is_file():
            verified = verify_recovery_manifest(final_manifest)
            snapshot = {
                "checkpoint_path": verified["checkpoint_path"],
                "manifest_path": str(final_manifest),
                "checkpoint_sha256": verified["checkpoint_sha256"],
                "checkpoint_size": verified["checkpoint_size"],
                "verified": verified,
            }
        else:
            snapshot = snapshot_checkpoint(
                candidate_path,
                recovery_dir,
                run_id=str(run_id),
                step=final_step,
                metrics=result.get("metrics", {}),
                config_sha256=binding["config_sha256"],
                dataset_sha256=binding["dataset_sha256"],
            )
            snapshot["verified"] = verify_recovery_manifest(snapshot["manifest_path"])
        result["recovery"] = snapshot
        append_event(run_dir / "events.jsonl", {
            "event": "training_completed",
            "run_id": run_id,
            "approval_ticket_id": approval_id,
            "experiment_id": experiment.get("id"),
            "improved": result.get("improved"),
        })
        store.update_run(str(run_id), status="SUCCEEDED", finished_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        return {"ok": True, "status": "TRAINED", "run_id": run_id, **result}
    except Exception as exc:
        store.update_run(str(run_id), status="FAILED", error_message=str(exc)[:1000], finished_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        append_event(run_dir / "events.jsonl", {"event": "training_failed", "run_id": run_id, "error_type": type(exc).__name__})
        raise
