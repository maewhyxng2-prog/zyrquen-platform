"""Atomic checkpoint and evidence writers for ZYRQUEN training.

This module provides durable local writes only. It does not sync to Google Drive;
callers must perform and verify the remote copy separately.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import torch


def sha256_file(path: str | Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_replace(temp_path: Path, target_path: Path) -> None:
    # Flush file contents before rename; rename is atomic on the same filesystem.
    with temp_path.open("rb") as stream:
        os.fsync(stream.fileno())
    os.replace(temp_path, target_path)
    # Best-effort directory metadata flush for crash durability on POSIX.
    try:
        fd = os.open(str(target_path.parent), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def atomic_torch_save(payload: dict[str, Any], destination: str | Path) -> dict[str, Any]:
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    try:
        with temp.open("wb") as stream:
            torch.save(payload, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, target)
    finally:
        if temp.exists():
            temp.unlink()
    return {"path": str(target), "size_bytes": target.stat().st_size, "sha256": sha256_file(target)}


def atomic_write_json(payload: dict[str, Any], destination: str | Path) -> dict[str, Any]:
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    encoded = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    try:
        with temp.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        _atomic_replace(temp, target)
    finally:
        if temp.exists():
            temp.unlink()
    return {"path": str(target), "size_bytes": target.stat().st_size, "sha256": sha256_file(target)}



def atomic_copy_verified(source: str | Path, destination: str | Path) -> dict[str, Any]:
    """Copy a checkpoint to a recovery location and verify its bytes by read-back."""
    import shutil

    src = Path(source)
    dst = Path(destination)
    if not src.is_file():
        raise FileNotFoundError(f"Recovery source missing: {src}")
    if dst.exists():
        raise FileExistsError(f"Refusing to overwrite immutable recovery snapshot: {dst}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    temp = dst.with_name(dst.name + ".tmp")
    try:
        with src.open("rb") as source_stream, temp.open("wb") as target_stream:
            shutil.copyfileobj(source_stream, target_stream, length=8 * 1024 * 1024)
            target_stream.flush()
            os.fsync(target_stream.fileno())
        source_size = src.stat().st_size
        copied_size = temp.stat().st_size
        if copied_size != source_size:
            raise IOError(f"Recovery copy size mismatch: source={source_size}, copy={copied_size}")
        source_sha = sha256_file(src)
        copied_sha = sha256_file(temp)
        if copied_sha != source_sha:
            raise IOError("Recovery copy SHA-256 mismatch before publish")
        os.replace(temp, dst)
        # Verify the published destination by reading it again.
        final_size = dst.stat().st_size
        final_sha = sha256_file(dst)
        if final_size != source_size or final_sha != source_sha:
            raise IOError("Published recovery destination failed read-back verification")
        return {
            "status": "BACKED_UP_VERIFIED",
            "source": str(src),
            "destination": str(dst),
            "size_bytes": final_size,
            "sha256": final_sha,
        }
    finally:
        if temp.exists():
            temp.unlink()
