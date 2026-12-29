"""Safe checkpoint manager (no pickle) with SHA-256 verification, compatibility checks, and recovery."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from evidence_manager import canonical_json, sha256_bytes, sha256_file, utc_now, write_and_verify_json

CHECKPOINT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
ARCH_COMPAT_FIELDS = (
    "type",
    "num_layers",
    "hidden_size",
    "num_attention_heads",
    "num_key_value_heads",
    "intermediate_size",
    "vocab_size",
    "max_position_embeddings",
    "tie_word_embeddings",
)


def _validate_checkpoint_id(checkpoint_id: str) -> str:
    if not CHECKPOINT_ID_RE.match(checkpoint_id):
        raise ValueError(f"INVALID_CHECKPOINT_ID:{checkpoint_id}")
    return checkpoint_id


def verify_checkpoint_compatibility(metadata: dict[str, Any], target_config: dict[str, Any]) -> list[str]:
    """Verify checkpoint family and architecture dimensions match target config strictly."""
    errors: list[str] = []
    ckpt_family = str(metadata.get("compatibility_family", ""))
    target_family = str(target_config.get("compatibility_family", ""))
    allowed = target_config.get("compatible_checkpoint_families") or ([target_family] if target_family else [])

    if not ckpt_family or ckpt_family not in allowed:
        errors.append(f"COMPATIBILITY_FAMILY_MISMATCH:{ckpt_family}->{target_family}")

    ckpt_arch = metadata.get("architecture") or {}
    target_arch = target_config.get("architecture") or {}
    for field in ARCH_COMPAT_FIELDS:
        if ckpt_arch.get(field) != target_arch.get(field):
            errors.append(f"ARCH_MISMATCH:{field}:{ckpt_arch.get(field)}!={target_arch.get(field)}")
    return errors


def _write_atomic_bytes(path: Path, data: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    expected = sha256_bytes(data)
    actual = sha256_file(path)
    if actual != expected:
        raise RuntimeError(f"CHECKPOINT_READ_BACK_MISMATCH:{path}")
    return actual


def save_checkpoint(
    checkpoints_root: Path,
    checkpoint_id: str,
    *,
    config: dict[str, Any],
    step: int,
    weights_bytes: bytes,
    optimizer_state: dict[str, Any] | None = None,
    scheduler_state: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
    is_last_known_good: bool = False,
) -> dict[str, Any]:
    """Atomically write checkpoint using JSON metadata and raw bytes (never pickle)."""
    cid = _validate_checkpoint_id(checkpoint_id)
    if step < 0:
        raise ValueError("STEP_MUST_BE_NON_NEGATIVE")

    slot_dir = checkpoints_root / ("last_known_good" if is_last_known_good else cid)
    if is_last_known_good and slot_dir.exists():
        raise FileExistsError("LAST_KNOWN_GOOD_PROTECTED:REFUSING_TO_OVERWRITE")

    checkpoints_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".staging.{cid}.", dir=str(checkpoints_root)))
    try:
        weights_sha = _write_atomic_bytes(staging / "weights.bin", weights_bytes)
        opt_bytes = canonical_json(optimizer_state or {}).encode("utf-8")
        opt_sha = _write_atomic_bytes(staging / "optimizer_state.json", opt_bytes)
        sched_bytes = canonical_json(scheduler_state or {}).encode("utf-8")
        sched_sha = _write_atomic_bytes(staging / "scheduler_state.json", sched_bytes)

        metadata = {
            "schema_version": 1,
            "format": "safe_json_raw_bytes_no_pickle",
            "checkpoint_id": cid,
            "model_id": config.get("model_id"),
            "compatibility_family": config.get("compatibility_family"),
            "approx_parameters": config.get("approx_parameters"),
            "architecture": config.get("architecture"),
            "config_sha256": sha256_bytes(canonical_json(config).encode("utf-8")),
            "step": int(step),
            "is_last_known_good": bool(is_last_known_good),
            "created_at": utc_now(),
            "metrics": metrics or {},
            "files": {
                "weights.bin": {"sha256": weights_sha, "bytes": len(weights_bytes)},
                "optimizer_state.json": {"sha256": opt_sha, "bytes": len(opt_bytes)},
                "scheduler_state.json": {"sha256": sched_sha, "bytes": len(sched_bytes)},
            },
        }
        write_and_verify_json(staging / "metadata.json", metadata)

        if slot_dir.exists():
            shutil.rmtree(slot_dir)
        os.replace(staging, slot_dir)
    except Exception:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise

    return verify_checkpoint(slot_dir, expected_config=config)


def verify_checkpoint(checkpoint_dir: Path, *, expected_config: dict[str, Any] | None = None) -> dict[str, Any]:
    meta_path = checkpoint_dir / "metadata.json"
    if not meta_path.is_file():
        return {"status": "FAILED", "checkpoint_dir": str(checkpoint_dir), "errors": ["METADATA_MISSING"]}

    try:
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"status": "FAILED", "checkpoint_dir": str(checkpoint_dir), "errors": ["METADATA_CORRUPT_JSON"]}

    errors: list[str] = []
    if metadata.get("format") != "safe_json_raw_bytes_no_pickle":
        errors.append("UNSAFE_OR_UNKNOWN_CHECKPOINT_FORMAT")

    files = metadata.get("files") or {}
    for rel_name in ("weights.bin", "optimizer_state.json", "scheduler_state.json"):
        info = files.get(rel_name)
        target = checkpoint_dir / rel_name
        if not isinstance(info, dict) or not target.is_file():
            errors.append(f"MISSING_FILE:{rel_name}")
            continue
        actual_sha = sha256_file(target)
        if actual_sha != info.get("sha256"):
            errors.append(f"HASH_MISMATCH:{rel_name}")

    if expected_config is not None:
        errors.extend(verify_checkpoint_compatibility(metadata, expected_config))

    return {
        "status": "PASS" if not errors else "FAILED",
        "checkpoint_dir": str(checkpoint_dir),
        "checkpoint_id": metadata.get("checkpoint_id"),
        "compatibility_family": metadata.get("compatibility_family"),
        "step": metadata.get("step"),
        "is_last_known_good": bool(metadata.get("is_last_known_good", False)),
        "metadata": metadata,
        "errors": errors,
    }


def promote_to_last_known_good(
    checkpoints_root: Path,
    source_checkpoint_id: str,
    *,
    expected_config: dict[str, Any],
) -> dict[str, Any]:
    """Copy a verified checkpoint into the immutable last_known_good slot (never overwrites)."""
    cid = _validate_checkpoint_id(source_checkpoint_id)
    src = checkpoints_root / cid
    target = checkpoints_root / "last_known_good"
    if target.exists():
        raise FileExistsError("LAST_KNOWN_GOOD_PROTECTED:REFUSING_TO_OVERWRITE")

    check = verify_checkpoint(src, expected_config=expected_config)
    if check["status"] != "PASS":
        raise RuntimeError("SOURCE_CHECKPOINT_INVALID:" + ",".join(check["errors"]))

    staging = Path(tempfile.mkdtemp(prefix=".staging.lkg.", dir=str(checkpoints_root)))
    try:
        for fname in ("weights.bin", "optimizer_state.json", "scheduler_state.json"):
            shutil.copy2(src / fname, staging / fname)
        meta = dict(check["metadata"])
        meta["is_last_known_good"] = True
        meta["promoted_from"] = cid
        meta["promoted_at"] = utc_now()
        write_and_verify_json(staging / "metadata.json", meta)
        os.replace(staging, target)
    except Exception:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise

    return verify_checkpoint(target, expected_config=expected_config)


def recover_interrupted_run(
    checkpoints_root: Path,
    *,
    expected_config: dict[str, Any] | None = None,
    cleanup_staging: bool = True,
) -> dict[str, Any]:
    """Detect incomplete staging directories and return the newest verified checkpoint for resume."""
    if not checkpoints_root.is_dir():
        return {"status": "BLOCKED", "reason": "CHECKPOINTS_ROOT_MISSING", "cleaned_staging": [], "selected": None}

    cleaned_staging: list[str] = []
    valid: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for entry in sorted(checkpoints_root.iterdir(), key=lambda p: p.name):
        if not entry.is_dir():
            continue
        if entry.name.startswith(".staging."):
            if cleanup_staging:
                shutil.rmtree(entry, ignore_errors=True)
            cleaned_staging.append(entry.name)
            continue
        check = verify_checkpoint(entry, expected_config=expected_config)
        if check["status"] == "PASS":
            valid.append(check)
        else:
            rejected.append({"dir": entry.name, "errors": check["errors"]})

    valid.sort(key=lambda item: (int(item.get("step") or 0), str(item.get("metadata", {}).get("created_at", ""))), reverse=True)
    selected = valid[0] if valid else None
    return {
        "status": "PASS" if selected else "BLOCKED",
        "cleaned_staging": cleaned_staging,
        "valid_count": len(valid),
        "rejected": rejected,
        "selected": {
            "checkpoint_id": selected["checkpoint_id"],
            "checkpoint_dir": selected["checkpoint_dir"],
            "step": selected["step"],
            "compatibility_family": selected["compatibility_family"],
            "is_last_known_good": selected["is_last_known_good"],
        }
        if selected
        else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Safe ZYRQUEN checkpoint manager")
    sub = parser.add_subparsers(dest="cmd", required=True)

    ver_p = sub.add_parser("verify")
    ver_p.add_argument("--checkpoint-dir", type=Path, required=True)
    ver_p.add_argument("--config", type=Path, required=False)

    rec_p = sub.add_parser("recover")
    rec_p.add_argument("--root", type=Path, required=True)
    rec_p.add_argument("--config", type=Path, required=False)
    rec_p.add_argument("--no-cleanup", action="store_true")

    args = parser.parse_args()
    if args.cmd == "verify":
        cfg = json.loads(args.config.read_text(encoding="utf-8")) if args.config else None
        res = verify_checkpoint(args.checkpoint_dir, expected_config=cfg)
        print(json.dumps({k: v for k, v in res.items() if k != "metadata"}, indent=2))
        return 0 if res["status"] == "PASS" else 1
    if args.cmd == "recover":
        cfg = json.loads(args.config.read_text(encoding="utf-8")) if args.config else None
        res = recover_interrupted_run(args.root, expected_config=cfg, cleanup_staging=not args.no_cleanup)
        print(json.dumps(res, indent=2))
        return 0 if res["status"] == "PASS" else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
