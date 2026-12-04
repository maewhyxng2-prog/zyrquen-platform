#!/usr/bin/env python3
"""GPU (CUDA / MPS) runtime diagnostic and readiness smoke tool for ZYRQUEN V2."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
for p in (str(PYTHON_CORE), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from v2.tpu_backend import (  # noqa: E402
    accelerator_sync_step,
    configure_gpu_precision,
    get_gpu_diagnostics,
    is_gpu_device,
    resolve_torch_device,
)


def run_gpu_smoke() -> Dict[str, Any]:
    diag = get_gpu_diagnostics()
    if not diag["torch_installed"]:
        return {
            "executed": False,
            "reason": "PyTorch not installed; PureNativeTransformerLMV2 CPU mode ready.",
        }

    from v2.zyrquen_v2_model import NativeTransformerLMV2, ZyrquenV2Config
    from v2.zyrquen_v2_trainer import ByteTokenizer, ContinualTrainerV2

    dev = resolve_torch_device(prefer_tpu=False, prefer_gpu=True)
    precision_mode = configure_gpu_precision(dev)
    tok = ByteTokenizer()
    cfg = ZyrquenV2Config(
        vocab_size=258,
        d_model=16,
        n_heads=2,
        n_layers=1,
        d_ff=32,
        base_seq_len=16,
        max_seq_len=32,
    )
    trainer = ContinualTrainerV2(NativeTransformerLMV2(cfg), tok, device=dev)
    stats = trainer.train_steps(
        ["zyrquen gpu readiness probe", "native continual learning gpu"],
        steps=1,
        batch_size=2,
        replay_ratio=0.0,
    )
    accelerator_sync_step(dev, sync_cuda=True)
    return {
        "executed": True,
        "device": str(dev),
        "is_gpu": is_gpu_device(dev),
        "precision_mode": precision_mode,
        "global_step": trainer.global_step,
        "final_loss": stats["final_loss"],
    }


def format_gpu_report(diag: Dict[str, Any], smoke: Optional[Dict[str, Any]] = None) -> str:
    lines = [
        "=== ZYRQUEN GPU (CUDA / MPS) Diagnostic ===",
        f"PyTorch          : {diag['torch_version'] or 'not installed'}",
        f"CUDA build       : {diag['torch_cuda_build']}",
        f"CUDA available   : {diag['cuda_available']} (devices={diag['device_count']})",
        f"MPS available    : {diag['mps_available']}",
        f"GPU visible      : {diag['gpu_visible_to_torch']}",
        f"Precision mode   : {diag['precision_mode']}",
        f"CUDA_VISIBLE_DEV : {diag['cuda_visible_devices']}",
    ]
    if diag["devices"]:
        for d in diag["devices"]:
            lines.append(
                f"  GPU[{d['index']}]         : {d['name']} | vram_gb={d['vram_gb']} | cc={d['compute_capability']}"
            )
    if diag["nvidia_smi_gpus"]:
        lines.append(f"nvidia-smi GPUs  : {diag['nvidia_smi_gpus']}")
        if not diag["cuda_available"]:
            lines.append(
                "Hint             : Hardware NVIDIA GPU detected by nvidia-smi, but PyTorch cannot access CUDA "
                "(likely +cpu PyTorch wheel installed; check Runtime -> Change runtime type -> T4 / L4 / A100 GPU)."
            )
    elif not diag["gpu_visible_to_torch"]:
        lines.append(
            "Hint             : No GPU allocated. Switch Colab Runtime -> T4/L4/A100 GPU, or continue "
            "PureNativeTransformerLMV2 CPU training directly."
        )
    if smoke is not None:
        lines.append(f"GPU Smoke        : {smoke}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect GPU (CUDA/MPS) status and run optional ZYRQUEN V2 smoke test.")
    parser.add_argument("--smoke", action="store_true", help="Run a non-destructive 1-step ContinualTrainerV2 smoke test")
    parser.add_argument("--json", action="store_true", help="Emit JSON diagnostic output")
    parser.add_argument("--strict", action="store_true", help="Exit with code 1 if no GPU is visible to PyTorch")
    args = parser.parse_args(argv)

    diag = get_gpu_diagnostics()
    smoke = run_gpu_smoke() if args.smoke else None
    payload = {"gpu": diag, "smoke": smoke}

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(format_gpu_report(diag, smoke=smoke))

    if args.strict and not diag["gpu_visible_to_torch"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
