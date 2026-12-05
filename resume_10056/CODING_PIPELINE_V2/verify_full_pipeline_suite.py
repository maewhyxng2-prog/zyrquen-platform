"""Read-only full suite integrity verifier for ZYRQUEN V2 Continuous Coding Pipeline."""

import hashlib
import json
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

SUITE_FILES: List[str] = [
    "coding_objective.py",
    "gpu_resume_pipeline.py",
    "bootstrap_cuda_resume.py",
    "cuda_precheck.py",
    "sync_drive_registry.py",
    "cuda_launch_gate.py",
    "diverse_clean_train.jsonl",
    "diverse_dataset_manifest.json",
    "standalone_diagnostics_step10056.json",
    "coding_completion_pairs.jsonl",
    "coding_pairs_quality_report.json",
    "drive_manifest_verification.json",
    "cuda_preflight_report.json",
    "drive_pipeline_registry.json",
    "cuda_launch_gate.json",
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_suite(pipe_dir: Path = PIPE_DIR, drive_dir: Path = DRIVE_DIR) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    all_ok = True

    for fname in SUITE_FILES:
        lp = pipe_dir / fname
        dp = drive_dir / fname
        l_ok = lp.is_file()
        d_ok = dp.is_file()
        l_hash = sha256_file(lp) if l_ok else None
        d_hash = sha256_file(dp) if d_ok else None
        matched = bool(l_ok and d_ok and l_hash == d_hash)
        if not matched:
            all_ok = False
        rows.append({
            "file": fname,
            "local_exists": l_ok,
            "drive_exists": d_ok,
            "sha256_match": matched,
            "local_size": lp.stat().st_size if l_ok else None,
            "drive_size": dp.stat().st_size if d_ok else None,
            "sha256": d_hash or l_hash,
        })

    ckpt_rows: List[Dict[str, Any]] = []
    for name, p in PROTECTED_CKPTS.items():
        ex = p.is_file()
        ckpt_rows.append({
            "name": name,
            "path": str(p),
            "exists": ex,
            "size_bytes": p.stat().st_size if ex else None,
            "sha256": sha256_file(p) if ex else None,
            "protected": True,
        })

    return {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "pipe_dir": str(pipe_dir),
        "drive_dir": str(drive_dir),
        "total_suite_files": len(SUITE_FILES),
        "all_suite_files_matched": all_ok,
        "files": rows,
        "protected_checkpoints": ckpt_rows,
        "cpu_training_executed": False,
        "status": "READY_WAITING_FOR_CUDA" if all_ok else "INCOMPLETE_SUITE",
    }


if __name__ == "__main__":
    print(json.dumps(verify_suite(), indent=2, ensure_ascii=False))
