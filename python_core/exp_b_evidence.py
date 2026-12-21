"""Exp B durable evidence and recovery helpers (stdlib only).

These helpers never start training, approve a run, or overwrite a model checkpoint.
The caller must invoke the Tier-2 consume operation before the first optimizer step.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Mapping


class EvidenceError(RuntimeError):
    pass


def sha256_file(path: str | Path) -> str:
    p = Path(path)
    if not p.is_file():
        raise EvidenceError(f"Required artifact missing: {p}")
    h = hashlib.sha256()
    with p.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_name, path)
        try:
            dir_fd = os.open(str(path.parent), os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def append_event(event_log: str | Path, event: Mapping[str, Any]) -> dict[str, Any]:
    """Append one fsynced JSONL event; never writes secrets or tensor contents."""
    p = Path(event_log)
    p.parent.mkdir(parents=True, exist_ok=True)
    row = dict(event)
    row.setdefault("timestamp_utc", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    encoded = (json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, encoded)
        os.fsync(fd)
    finally:
        os.close(fd)
    return {"event_log": str(p), "event_sha256": hashlib.sha256(encoded).hexdigest(), "bytes": len(encoded)}


def snapshot_checkpoint(
    source_checkpoint: str | Path,
    recovery_dir: str | Path,
    *,
    run_id: str,
    step: int,
    metrics: Mapping[str, Any],
    config_sha256: str,
    dataset_sha256: str,
    tag: str = "",
) -> dict[str, Any]:
    """Create a versioned immutable checkpoint copy and SHA manifest; refuses overwrite."""
    src = Path(source_checkpoint)
    if not src.is_file():
        raise EvidenceError(f"Checkpoint missing: {src}")
    if int(step) < 0 or not str(run_id).strip():
        raise EvidenceError("run_id and non-negative step are required")
    root = Path(recovery_dir)
    root.mkdir(parents=True, exist_ok=True)
    clean_tag = str(tag or "").strip().lower()
    if clean_tag and (not clean_tag.replace("-", "").replace("_", "").isalnum()):
        raise EvidenceError("Recovery snapshot tag contains invalid characters")
    stem = f"expb_{run_id}_step_{int(step):08d}" + (f"_{clean_tag}" if clean_tag else "")
    name = f"{stem}{src.suffix or '.ckpt'}"
    target = root / name
    manifest_path = root / f"{name}.manifest.json"
    if target.exists() or manifest_path.exists():
        raise EvidenceError(f"Refusing to overwrite existing recovery artifact: {target}")
    source_sha = sha256_file(src)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{name}.", suffix=".tmp", dir=str(root))
    os.close(fd)
    try:
        shutil.copyfile(src, tmp_name)
        with open(tmp_name, "rb+") as stream:
            os.fsync(stream.fileno())
        copied_sha = sha256_file(tmp_name)
        if copied_sha != source_sha:
            raise EvidenceError("Checkpoint SHA changed while snapshotting")
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    manifest = {
        "schema": "zyrquen.expb.recovery.v1",
        "run_id": str(run_id),
        "step": int(step),
        "checkpoint": target.name,
        "checkpoint_size": target.stat().st_size,
        "checkpoint_sha256": copied_sha,
        "config_sha256": str(config_sha256),
        "dataset_sha256": str(dataset_sha256),
        "metrics": dict(metrics),
        "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    raw = (json.dumps(manifest, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()
    _atomic_write(manifest_path, raw)
    return {"checkpoint_path": str(target), "manifest_path": str(manifest_path), **manifest}


def verify_recovery_manifest(manifest_path: str | Path) -> dict[str, Any]:
    p = Path(manifest_path)
    try:
        manifest = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise EvidenceError(f"Recovery manifest unreadable: {p}") from exc
    if manifest.get("schema") != "zyrquen.expb.recovery.v1":
        raise EvidenceError("Unsupported recovery manifest schema")
    artifact = p.parent / str(manifest.get("checkpoint") or "")
    actual_size = artifact.stat().st_size if artifact.is_file() else -1
    actual_sha = sha256_file(artifact) if artifact.is_file() else ""
    if actual_size != int(manifest.get("checkpoint_size", -2)):
        raise EvidenceError("Recovery checkpoint size mismatch")
    if actual_sha != str(manifest.get("checkpoint_sha256") or ""):
        raise EvidenceError("Recovery checkpoint SHA-256 mismatch")
    return {"ok": True, "checkpoint_path": str(artifact), "checkpoint_size": actual_size, "checkpoint_sha256": actual_sha, "run_id": manifest["run_id"], "step": manifest["step"]}


def evaluate_candidate(*, before: Mapping[str, Any], after: Mapping[str, Any], max_regression_ratio: float = 1.15) -> dict[str, Any]:
    """Fail closed unless finite train/val/test losses exist and all improve/stay within bound."""
    if not (1.0 <= float(max_regression_ratio) <= 2.0):
        raise EvidenceError("max_regression_ratio must be between 1.0 and 2.0")
    keys = ("train_loss", "val_loss", "test_loss")
    values: dict[str, tuple[float, float]] = {}
    for key in keys:
        try:
            old, new = float(before[key]), float(after[key])
        except (KeyError, TypeError, ValueError) as exc:
            raise EvidenceError(f"Missing numeric before/after metric: {key}") from exc
        if not (old >= 0 and new >= 0 and old < float("inf") and new < float("inf")):
            raise EvidenceError(f"Non-finite or negative metric: {key}")
        values[key] = (old, new)
    checks = {key: new <= old * float(max_regression_ratio) for key, (old, new) in values.items()}
    improved = values["train_loss"][1] < values["train_loss"][0] and values["val_loss"][1] < values["val_loss"][0]
    return {"eligible_for_review": bool(all(checks.values()) and improved), "checks": checks, "improved_train_and_val": improved, "metrics": {k: {"before": v[0], "after": v[1]} for k, v in values.items()}, "promotion_note": "Eligibility only; promotion still requires a separate authorized approval."}
