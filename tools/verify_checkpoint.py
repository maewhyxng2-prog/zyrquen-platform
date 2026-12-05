#!/usr/bin/env python3
"""Verify single checkpoint file integrity against an expected SHA-256 hash."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def compute_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute lowercase hexadecimal SHA-256 digest of a file using hashlib."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest().lower()


def verify_checkpoint(checkpoint_path: Path | str, expected_sha256: str) -> Dict[str, Any]:
    """Verify a checkpoint file against an expected SHA-256 hash and report valid or corrupted."""
    path = Path(checkpoint_path)
    normalized_expected = expected_sha256.strip().lower()
    if not _SHA256_RE.fullmatch(normalized_expected):
        raise ValueError(f"Expected SHA-256 must be a 64-character hex string, got: {expected_sha256!r}")

    if not path.exists():
        return {
            "path": str(path),
            "exists": False,
            "valid": False,
            "status": "CORRUPTED",
            "reason": "Checkpoint file does not exist",
            "size_bytes": 0,
            "expected_sha256": normalized_expected,
            "actual_sha256": None,
        }

    if not path.is_file():
        return {
            "path": str(path),
            "exists": True,
            "valid": False,
            "status": "CORRUPTED",
            "reason": "Checkpoint path is not a regular file",
            "size_bytes": 0,
            "expected_sha256": normalized_expected,
            "actual_sha256": None,
        }

    size_bytes = path.stat().st_size
    actual_sha256 = compute_sha256(path)
    is_valid = size_bytes > 0 and hmac.compare_digest(actual_sha256, normalized_expected)

    if is_valid:
        reason = "SHA-256 digest matches expected hash"
        status = "VALID"
    elif size_bytes == 0:
        reason = "Checkpoint file is empty (0 bytes)"
        status = "CORRUPTED"
    else:
        reason = "SHA-256 mismatch (file is corrupted or modified)"
        status = "CORRUPTED"

    return {
        "path": str(path),
        "exists": True,
        "valid": is_valid,
        "status": status,
        "reason": reason,
        "size_bytes": size_bytes,
        "expected_sha256": normalized_expected,
        "actual_sha256": actual_sha256,
    }


def format_verification_report(result: Dict[str, Any]) -> str:
    lines = [
        f"Status   : {result['status']} (valid={result['valid']})",
        f"File     : {result['path']} ({result['size_bytes']} bytes)",
        f"Expected : {result['expected_sha256']}",
        f"Actual   : {result['actual_sha256']}",
        f"Detail   : {result['reason']}",
    ]
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify checkpoint file integrity using hashlib SHA-256."
    )
    parser.add_argument("checkpoint_pos", nargs="?", type=Path, help="Path to checkpoint file")
    parser.add_argument("expected_pos", nargs="?", type=str, help="Expected 64-hex SHA-256 digest")
    parser.add_argument("--checkpoint", type=Path, dest="checkpoint_flag", help="Path to checkpoint file")
    parser.add_argument("--expected-sha256", type=str, dest="expected_flag", help="Expected 64-hex SHA-256 digest")
    parser.add_argument("--json", action="store_true", help="Print JSON verification result")
    args = parser.parse_args(argv)

    ckpt_path = args.checkpoint_flag or args.checkpoint_pos
    expected_sha = args.expected_flag or args.expected_pos

    if ckpt_path is None or expected_sha is None:
        parser.error("Both checkpoint path and expected SHA-256 hash are required.")

    try:
        result = verify_checkpoint(ckpt_path, expected_sha)
    except ValueError as exc:
        if args.json:
            print(json.dumps({"valid": False, "status": "INVALID_INPUT", "error": str(exc)}, indent=2))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(format_verification_report(result))

    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
