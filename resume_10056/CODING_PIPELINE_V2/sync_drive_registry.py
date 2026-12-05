"""Sync and register verified pipeline artifacts on Google Drive without touching checkpoints."""

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

PIPE_DIR = Path("/tmp/zq_coding_pipeline_v2")
DRIVE_DIR = Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/coding_pipeline_v2_continuous")

PROTECTED_CKPTS: Dict[str, Path] = {
    "step10000": Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/checkpoints_9000_rng/v2_long9000_rng_step10000.json.gz"),
    "step10026": Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/checkpoints_9000_rng/v2_from10000_step10026.json.gz"),
    "step11000": Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/checkpoints_9000_rng/v2_long9000_rng_step11000.json.gz"),
    "step10056": Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/coding_exp_step10056_cuda/checkpoints/v2_exp_from10026_step10056.json.gz"),
}

MANAGED_FILES: List[str] = [
    "coding_objective.py",
    "gpu_resume_pipeline.py",
    "bootstrap_cuda_resume.py",
    "cuda_precheck.py",
    "diverse_clean_train.jsonl",
    "diverse_dataset_manifest.json",
    "standalone_diagnostics_step10056.json",
    "coding_completion_pairs.jsonl",
    "coding_pairs_quality_report.json",
    "drive_manifest_verification.json",
    "cuda_preflight_report.json",
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_and_sync_registry(
    pipe_dir: Path = PIPE_DIR,
    drive_dir: Path = DRIVE_DIR,
) -> Dict[str, Any]:
    pipe_dir.mkdir(parents=True, exist_ok=True)
    drive_dir.mkdir(parents=True, exist_ok=True)

    ckpt_before = {
        k: (p.stat().st_size, p.stat().st_mtime_ns, sha256_file(p))
        for k, p in PROTECTED_CKPTS.items()
        if p.is_file()
    }

    entries: List[Dict[str, Any]] = []
    for fname in MANAGED_FILES:
        src = pipe_dir / fname
        dst = drive_dir / fname
        if src.is_file():
            shutil.copy2(src, dst)
        if dst.is_file():
            h = sha256_file(dst)
            local_ok = src.is_file() and sha256_file(src) == h
            entries.append({
                "file": fname,
                "size_bytes": dst.stat().st_size,
                "sha256": h,
                "in_pipe_dir": src.is_file(),
                "in_drive_dir": True,
                "matched": local_ok,
            })

    ckpt_after = {
        k: (p.stat().st_size, p.stat().st_mtime_ns, sha256_file(p))
        for k, p in PROTECTED_CKPTS.items()
        if p.is_file()
    }
    assert ckpt_before == ckpt_after, "Protected checkpoint changed during registry sync!"

    registry: Dict[str, Any] = {
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "pipe_dir": str(pipe_dir),
        "drive_dir": str(drive_dir),
        "registered_count": len(entries),
        "all_matched": all(e["matched"] for e in entries),
        "artifacts": entries,
        "protected_checkpoints": [
            {
                "name": k,
                "path": str(PROTECTED_CKPTS[k]),
                "size_bytes": v[0],
                "sha256": v[2],
                "unchanged": True,
            }
            for k, v in ckpt_after.items()
        ],
    }

    out_local = pipe_dir / "drive_pipeline_registry.json"
    out_drive = drive_dir / "drive_pipeline_registry.json"
    out_local.write_text(json.dumps(registry, indent=2, ensure_ascii=False), encoding="utf-8")
    out_drive.write_bytes(out_local.read_bytes())
    assert sha256_file(out_local) == sha256_file(out_drive)
    registry["registry_sha256"] = sha256_file(out_local)
    return registry


if __name__ == "__main__":
    print(json.dumps(build_and_sync_registry(), indent=2, ensure_ascii=False))
