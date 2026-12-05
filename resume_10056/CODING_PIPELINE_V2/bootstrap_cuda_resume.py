"""Session bootstrapper & CUDA-gated entrypoint for ZYRQUEN V2 Continuous Coding Training."""

import hashlib
import json
import sys
from pathlib import Path
from typing import Dict, List

PIPE_DIR = Path("/tmp/zq_coding_pipeline_v2")
DRIVE_DIR = Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/coding_pipeline_v2_continuous")

DEFAULT_SEED_CKPT = Path(
    "/content/drive/MyDrive/ZYRQUEN_BACKUP/coding_exp_step10056_cuda/checkpoints/v2_exp_from10026_step10056.json.gz"
)
DEFAULT_SEED_SHA256 = "54b9ef82807272a996591b47d59a22bab3ee9472237a11a1631591a54f7fb71f"

SYNC_ARTIFACTS: List[str] = [
    "coding_objective.py",
    "gpu_resume_pipeline.py",
    "diverse_clean_train.jsonl",
    "diverse_dataset_manifest.json",
    "standalone_diagnostics_step10056.json",
    "coding_completion_pairs.jsonl",
    "coding_pairs_quality_report.json",
    "drive_manifest_verification.json",
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def restore_from_drive(
    drive_dir: Path = DRIVE_DIR,
    local_dir: Path = PIPE_DIR,
    artifacts: List[str] = SYNC_ARTIFACTS,
) -> Dict[str, object]:
    local_dir.mkdir(parents=True, exist_ok=True)
    restored = []
    for name in artifacts:
        src = drive_dir / name
        if not src.is_file():
            continue
        dst = local_dir / name
        src_hash = sha256_file(src)
        dst.write_bytes(src.read_bytes())
        dst_hash = sha256_file(dst)
        assert src_hash == dst_hash, f"Hash mismatch after restore for {name}"
        restored.append({"file": name, "sha256": dst_hash, "verified": True})
    return {
        "restored_count": len(restored),
        "local_dir": str(local_dir),
        "drive_dir": str(drive_dir),
        "files": restored,
    }


def run_session_bootstrap_and_controller(
    stage_steps: int = 10,
    max_experiment_steps: int = 100,
    batch_size: int = 2,
) -> Dict[str, object]:
    restore_info = restore_from_drive()
    if str(PIPE_DIR) not in sys.path:
        sys.path.insert(0, str(PIPE_DIR))

    import gpu_resume_pipeline as grp

    dataset_jsonl = PIPE_DIR / "diverse_clean_train.jsonl"
    assert dataset_jsonl.is_file(), f"Missing dataset after restore: {dataset_jsonl}"
    assert DEFAULT_SEED_CKPT.is_file(), f"Missing protected seed checkpoint: {DEFAULT_SEED_CKPT}"

    ctrl_result = grp.run_continuous_controller(
        seed_checkpoint=DEFAULT_SEED_CKPT,
        dataset_jsonl=dataset_jsonl,
        work_dir=PIPE_DIR / "continuous_cuda",
        drive_dir=DRIVE_DIR,
        stage_steps=stage_steps,
        max_experiment_steps=max_experiment_steps,
        batch_size=batch_size,
        expected_seed_sha256=DEFAULT_SEED_SHA256,
    )
    return {
        "restore": restore_info,
        "controller": ctrl_result,
    }


if __name__ == "__main__":
    print(json.dumps(run_session_bootstrap_and_controller(), indent=2, ensure_ascii=False))
