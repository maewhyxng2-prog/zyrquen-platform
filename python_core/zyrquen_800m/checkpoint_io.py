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
