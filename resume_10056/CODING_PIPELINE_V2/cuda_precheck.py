"""CUDA & disk preflight check for ZYRQUEN V2 Continuous Coding Training."""

import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict

PIPE_DIR = Path("/tmp/zq_coding_pipeline_v2")
DRIVE_DIR = Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/coding_pipeline_v2_continuous")
MIN_FREE_BYTES = 2 * 1024 ** 3


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_preflight(pipe_dir: Path = PIPE_DIR, drive_dir: Path = DRIVE_DIR) -> Dict[str, Any]:
    pipe_dir.mkdir(parents=True, exist_ok=True)
    drive_dir.mkdir(parents=True, exist_ok=True)

    if str(pipe_dir) not in sys.path:
        sys.path.insert(0, str(pipe_dir))

    cuda_detail: Dict[str, Any] = {
        "cuda_available": False,
        "device_count": 0,
        "gpu_name": None,
        "vram_gb": 0.0,
        "torch_version": None,
        "torch_cuda_version": None,
    }
    try:
        import torch
        cuda_detail["torch_version"] = getattr(torch, "__version__", None)
        cuda_detail["torch_cuda_version"] = getattr(torch.version, "cuda", None)
        avail = bool(torch.cuda.is_available())
        cuda_detail["cuda_available"] = avail
        if avail:
            cnt = int(torch.cuda.device_count())
            cuda_detail["device_count"] = cnt
            props = torch.cuda.get_device_properties(0)
            cuda_detail["gpu_name"] = torch.cuda.get_device_name(0)
            cuda_detail["vram_gb"] = round(props.total_memory / (1024 ** 3), 2)
    except Exception as exc:
        cuda_detail["error"] = str(exc)

    tmp_free = int(shutil.disk_usage(pipe_dir).free)
    drv_free = int(shutil.disk_usage(drive_dir).free)

    report: Dict[str, Any] = {
        "cuda": cuda_detail,
        "disk": {
            "tmp_free_bytes": tmp_free,
            "tmp_free_gb": round(tmp_free / (1024 ** 3), 2),
            "drive_free_bytes": drv_free,
            "drive_free_gb": round(drv_free / (1024 ** 3), 2),
            "min_required_gb": round(MIN_FREE_BYTES / (1024 ** 3), 2),
            "disk_ok": min(tmp_free, drv_free) >= MIN_FREE_BYTES,
        },
        "ready_to_train_on_cuda": bool(
            cuda_detail["cuda_available"] and min(tmp_free, drv_free) >= MIN_FREE_BYTES
        ),
        "status": "READY_FOR_CUDA_TRAINING" if (
            cuda_detail["cuda_available"] and min(tmp_free, drv_free) >= MIN_FREE_BYTES
        ) else "WAITING FOR CUDA",
    }

    out_local = pipe_dir / "cuda_preflight_report.json"
    out_drive = drive_dir / "cuda_preflight_report.json"
    out_local.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    out_drive.write_bytes(out_local.read_bytes())
    assert sha256_file(out_local) == sha256_file(out_drive)
    report["report_sha256"] = sha256_file(out_local)
    return report


if __name__ == "__main__":
    print(json.dumps(run_preflight(), indent=2, ensure_ascii=False))
