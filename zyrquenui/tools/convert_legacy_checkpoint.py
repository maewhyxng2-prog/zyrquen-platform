#!/usr/bin/env python3
"""Convert a legacy ZYRQUEN V2 pure-Python checkpoint (.json.gz) into a verified
PyTorch tensor checkpoint (.pt) without altering weights or fabricating missing states.

Checks enforced:
- Source SHA-256 verification (against PR #56 manifest, sidecar, or --expected-sha256)
- Architecture & vocabulary compatibility (vocab_size=258, PAD=256, EOS=257, RoPE head_dim)
- Exact parameter mapping & shape integrity across all layers
- Weight preservation (no NaN/Inf, exact float comparison against source Python lists)
- Honest optimizer state (m_state / v_state) and global_step inspection
- Non-overwriting output into a new target directory with .sha256 sidecar
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
for _p in (str(PYTHON_CORE), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from checkpoint_hash import compute_file_sha256, save_checkpoint_sha256  # noqa: E402
from v2.zyrquen_v2_pure import (  # noqa: E402
    NativeTorchTransformerLMV2,
    PureZyrquenV2Config,
    TORCH_AVAILABLE,
    _apply_legacy_tree_to_torch_mapping,
    _is_non_empty_state_dict,
    validate_legacy_tree_structure,
)
from v2.zyrquen_v2_trainer import (  # noqa: E402
    BYTE_VOCAB_SIZE,
    EOS_TOKEN_ID,
    PAD_TOKEN_ID,
)

# Known PR #56 SHA-256 digests for authenticity checks
KNOWN_SHA256: Dict[str, str] = {
    "v2_continued_step4000.json.gz": "0ca27a632e85bc7fde764b9948ceb9ed16a53911d5773bd51b5cd7c722a5237d",
    "v2_continued_step4025.json.gz": "f4b33c82a27a0a3f05b468d2ff1cf297746f7a3aa85ecbc03ff0093f34c75314",
    "v2_teacher_transfer_step5000.json.gz": "76c85f56c615590906bee1f7893e22301f7be1d430130cd2b882e1921d9d72ed",
    "v2_teacher_transfer_run5000_step6000.json.gz": "3b7f0ed4de259a0b1db2135caf193c074409cadb3a599ae4656cfd4b3dffbca7",
}


def inspect_and_convert_legacy_checkpoint(
    source_path: str | Path,
    output_path: str | Path,
    *,
    expected_sha256: Optional[str] = None,
    dtype_str: str = "float32",
    target_device: str = "cpu",
) -> Dict[str, Any]:
    if not TORCH_AVAILABLE:
        raise RuntimeError(
            "PyTorch ('torch') is required to convert legacy checkpoints to .pt tensors."
        )
    import torch

    src = Path(source_path)
    dst = Path(output_path)
    if not src.is_file():
        raise FileNotFoundError(f"Source legacy checkpoint not found: {src}")
    if dst.resolve() == src.resolve():
        raise ValueError("Refusing to overwrite source checkpoint with converted output.")
    if dst.exists():
        raise FileExistsError(f"Refusing to overwrite existing output checkpoint: {dst}")

    actual_src_sha = compute_file_sha256(src)
    expected = expected_sha256 or KNOWN_SHA256.get(src.name)
    if expected is None:
        sidecar = Path(f"{src}.sha256")
        if sidecar.is_file():
            expected = sidecar.read_text(encoding="utf-8").strip().split()[0].lower()
    if expected is not None and actual_src_sha != expected.lower():
        raise ValueError(
            f"SHA-256 mismatch on {src.name}: actual={actual_src_sha} expected={expected}"
        )

    with gzip.open(src, "rb") as fh:
        data = json.loads(fh.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid checkpoint payload in {src}: expected JSON object")

    raw_cfg = data.get("config")
    if not isinstance(raw_cfg, dict):
        raise ValueError("Missing or invalid 'config' dict in legacy checkpoint")
    cfg = PureZyrquenV2Config(**raw_cfg)

    # Vocabulary compatibility checks
    vocab_ok = (
        cfg.vocab_size == BYTE_VOCAB_SIZE
        and cfg.pad_token_id == PAD_TOKEN_ID
        and cfg.eos_token_id == EOS_TOKEN_ID
    )
    if not vocab_ok:
        raise ValueError(
            f"Vocabulary mismatch: got vocab_size={cfg.vocab_size}, pad={cfg.pad_token_id}, "
            f"eos={cfg.eos_token_id}; expected ({BYTE_VOCAB_SIZE}, {PAD_TOKEN_ID}, {EOS_TOKEN_ID})"
        )

    if "params" not in data:
        raise KeyError("Missing 'params' in legacy checkpoint; refusing random initialization")
    validate_legacy_tree_structure(data["params"], cfg, label="params")

    torch_dtype = torch.float64 if dtype_str == "float64" else torch.float32
    dev = torch.device(target_device)
    if dev.type == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("Target device is CUDA but torch.cuda.is_available() is False")

    # Construct model shell without random weight fallback; load exact legacy values
    model = NativeTorchTransformerLMV2(cfg, device=dev, dtype=torch_dtype, init_weights=False)
    load_stats = model.load_legacy_params_dict(data["params"], strict=True)

    # Verify parameter finiteness & exact round-trip preservation
    max_preservation_diff = 0.0
    param_count = model.parameter_count()
    with torch.no_grad():
        mapping = model.parameter_mapping()
        raw_lookup = {
            "tok_emb": data["params"]["tok_emb"],
            "final_gamma": data["params"]["final_gamma"],
            "lm_head_w": data["params"]["lm_head_w"],
        }
        for i, lyr in enumerate(data["params"]["layers"]):
            for k, v in lyr.items():
                raw_lookup[f"layers.{i}.{k}"] = v
        for name, param in mapping:
            if not torch.isfinite(param).all():
                raise ValueError(f"Non-finite weights detected in converted tensor '{name}'")
            ref_t = torch.tensor(raw_lookup[name], device="cpu", dtype=torch.float64)
            got_t = param.detach().cpu().to(dtype=torch.float64)
            diff = float((got_t - ref_t).abs().max().item())
            max_preservation_diff = max(max_preservation_diff, diff)

    tol = 1e-12 if torch_dtype == torch.float64 else 1e-6
    if max_preservation_diff > tol:
        raise ValueError(
            f"Weight preservation check failed: max_abs_diff={max_preservation_diff} > tol={tol}"
        )

    global_step = int(data.get("global_step", 0))
    raw_m = data.get("m_state")
    raw_v = data.get("v_state")
    has_m = _is_non_empty_state_dict(raw_m)
    has_v = _is_non_empty_state_dict(raw_v)

    optimizer_state_dict: Optional[Dict[str, Any]] = None
    optimizer_note = "Complete m_state and v_state restored into AdamW state_dict."
    if has_m and has_v:
        validate_legacy_tree_structure(raw_m, cfg, label="m_state")
        validate_legacy_tree_structure(raw_v, cfg, label="v_state")
        m_map = _apply_legacy_tree_to_torch_mapping(
            model.parameter_mapping(), raw_m, device="cpu", dtype=torch_dtype
        )
        v_map = _apply_legacy_tree_to_torch_mapping(
            model.parameter_mapping(), raw_v, device="cpu", dtype=torch_dtype
        )
        opt = torch.optim.AdamW(
            model.parameters(),
            lr=float((data.get("trainer_hparams") or {}).get("lr", 0.008)),
            betas=(0.9, 0.95),
            eps=1e-8,
            weight_decay=float((data.get("trainer_hparams") or {}).get("weight_decay", 0.01)),
        )
        for name, param in model.parameter_mapping():
            st = opt.state[param]
            st["step"] = torch.tensor(float(global_step), dtype=torch.float32)
            st["exp_avg"] = m_map[name].clone()
            st["exp_avg_sq"] = v_map[name].clone()
        optimizer_state_dict = opt.state_dict()
    else:
        optimizer_note = (
            "WARNING: Legacy checkpoint is missing m_state and/or v_state; "
            "optimizer_state_dict was NOT fabricated and is set to None."
        )

    raw_anchor = data.get("anchor_params") or {}
    raw_imp = data.get("importance_diag") or {}
    anchor_tensors: Dict[str, Any] = {}
    imp_tensors: Dict[str, Any] = {}
    if raw_anchor:
        validate_legacy_tree_structure(raw_anchor, cfg, label="anchor_params")
        anchor_tensors = _apply_legacy_tree_to_torch_mapping(
            model.parameter_mapping(), raw_anchor, device="cpu", dtype=torch_dtype
        )
    if raw_imp:
        validate_legacy_tree_structure(raw_imp, cfg, label="importance_diag")
        imp_tensors = _apply_legacy_tree_to_torch_mapping(
            model.parameter_mapping(), raw_imp, device="cpu", dtype=torch_dtype
        )

    dst.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "zyrquen.v2.cuda_checkpoint",
        "converted_from": str(src),
        "converted_from_sha256": actual_src_sha,
        "config": asdict(cfg),
        "model_state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        "optimizer_state_dict": optimizer_state_dict,
        "global_step": global_step,
        "replay_buffer": list(data.get("replay_buffer", [])),
        "anchor_params": anchor_tensors,
        "importance_diag": imp_tensors,
        "trainer_hparams": dict(data.get("trainer_hparams") or {}),
        "training_history": list(data.get("training_history", [])),
    }
    torch.save(payload, dst)
    sidecar_path, dst_sha = save_checkpoint_sha256(dst)

    return {
        "status": "CONVERTED_AND_VERIFIED",
        "source_path": str(src),
        "source_sha256": actual_src_sha,
        "output_path": str(dst),
        "output_sha256": dst_sha,
        "sidecar_path": str(sidecar_path),
        "dtype": str(torch_dtype),
        "architecture": asdict(cfg),
        "vocabulary_compatible": vocab_ok,
        "parameter_count": param_count,
        "mapped_tensors": load_stats["mapped_tensors"],
        "max_weight_preservation_diff": max_preservation_diff,
        "global_step": global_step,
        "optimizer_state_available": bool(has_m and has_v),
        "m_state_present": has_m,
        "v_state_present": has_v,
        "optimizer_note": optimizer_note,
        "replay_buffer_len": len(payload["replay_buffer"]),
        "has_anchor_params": bool(anchor_tensors),
        "has_importance_diag": bool(imp_tensors),
    }


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Convert legacy ZYRQUEN V2 .json.gz checkpoint to verified PyTorch .pt checkpoint."
    )
    parser.add_argument("--source", type=Path, required=True, help="Path to legacy .json.gz checkpoint")
    parser.add_argument("--output", type=Path, required=True, help="New .pt output path (must not exist)")
    parser.add_argument("--expected-sha256", type=str, default=None)
    parser.add_argument("--dtype", choices=("float32", "float64"), default="float32")
    args = parser.parse_args(argv)

    report = inspect_and_convert_legacy_checkpoint(
        args.source,
        args.output,
        expected_sha256=args.expected_sha256,
        dtype_str=args.dtype,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
