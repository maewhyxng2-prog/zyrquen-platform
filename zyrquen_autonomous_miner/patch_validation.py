import hashlib
import json
import subprocess
import tempfile
from pathlib import Path, PurePosixPath


FORMAT = "zyrquen.miner.patch_validation.v1"


class PatchValidationError(RuntimeError):
    pass


def _safe_relative_path(value):
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        raise PatchValidationError("Unsafe source path")
    return Path(*path.parts)


def validate_pair_patch(pair, timeout_seconds=10):
    """Apply an extracted patch to its before-image in a temporary directory.

    This verifies patch integrity and exact reconstruction only. It does not
    execute source code or establish that the change fixes a defect.
    """
    if timeout_seconds < 1 or timeout_seconds > 120:
        raise ValueError("timeout_seconds must be between 1 and 120")

    relative = _safe_relative_path(pair["path"])
    before = pair["before"]
    after = pair["after"]
    patch = pair["patch"]

    if not all(isinstance(x, str) for x in (before, after, patch)):
        raise PatchValidationError("before, after, and patch must be strings")

    before_bytes = before.encode("utf-8")
    after_bytes = after.encode("utf-8")
    before_sha = hashlib.sha256(before_bytes).hexdigest()
    after_sha = hashlib.sha256(after_bytes).hexdigest()

    if pair.get("before_sha256") != before_sha or pair.get("after_sha256") != after_sha:
        raise PatchValidationError("Source SHA-256 mismatch")

    with tempfile.TemporaryDirectory(prefix="zyrquen-patch-") as temp:
        root = Path(temp).resolve()
        target = (root / relative).resolve()
        if root not in target.parents:
            raise PatchValidationError("Patch target escapes temporary directory")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(before_bytes)

        patch_file = root / "change.patch"
        patch_file.write_text(patch, encoding="utf-8")

        check = subprocess.run(
            ["git", "apply", "--check", "--", str(patch_file)],
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if check.returncode:
            raise PatchValidationError("git apply --check failed: " + check.stderr.strip())

        applied = subprocess.run(
            ["git", "apply", "--", str(patch_file)],
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        if applied.returncode:
            raise PatchValidationError("git apply failed: " + applied.stderr.strip())

        actual = target.read_bytes()
        actual_sha = hashlib.sha256(actual).hexdigest()
        if actual_sha != after_sha or actual != after_bytes:
            raise PatchValidationError("Applied patch output differs from recorded after-image")

    return {
        "format": FORMAT,
        "pair_id": pair.get("pair_id"),
        "validation_status": "PATCH_APPLY_VERIFIED",
        "before_sha256": before_sha,
        "expected_after_sha256": after_sha,
        "actual_after_sha256": actual_sha,
        "patch_applied_in_temporary_directory": True,
        "tests_executed": False,
        "repair_correctness_verified": False,
    }


def validate_pairs_jsonl(input_path, output_path, timeout_seconds=10):
    source = Path(input_path)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_suffix(destination.suffix + ".tmp")
    counts = {"pairs_seen": 0, "patch_apply_verified": 0, "failed": 0}

    with source.open("r", encoding="utf-8") as reader, temp.open("w", encoding="utf-8") as writer:
        for line_number, line in enumerate(reader, 1):
            if not line.strip():
                continue
            pair = json.loads(line)
            counts["pairs_seen"] += 1
            try:
                result = validate_pair_patch(pair, timeout_seconds=timeout_seconds)
            except Exception as exc:
                result = {
                    "format": FORMAT,
                    "pair_id": pair.get("pair_id"),
                    "validation_status": "FAILED",
                    "error_type": type(exc).__name__,
                    "error": str(exc)[:1000],
                    "tests_executed": False,
                    "repair_correctness_verified": False,
                }
                counts["failed"] += 1
            else:
                counts["patch_apply_verified"] += 1
            writer.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + "\n")
        writer.flush()
        import os
        os.fsync(writer.fileno())
    temp.replace(destination)
    return counts
