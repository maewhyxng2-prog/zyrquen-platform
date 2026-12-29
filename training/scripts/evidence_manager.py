"""Evidence, SHA-256 hashing, runtime detection, and read-back verification utilities."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VALID_STATUSES = ("PASS", "FAILED", "BLOCKED", "UNVERIFIED", "NOT RUN", "PREPARED")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def detect_runtime() -> dict[str, Any]:
    """Inspect actual Python/ML hardware capabilities without crashing if optional deps are missing."""
    packages = {
        name: importlib.util.find_spec(name) is not None
        for name in ("torch", "numpy", "safetensors", "tokenizers", "transformers")
    }
    cuda_available = False
    bf16_supported = False
    fp16_supported = False
    gpu_count = 0
    gpu_names: list[str] = []
    torch_version: str | None = None

    if packages["torch"]:
        try:
            import torch  # type: ignore

            torch_version = getattr(torch, "__version__", None)
            cuda_available = bool(torch.cuda.is_available())
            if cuda_available:
                gpu_count = int(torch.cuda.device_count())
                gpu_names = [str(torch.cuda.get_device_name(i)) for i in range(gpu_count)]
                bf16_fn = getattr(torch.cuda, "is_bf16_supported", None)
                bf16_supported = bool(bf16_fn()) if callable(bf16_fn) else False
                fp16_supported = True
        except Exception:
            cuda_available = False

    return {
        "timestamp": utc_now(),
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count() or 1,
        "packages": packages,
        "torch_version": torch_version,
        "cuda_available": cuda_available,
        "gpu_count": gpu_count,
        "gpu_names": gpu_names,
        "bf16_supported": bf16_supported,
        "fp16_supported": fp16_supported,
    }


def write_and_verify_json(target: Path, payload: dict[str, Any]) -> dict[str, Any]:
    """Atomically write JSON and read it back to verify byte-for-byte SHA-256 integrity."""
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = canonical_json(payload).encode("utf-8")
    expected_sha = sha256_bytes(raw)

    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

    read_back_sha = sha256_file(target)
    if read_back_sha != expected_sha:
        raise RuntimeError(f"READ_BACK_HASH_MISMATCH:{target}")
    return {
        "path": str(target),
        "bytes": len(raw),
        "sha256": read_back_sha,
        "read_back_verified": True,
    }


def write_sha256_manifest(manifest_path: Path, files: list[Path], base_dir: Path | None = None) -> dict[str, Any]:
    """Create SHA256SUMS.txt covering the provided files with deterministic sorted order."""
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    entries: list[dict[str, str]] = []
    for file_path in sorted(files, key=lambda p: str(p)):
        resolved = file_path.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"MANIFEST_FILE_MISSING:{file_path}")
        digest = sha256_file(resolved)
        rel = str(resolved.relative_to(base_dir.resolve())) if base_dir else str(file_path)
        rel = rel.replace(os.sep, "/")
        lines.append(f"{digest}  {rel}")
        entries.append({"path": rel, "sha256": digest})
    manifest_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"manifest": str(manifest_path), "count": len(entries), "entries": entries}


def verify_sha256_manifest(manifest_path: Path, base_dir: Path) -> dict[str, Any]:
    """Read back every file listed in SHA256SUMS.txt and verify SHA-256 digests."""
    if not manifest_path.is_file():
        return {"status": "FAILED", "reason": "MANIFEST_MISSING", "verified": 0, "failed": 0, "errors": []}
    lines = [ln.strip() for ln in manifest_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    verified = 0
    errors: list[str] = []
    for line in lines:
        parts = line.split(None, 1)
        if len(parts) != 2:
            errors.append(f"MALFORMED_LINE:{line}")
            continue
        expected, rel_path = parts
        target = (base_dir / rel_path).resolve()
        try:
            target.relative_to(base_dir.resolve())
        except ValueError:
            errors.append(f"PATH_ESCAPE:{rel_path}")
            continue
        if not target.is_file():
            errors.append(f"MISSING:{rel_path}")
            continue
        actual = sha256_file(target)
        if actual != expected:
            errors.append(f"HASH_MISMATCH:{rel_path}")
            continue
        verified += 1
    return {
        "status": "PASS" if not errors and verified == len(lines) else "FAILED",
        "total": len(lines),
        "verified": verified,
        "failed": len(errors),
        "errors": errors,
    }


def record_evidence_bundle(
    output_dir: Path,
    run_id: str,
    status: str,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    if status not in VALID_STATUSES:
        raise ValueError(f"INVALID_STATUS:{status}")
    payload = {
        "run_id": run_id,
        "status": status,
        "timestamp": utc_now(),
        "runtime": detect_runtime(),
        **metadata,
    }
    target = output_dir / f"{run_id}.evidence.json"
    info = write_and_verify_json(target, payload)
    return {**info, "status": status, "run_id": run_id}


def main() -> int:
    parser = argparse.ArgumentParser(description="ZYRQUEN training evidence manager")
    sub = parser.add_subparsers(dest="cmd", required=True)

    probe_p = sub.add_parser("probe-runtime")
    probe_p.add_argument("--out", type=Path, required=False)

    verify_p = sub.add_parser("verify-manifest")
    verify_p.add_argument("--manifest", type=Path, required=True)
    verify_p.add_argument("--base-dir", type=Path, default=Path("."))

    args = parser.parse_args()
    if args.cmd == "probe-runtime":
        info = detect_runtime()
        if args.out:
            write_and_verify_json(args.out, info)
        print(json.dumps(info, indent=2))
        return 0
    if args.cmd == "verify-manifest":
        result = verify_sha256_manifest(args.manifest, args.base_dir)
        print(json.dumps(result, indent=2))
        return 0 if result["status"] == "PASS" else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
