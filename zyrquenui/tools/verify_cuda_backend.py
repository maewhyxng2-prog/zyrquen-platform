#!/usr/bin/env python3
"""Pre-training verification suite for ZYRQUEN V2 Native PyTorch CUDA Backend.

Verifies:
1. CUDA availability & GPU device identity (supports Tesla T4 detection)
2. Tensor device placement across all parameters, buffers, inputs, and logits
3. Legacy Python-List Forward vs CUDA Tensor Forward parity
4. Legacy Python-List Loss vs CUDA Tensor Loss parity
5. Parameter mapping & weight preservation integrity
6. Gradient finite & Autograd correctness check
7. Optimizer parameter delta verification (isolated clone; never mutates original model)
8. Checkpoint save/reload roundtrip verification (global_step, optimizer, history, logits)
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
for _p in (str(PYTHON_CORE), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from v2.zyrquen_v2_pure import (  # noqa: E402
    EOS_TOKEN_ID,
    PureContinualTrainerV2,
    PureNativeTransformerLMV2,
    PureZyrquenV2Config,
    TORCH_AVAILABLE,
    get_cuda_device_summary,
    verify_v2_gradients,
)
from v2.zyrquen_v2_trainer import ByteTokenizer  # noqa: E402


def run_cuda_verification_suite(
    *,
    checkpoint_path: Optional[Path] = None,
    expected_sha256: Optional[str] = None,
    allow_cpu_fallback: bool = False,
    forward_atol: float = 1e-4,
    loss_atol: float = 1e-4,
    probe_text: str = "def add(a, b):\n    return a + b\n",
) -> Dict[str, Any]:
    if not TORCH_AVAILABLE:
        raise RuntimeError(
            "PyTorch ('torch') is NOT installed in this runtime. "
            "Install requirements-colab.txt on Google Colab T4 GPU."
        )
    import torch

    cuda_info = get_cuda_device_summary()
    if not cuda_info["cuda_available"] and not allow_cpu_fallback:
        raise RuntimeError(
            "CUDA is NOT available (torch.cuda.is_available() == False). "
            "Switch Colab Runtime to Tesla T4 GPU before running CUDA verification."
        )

    target_backend = "cuda" if cuda_info["cuda_available"] else "torch"
    target_device = torch.device("cuda:0") if cuda_info["cuda_available"] else torch.device("cpu")
    tok = ByteTokenizer()

    # Load real checkpoint if provided; otherwise construct a synthetic test model ONLY when no checkpoint was supplied
    loaded_checkpoint_meta: Optional[Dict[str, Any]] = None
    if checkpoint_path is not None:
        trainer = PureContinualTrainerV2.load_checkpoint(
            checkpoint_path,
            tok,
            expected_sha256=expected_sha256,
            resume_optimizer=True,
            restore_continual_state=True,
            backend=target_backend,
            device=target_device,
        )
        model = trainer.model
        loaded_checkpoint_meta = {
            "path": str(checkpoint_path),
            "global_step": trainer.global_step,
            "optimizer_resume_info": trainer.optimizer_resume_info,
            "replay_buffer_len": len(trainer.replay_buffer),
        }
    else:
        cfg = PureZyrquenV2Config(
            vocab_size=tok.vocab_size,
            d_model=24,
            n_heads=2,
            n_layers=2,
            d_ff=48,
            base_seq_len=64,
            max_seq_len=128,
            seed=42,
        )
        model = PureNativeTransformerLMV2(cfg, backend=target_backend, device=target_device)
        trainer = PureContinualTrainerV2(model, tok, lr=0.008, seed=42)

    assert model.torch_model is not None
    tm = model.torch_model

    # 1 & 2. Device & Tensor Placement Check
    placement = model.verify_device_placement()

    # 3. Parameter Mapping Integrity
    mapping = tm.parameter_mapping()
    expected_tensor_count = 2 + 9 * model.cfg.n_layers + 1
    param_mapping_ok = len(mapping) == expected_tensor_count and all(
        torch.isfinite(p).all().item() for _, p in mapping
    )

    # 4. Legacy Forward vs CUDA Forward Parity
    probe_ids = tok.encode(probe_text, add_eos=True)[: model.cfg.max_seq_len]
    if len(probe_ids) < 2:
        probe_ids = [65, 66, 67, EOS_TOKEN_ID]
    inp_ids = probe_ids[:-1]
    tgt_ids = probe_ids[1:]

    legacy_logits = model.legacy_forward_reference(inp_ids)
    legacy_t = torch.tensor(legacy_logits, dtype=torch.float64)

    tm.eval()
    with torch.no_grad():
        inp_t = torch.tensor(inp_ids, dtype=torch.long, device=tm.device)
        cuda_logits_t = model.forward_tensor(inp_t)
        assert cuda_logits_t.device.type == target_device.type, (
            f"Output logits on {cuda_logits_t.device}, expected {target_device}"
        )
        cuda_t = cuda_logits_t.detach().cpu().to(dtype=torch.float64)

    diff_t = (cuda_t - legacy_t).abs()
    fwd_max_diff = float(diff_t.max().item())
    fwd_mean_diff = float(diff_t.mean().item())
    argmax_match = bool(
        torch.equal(torch.argmax(cuda_t, dim=-1), torch.argmax(legacy_t, dim=-1))
    )
    forward_parity_ok = bool(fwd_max_diff <= forward_atol and argmax_match)

    # 5. Legacy Loss vs CUDA Loss Parity
    legacy_loss, legacy_correct, legacy_valid = model.legacy_loss_reference(inp_ids, tgt_ids)
    with torch.no_grad():
        tgt_t = torch.tensor(tgt_ids, dtype=torch.long, device=tm.device)
        cuda_loss_t, cuda_correct, cuda_valid = tm.compute_loss(inp_t, tgt_t)
        cuda_loss = float(cuda_loss_t.item())
    loss_abs_diff = abs(cuda_loss - legacy_loss)
    loss_parity_ok = bool(
        loss_abs_diff <= loss_atol
        and cuda_correct == legacy_correct
        and cuda_valid == legacy_valid
    )

    # 6. Gradient Finite Check & Autograd Check
    grad_check = verify_v2_gradients(seed=7, backend=target_backend)
    tm.train()
    tm.zero_grad(set_to_none=True)
    live_loss_t, _, _ = tm.compute_loss(inp_t, tgt_t)
    live_loss_t.backward()
    live_grads_finite = True
    live_grads_nonzero = False
    live_grad_devices_ok = True
    for _, p in mapping:
        if p.grad is None:
            live_grads_finite = False
            continue
        if p.grad.device.type != target_device.type:
            live_grad_devices_ok = False
        if not torch.isfinite(p.grad).all().item():
            live_grads_finite = False
        if float(p.grad.abs().sum().item()) > 0.0:
            live_grads_nonzero = True
    tm.zero_grad(set_to_none=True)
    gradient_check_ok = bool(
        grad_check["passed"] and live_grads_finite and live_grads_nonzero and live_grad_devices_ok
    )

    # 7. Optimizer Parameter Delta (isolated clone so source trainer/weights stay untouched!)
    clone_model = PureNativeTransformerLMV2(
        copy.deepcopy(model.cfg), backend=target_backend, device=target_device
    )
    clone_model.params = model.params
    clone_trainer = PureContinualTrainerV2(
        clone_model,
        tok,
        lr=max(trainer.lr, 1e-3),
        min_lr_ratio=trainer.min_lr_ratio,
        warmup_steps=trainer.warmup_steps,
        total_decay_steps=trainer.total_decay_steps,
        weight_decay=trainer.weight_decay,
        consolidation_lambda=0.0,
        seed=42,
    )
    clone_trainer.global_step = trainer.global_step
    if trainer.optimizer_resume_info.get("m_state_present"):
        clone_trainer.m_state = trainer.m_state
    if trainer.optimizer_resume_info.get("v_state_present"):
        clone_trainer.v_state = trainer.v_state
    clone_trainer._sync_torch_optimizer_steps(clone_trainer.global_step)

    assert clone_model.torch_model is not None
    before_params = {
        name: param.detach().clone()
        for name, param in clone_model.torch_model.parameter_mapping()
    }
    step_stats = clone_trainer.train_steps(
        [probe_text], steps=1, batch_size=1, replay_ratio=0.0
    )
    param_l2_delta_sq = 0.0
    changed_tensors = 0
    for name, param in clone_model.torch_model.parameter_mapping():
        delta = (param.detach() - before_params[name]).double()
        sq = float((delta * delta).sum().item())
        if sq > 0.0:
            changed_tensors += 1
            param_l2_delta_sq += sq
    param_l2_delta = math.sqrt(param_l2_delta_sq)
    optimizer_delta_ok = bool(
        param_l2_delta > 0.0
        and changed_tensors > 0
        and clone_trainer.global_step == trainer.global_step + 1
    )

    # 8. Checkpoint Save/Reload Verification (in temp directory)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_pt = Path(tmpdir) / "verify_cand.pt"
        _, pt_sha = clone_trainer.save_checkpoint(tmp_pt)
        reloaded = PureContinualTrainerV2.load_checkpoint(
            tmp_pt,
            tok,
            expected_sha256=pt_sha,
            resume_optimizer=True,
            restore_continual_state=True,
            backend=target_backend,
            device=target_device,
        )
        assert reloaded.model.torch_model is not None
        reloaded.model.torch_model.eval()
        clone_model.torch_model.eval()
        with torch.no_grad():
            l1 = clone_model.forward_tensor(inp_t)
            l2 = reloaded.model.forward_tensor(inp_t)
            reload_logits_diff = float((l1 - l2).abs().max().item())
        reload_ok = bool(
            reloaded.global_step == clone_trainer.global_step
            and reload_logits_diff == 0.0
            and len(reloaded.training_history) == len(clone_trainer.training_history)
            and reloaded.optimizer_resume_info["optimizer_state_complete"]
        )

    all_passed = bool(
        placement["all_on_target_device"]
        and param_mapping_ok
        and forward_parity_ok
        and loss_parity_ok
        and gradient_check_ok
        and optimizer_delta_ok
        and reload_ok
    )

    return {
        "passed": all_passed,
        "cuda_device": cuda_info,
        "device_placement": placement,
        "loaded_checkpoint": loaded_checkpoint_meta,
        "checks": {
            "parameter_mapping_integrity": {
                "passed": param_mapping_ok,
                "mapped_tensors": len(mapping),
                "expected_tensors": expected_tensor_count,
                "parameter_count": model.parameter_count(),
            },
            "legacy_vs_cuda_forward_parity": {
                "passed": forward_parity_ok,
                "max_abs_diff": fwd_max_diff,
                "mean_abs_diff": fwd_mean_diff,
                "argmax_match": argmax_match,
                "atol": forward_atol,
            },
            "legacy_vs_cuda_loss_parity": {
                "passed": loss_parity_ok,
                "legacy_loss": legacy_loss,
                "cuda_loss": cuda_loss,
                "abs_diff": loss_abs_diff,
                "correct_match": cuda_correct == legacy_correct,
                "atol": loss_atol,
            },
            "gradient_verification": {
                "passed": gradient_check_ok,
                "autograd_finite_diff_passed": grad_check["passed"],
                "autograd_max_rel_err": grad_check["max_relative_error"],
                "live_grads_finite": live_grads_finite,
                "live_grads_nonzero": live_grads_nonzero,
                "live_grad_devices_ok": live_grad_devices_ok,
            },
            "optimizer_parameter_delta": {
                "passed": optimizer_delta_ok,
                "l2_delta": param_l2_delta,
                "changed_tensors": changed_tensors,
                "step_loss": step_stats["final_loss"],
            },
            "checkpoint_save_reload": {
                "passed": reload_ok,
                "reload_logits_diff": reload_logits_diff,
                "restored_global_step": reloaded.global_step,
            },
        },
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify ZYRQUEN V2 PyTorch CUDA backend, parity, gradients, optimizer delta, and checkpoint reload."
    )
    parser.add_argument("--checkpoint", type=Path, default=None, help="Optional checkpoint (.json.gz or .pt) to verify")
    parser.add_argument("--expected-sha256", type=str, default=None)
    parser.add_argument("--allow-cpu", action="store_true", help="Allow PyTorch CPU fallback when CUDA is absent (diagnostics only)")
    parser.add_argument("--forward-atol", type=float, default=1e-4)
    parser.add_argument("--loss-atol", type=float, default=1e-4)
    args = parser.parse_args(argv)

    try:
        report = run_cuda_verification_suite(
            checkpoint_path=args.checkpoint,
            expected_sha256=args.expected_sha256,
            allow_cpu_fallback=args.allow_cpu,
            forward_atol=args.forward_atol,
            loss_atol=args.loss_atol,
        )
    except Exception as exc:
        print(json.dumps({"passed": False, "error": str(exc)}, indent=2, ensure_ascii=False))
        return 2

    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
