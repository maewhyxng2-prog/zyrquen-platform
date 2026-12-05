"""Single-point CUDA launch gate for ZYRQUEN V2 Continuous Coding Training."""

import hashlib
import json
import sys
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

REQUIRED_SCRIPTS: List[str] = [
    "coding_objective.py",
    "gpu_resume_pipeline.py",
    "bootstrap_cuda_resume.py",
    "cuda_precheck.py",
    "sync_drive_registry.py",
    "diverse_clean_train.jsonl",
    "coding_completion_pairs.jsonl",
    "drive_pipeline_registry.json",
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def evaluate_launch_gate(
    pipe_dir: Path = PIPE_DIR,
    drive_dir: Path = DRIVE_DIR,
    auto_run_if_ready: bool = True,
    stage_steps: int = 10,
    max_experiment_steps: int = 100,
    batch_size: int = 2,
) -> Dict[str, Any]:
    pipe_dir.mkdir(parents=True, exist_ok=True)
    drive_dir.mkdir(parents=True, exist_ok=True)
    if str(pipe_dir) not in sys.path:
        sys.path.insert(0, str(pipe_dir))

    ckpt_snap = {
        k: (p.stat().st_size, p.stat().st_mtime_ns, sha256_file(p))
        for k, p in PROTECTED_CKPTS.items()
        if p.is_file()
    }

    missing_drive = [f for f in REQUIRED_SCRIPTS if not (drive_dir / f).is_file()]
    restored: List[Dict[str, Any]] = []
    for f in REQUIRED_SCRIPTS:
        src = drive_dir / f
        dst = pipe_dir / f
        if src.is_file():
            h = sha256_file(src)
            dst.write_bytes(src.read_bytes())
            assert sha256_file(dst) == h, f"SHA-256 mismatch for {f}"
            restored.append({"file": f, "sha256": h, "verified": True})

    import cuda_precheck as cp
    pre = cp.run_preflight(pipe_dir=pipe_dir, drive_dir=drive_dir)

    ckpt_after = {
        k: (p.stat().st_size, p.stat().st_mtime_ns, sha256_file(p))
        for k, p in PROTECTED_CKPTS.items()
        if p.is_file()
    }
    assert ckpt_snap == ckpt_after, "Protected checkpoint changed during launch gate!"

    gate_open = bool(
        len(missing_drive) == 0
        and len(restored) == len(REQUIRED_SCRIPTS)
        and pre.get("ready_to_train_on_cuda") is True
    )

    controller_output: Any = None
    if gate_open and auto_run_if_ready:
        import bootstrap_cuda_resume as bcr
        controller_output = bcr.run_session_bootstrap_and_controller(
            stage_steps=stage_steps,
            max_experiment_steps=max_experiment_steps,
            batch_size=batch_size,
        )

    gate_report: Dict[str, Any] = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "pipe_dir": str(pipe_dir),
        "drive_dir": str(drive_dir),
        "missing_on_drive": missing_drive,
        "restored_verified_count": len(restored),
        "cuda_available": bool(pre.get("cuda", {}).get("cuda_available")),
        "disk_ok": bool(pre.get("disk", {}).get("disk_ok")),
        "gate_open": gate_open,
        "status": "LAUNCHED_ON_CUDA" if (gate_open and controller_output is not None) else "WAITING FOR CUDA",
        "cpu_training_executed": False,
        "protected_checkpoints_unchanged": True,
        "preflight": pre,
        "controller_output": controller_output,
    }

    out_local = pipe_dir / "cuda_launch_gate.json"
    out_drive = drive_dir / "cuda_launch_gate.json"
    out_local.write_text(json.dumps(gate_report, indent=2, ensure_ascii=False), encoding="utf-8")
    out_drive.write_bytes(out_local.read_bytes())
    assert sha256_file(out_local) == sha256_file(out_drive)
    gate_report["gate_report_sha256"] = sha256_file(out_local)
    return gate_report


if __name__ == "__main__":
    print(json.dumps(evaluate_launch_gate(auto_run_if_ready=False), indent=2, ensure_ascii=False))
