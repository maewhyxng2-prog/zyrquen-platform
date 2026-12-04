"""ZYRQUEN V2 Native Transformer & Continual Trainer with Native PyTorch CUDA Backend.

Supports:
1. Native PyTorch CUDA Tensor Backend (Tesla T4 / CUDA GPUs, plus PyTorch CPU fallback)
   with tensor-based Embedding, RMSNorm, interleaved RoPE (with NTK context extension),
   Causal Multi-Head Attention, SwiGLU FFN, LM Head, and full PyTorch Autograd backward.
2. Legacy Pure-Python 3.11 Standard Library reference backend (`backend="pure"`) for
   environments without PyTorch and for exact Legacy-vs-CUDA forward/loss parity verification.
3. Lossless checkpoint interoperability (`.json.gz` legacy schema + `.pt` PyTorch schema)
   preserving model weights, AdamW optimizer states (m/v/step), continual-learning state
   (replay_buffer, anchor_params, importance_diag), and training_history.

Zero external pretrained weights, zero external AI APIs.
"""

from __future__ import annotations

import copy
import gzip
import io
import json
import math
import os
import random
import time
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from v2.zyrquen_v2_trainer import (
    BYTE_VOCAB_SIZE,
    EOS_TOKEN_ID,
    IGNORE_INDEX,
    PAD_TOKEN_ID,
    ByteTokenizer,
)

try:
    from checkpoint_hash import compute_file_sha256, save_checkpoint_sha256
except ImportError:
    from python_core.checkpoint_hash import compute_file_sha256, save_checkpoint_sha256

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F

    TORCH_AVAILABLE = True
    CUDA_AVAILABLE = bool(torch.cuda.is_available())
except ModuleNotFoundError:
    torch = None  # type: ignore[assignment]
    nn = None  # type: ignore[assignment]
    F = None  # type: ignore[assignment]
    TORCH_AVAILABLE = False
    CUDA_AVAILABLE = False


@dataclass
class PureZyrquenV2Config:
    vocab_size: int = BYTE_VOCAB_SIZE
    pad_token_id: int = PAD_TOKEN_ID
    eos_token_id: int = EOS_TOKEN_ID
    d_model: int = 24
    n_heads: int = 2
    n_layers: int = 2
    d_ff: int = 48
    base_seq_len: int = 64
    max_seq_len: int = 128
    rope_base: float = 10000.0
    seed: int = 42

    def __post_init__(self) -> None:
        if self.d_model % self.n_heads != 0:
            raise ValueError("d_model must be divisible by n_heads")
        if (self.d_model // self.n_heads) % 2 != 0:
            raise ValueError("head_dim must be even for RoPE")
        if self.max_seq_len < self.base_seq_len:
            raise ValueError("max_seq_len must be >= base_seq_len")


# ---------------------------------------------------------------------------
# Pure-Python 3.11 Reference Primitives (used when backend="pure" or for
# exact Legacy-vs-CUDA parity verification)
# ---------------------------------------------------------------------------


def _zeros(n: int) -> List[float]:
    return [0.0] * n


def _zeros_2d(rows: int, cols: int) -> List[List[float]]:
    return [[0.0] * cols for _ in range(rows)]


def _randn_matrix(
    rows: int, cols: int, std: float, rng: random.Random
) -> List[List[float]]:
    return [[rng.gauss(0.0, std) for _ in range(cols)] for _ in range(rows)]


def _precompute_rope(
    head_dim: int,
    max_seq_len: int,
    base_seq_len: int,
    rope_base: float,
) -> Tuple[List[List[float]], List[List[float]]]:
    """Compute RoPE cos/sin caches with NTK-aware scaling when max_seq_len > base_seq_len."""
    if max_seq_len > base_seq_len:
        scale_factor = max_seq_len / float(base_seq_len)
        eff_base = rope_base * (scale_factor ** (head_dim / max(head_dim - 2, 2)))
    else:
        eff_base = rope_base

    half = head_dim // 2
    inv_freq = [1.0 / (eff_base ** ((2.0 * i) / head_dim)) for i in range(half)]
    cos_tab: List[List[float]] = []
    sin_tab: List[List[float]] = []
    for pos in range(max_seq_len):
        c_row: List[float] = []
        s_row: List[float] = []
        for f in inv_freq:
            ang = pos * f
            c_row.append(math.cos(ang))
            s_row.append(math.sin(ang))
        cos_tab.append(c_row)
        sin_tab.append(s_row)
    return cos_tab, sin_tab


def _rmsnorm_forward(
    x: List[List[float]], gamma: List[float], eps: float = 1e-5
) -> Tuple[List[List[float]], Tuple[List[List[float]], List[float]]]:
    T = len(x)
    D = len(gamma)
    out = _zeros_2d(T, D)
    inv_rms = [0.0] * T
    u_cache = _zeros_2d(T, D)
    for t in range(T):
        xt = x[t]
        mean_sq = sum(v * v for v in xt) / D
        ir = 1.0 / math.sqrt(mean_sq + eps)
        inv_rms[t] = ir
        ut = u_cache[t]
        ot = out[t]
        for d in range(D):
            u = xt[d] * ir
            ut[d] = u
            ot[d] = u * gamma[d]
    return out, (u_cache, inv_rms)


def _rmsnorm_backward(
    dout: List[List[float]],
    gamma: List[float],
    cache: Tuple[List[List[float]], List[float]],
    dgamma: List[float],
) -> List[List[float]]:
    u_cache, inv_rms = cache
    T = len(dout)
    D = len(gamma)
    dx = _zeros_2d(T, D)
    for t in range(T):
        dot_t = dout[t]
        ut = u_cache[t]
        ir = inv_rms[t]
        dot_gu = 0.0
        for d in range(D):
            dgamma[d] += dot_t[d] * ut[d]
            dot_gu += (dot_t[d] * gamma[d]) * ut[d]
        mean_gu = dot_gu / D
        dxt = dx[t]
        for d in range(D):
            gu = dot_t[d] * gamma[d]
            dxt[d] = ir * (gu - ut[d] * mean_gu)
    return dx


def _linear_forward(
    x: List[List[float]], w: List[List[float]]
) -> List[List[float]]:
    T = len(x)
    in_d = len(w)
    out_d = len(w[0])
    out = _zeros_2d(T, out_d)
    for t in range(T):
        xt = x[t]
        ot = out[t]
        for i in range(in_d):
            xi = xt[i]
            if xi == 0.0:
                continue
            wi = w[i]
            for j in range(out_d):
                ot[j] += xi * wi[j]
    return out


def _linear_backward(
    dout: List[List[float]],
    x: List[List[float]],
    w: List[List[float]],
    dw: List[List[float]],
) -> List[List[float]]:
    T = len(dout)
    in_d = len(w)
    out_d = len(w[0])
    dx = _zeros_2d(T, in_d)
    for t in range(T):
        dt = dout[t]
        xt = x[t]
        dxt = dx[t]
        for i in range(in_d):
            xi = xt[i]
            wi = w[i]
            dwi = dw[i]
            acc = 0.0
            for j in range(out_d):
                dj = dt[j]
                acc += dj * wi[j]
                dwi[j] += xi * dj
            dxt[i] = acc
    return dx


def _silu(x: float) -> Tuple[float, float]:
    if x >= 0.0:
        z = math.exp(-x)
        sig = 1.0 / (1.0 + z)
    else:
        z = math.exp(x)
        sig = z / (1.0 + z)
    return x * sig, sig * (1.0 + x * (1.0 - sig))


def _init_pure_params_dict(cfg: PureZyrquenV2Config) -> Dict[str, Any]:
    rng = random.Random(cfg.seed)
    V, D, F_dim = cfg.vocab_size, cfg.d_model, cfg.d_ff
    emb_std = 0.02
    proj_std = 1.0 / math.sqrt(D)
    res_scale = 1.0 / math.sqrt(2 * cfg.n_layers)

    return {
        "tok_emb": _randn_matrix(V, D, emb_std, rng),
        "layers": [
            {
                "gamma1": [1.0] * D,
                "wq": _randn_matrix(D, D, proj_std, rng),
                "wk": _randn_matrix(D, D, proj_std, rng),
                "wv": _randn_matrix(D, D, proj_std, rng),
                "wo": _randn_matrix(D, D, proj_std * res_scale, rng),
                "gamma2": [1.0] * D,
                "w_gate": _randn_matrix(D, F_dim, proj_std, rng),
                "w_up": _randn_matrix(D, F_dim, proj_std, rng),
                "w_down": _randn_matrix(
                    F_dim, D, (1.0 / math.sqrt(F_dim)) * res_scale, rng
                ),
            }
            for _ in range(cfg.n_layers)
        ],
        "final_gamma": [1.0] * D,
        "lm_head_w": _randn_matrix(D, V, proj_std, rng),
    }


def _expected_param_shapes(cfg: PureZyrquenV2Config) -> Dict[str, Tuple[int, ...]]:
    V, D, F_dim = cfg.vocab_size, cfg.d_model, cfg.d_ff
    shapes: Dict[str, Tuple[int, ...]] = {
        "tok_emb": (V, D),
        "final_gamma": (D,),
        "lm_head_w": (D, V),
    }
    for i in range(cfg.n_layers):
        p = f"layers.{i}"
        shapes[f"{p}.gamma1"] = (D,)
        shapes[f"{p}.wq"] = (D, D)
        shapes[f"{p}.wk"] = (D, D)
        shapes[f"{p}.wv"] = (D, D)
        shapes[f"{p}.wo"] = (D, D)
        shapes[f"{p}.gamma2"] = (D,)
        shapes[f"{p}.w_gate"] = (D, F_dim)
        shapes[f"{p}.w_up"] = (D, F_dim)
        shapes[f"{p}.w_down"] = (F_dim, D)
    return shapes


def _nested_shape(obj: Any) -> Tuple[int, ...]:
    if TORCH_AVAILABLE and isinstance(obj, torch.Tensor):
        return tuple(int(s) for s in obj.shape)
    if isinstance(obj, list):
        if not obj:
            return (0,)
        if isinstance(obj[0], list):
            return (len(obj), len(obj[0]))
        return (len(obj),)
    raise TypeError(f"Unsupported parameter container type: {type(obj).__name__}")


def validate_legacy_tree_structure(
    tree: Dict[str, Any],
    cfg: PureZyrquenV2Config,
    *,
    label: str = "params",
) -> None:
    """Strictly verify all parameter keys and tensor/list shapes without fabricating missing entries."""
    if not isinstance(tree, dict):
        raise ValueError(f"{label} must be a dict, got {type(tree).__name__}")
    expected = _expected_param_shapes(cfg)
    for top_key in ("tok_emb", "layers", "final_gamma", "lm_head_w"):
        if top_key not in tree:
            raise KeyError(f"Missing required key '{top_key}' in {label}")
    if not isinstance(tree["layers"], list) or len(tree["layers"]) != cfg.n_layers:
        raise ValueError(
            f"{label}.layers length mismatch: expected {cfg.n_layers}, "
            f"got {len(tree['layers']) if isinstance(tree['layers'], list) else type(tree['layers']).__name__}"
        )

    for top_key in ("tok_emb", "final_gamma", "lm_head_w"):
        got_shape = _nested_shape(tree[top_key])
        if got_shape != expected[top_key]:
            raise ValueError(
                f"Shape mismatch for {label}.{top_key}: expected {expected[top_key]}, got {got_shape}"
            )

    layer_keys = ("gamma1", "wq", "wk", "wv", "wo", "gamma2", "w_gate", "w_up", "w_down")
    for idx, lyr in enumerate(tree["layers"]):
        if not isinstance(lyr, dict):
            raise ValueError(f"{label}.layers[{idx}] must be a dict")
        for lk in layer_keys:
            if lk not in lyr:
                raise KeyError(f"Missing key '{lk}' in {label}.layers[{idx}]")
            got_shape = _nested_shape(lyr[lk])
            exp_shape = expected[f"layers.{idx}.{lk}"]
            if got_shape != exp_shape:
                raise ValueError(
                    f"Shape mismatch for {label}.layers[{idx}].{lk}: expected {exp_shape}, got {got_shape}"
                )


def _pure_forward_with_params(
    params: Dict[str, Any],
    cfg: PureZyrquenV2Config,
    rope_cos: List[List[float]],
    rope_sin: List[List[float]],
    token_ids: List[int],
    *,
    record_cache: bool = False,
) -> Tuple[List[List[float]], Optional[Dict[str, Any]]]:
    T = len(token_ids)
    if T > cfg.max_seq_len:
        raise ValueError(f"Sequence length {T} exceeds max_seq_len={cfg.max_seq_len}")
    D = cfg.d_model
    H = cfg.n_heads
    dh = D // H
    half = dh // 2
    scale = 1.0 / math.sqrt(dh)

    tok_emb = params["tok_emb"]
    h = [list(tok_emb[tid]) for tid in token_ids]

    layer_caches: List[Dict[str, Any]] = []
    for lyr in params["layers"]:
        norm1, rms1_cache = _rmsnorm_forward(h, lyr["gamma1"])
        Q_raw = _linear_forward(norm1, lyr["wq"])
        K_raw = _linear_forward(norm1, lyr["wk"])
        V_mat = _linear_forward(norm1, lyr["wv"])

        Q_rot = _zeros_2d(T, D)
        K_rot = _zeros_2d(T, D)
        for t in range(T):
            ct = rope_cos[t]
            st = rope_sin[t]
            qt_raw = Q_raw[t]
            kt_raw = K_raw[t]
            qt_rot = Q_rot[t]
            kt_rot = K_rot[t]
            for hd in range(H):
                off = hd * dh
                for p in range(half):
                    i0 = off + 2 * p
                    i1 = i0 + 1
                    c = ct[p]
                    s = st[p]
                    q0, q1 = qt_raw[i0], qt_raw[i1]
                    k0, k1 = kt_raw[i0], kt_raw[i1]
                    qt_rot[i0] = q0 * c - q1 * s
                    qt_rot[i1] = q0 * s + q1 * c
                    kt_rot[i0] = k0 * c - k1 * s
                    kt_rot[i1] = k0 * s + k1 * c

        ctx = _zeros_2d(T, D)
        attn_weights: List[List[List[float]]] = []
        for hd in range(H):
            off = hd * dh
            hd_w: List[List[float]] = []
            for t in range(T):
                scores: List[float] = []
                max_s = -1e30
                qt = Q_rot[t]
                for s in range(t + 1):
                    ks = K_rot[s]
                    dot = sum(qt[off + k] * ks[off + k] for k in range(dh)) * scale
                    scores.append(dot)
                    if dot > max_s:
                        max_s = dot
                exps = [math.exp(sc - max_s) for sc in scores]
                denom = sum(exps) or 1.0
                probs = [e / denom for e in exps]
                hd_w.append(probs)
                ct = ctx[t]
                for s, pr in enumerate(probs):
                    vs = V_mat[s]
                    for k in range(dh):
                        ct[off + k] += pr * vs[off + k]
            attn_weights.append(hd_w)

        attn_out = _linear_forward(ctx, lyr["wo"])
        h_mid = [[h[t][d] + attn_out[t][d] for d in range(D)] for t in range(T)]

        norm2, rms2_cache = _rmsnorm_forward(h_mid, lyr["gamma2"])
        gate_pre = _linear_forward(norm2, lyr["w_gate"])
        up_pre = _linear_forward(norm2, lyr["w_up"])
        F_dim = cfg.d_ff
        gate_act = _zeros_2d(T, F_dim)
        gate_deriv = _zeros_2d(T, F_dim)
        swiglu = _zeros_2d(T, F_dim)
        for t in range(T):
            for j in range(F_dim):
                val, dv = _silu(gate_pre[t][j])
                gate_act[t][j] = val
                gate_deriv[t][j] = dv
                swiglu[t][j] = val * up_pre[t][j]
        ff_out = _linear_forward(swiglu, lyr["w_down"])
        h = [[h_mid[t][d] + ff_out[t][d] for d in range(D)] for t in range(T)]

        if record_cache:
            layer_caches.append(
                {
                    "norm1": norm1,
                    "rms1_cache": rms1_cache,
                    "Q_rot": Q_rot,
                    "K_rot": K_rot,
                    "V": V_mat,
                    "ctx": ctx,
                    "attn_weights": attn_weights,
                    "norm2": norm2,
                    "rms2_cache": rms2_cache,
                    "gate_act": gate_act,
                    "gate_deriv": gate_deriv,
                    "up_pre": up_pre,
                    "swiglu": swiglu,
                }
            )

    h_final, final_rms_cache = _rmsnorm_forward(h, params["final_gamma"])
    logits = _linear_forward(h_final, params["lm_head_w"])
    if not record_cache:
        return logits, None
    return logits, {
        "ids": list(token_ids),
        "h_final": h_final,
        "final_rms_cache": final_rms_cache,
        "layer_caches": layer_caches,
    }


def _pure_loss_only(
    params: Dict[str, Any],
    cfg: PureZyrquenV2Config,
    rope_cos: List[List[float]],
    rope_sin: List[List[float]],
    input_ids: List[int],
    target_ids: List[int],
) -> Tuple[float, int, int]:
    T = min(len(input_ids), len(target_ids))
    if T <= 0:
        return 0.0, 0, 0
    logits, _ = _pure_forward_with_params(
        params, cfg, rope_cos, rope_sin, input_ids[:T], record_cache=False
    )
    V = cfg.vocab_size
    total_loss = 0.0
    correct = 0
    valid_count = 0
    for t in range(T):
        tgt = target_ids[t]
        if tgt == IGNORE_INDEX:
            continue
        lt = logits[t]
        max_l = max(lt)
        exps = [math.exp(v - max_l) for v in lt]
        denom = sum(exps) or 1.0
        probs = [e / denom for e in exps]
        pred = max(range(V), key=lambda idx: probs[idx])
        if pred == tgt:
            correct += 1
        total_loss += -math.log(max(probs[tgt], 1e-12))
        valid_count += 1
    if valid_count == 0:
        return 0.0, 0, 0
    return total_loss / valid_count, correct, valid_count


# ---------------------------------------------------------------------------
# Backend & Device Helpers
# ---------------------------------------------------------------------------


def get_cuda_device_summary(device: Optional[Any] = None) -> Dict[str, Any]:
    if not TORCH_AVAILABLE:
        return {
            "torch_available": False,
            "cuda_available": False,
            "device": "pure_python",
            "device_name": None,
            "is_tesla_t4": False,
        }
    cuda_ok = bool(torch.cuda.is_available())
    resolved = str(device) if device is not None else ("cuda:0" if cuda_ok else "cpu")
    name: Optional[str] = None
    capability: Optional[Tuple[int, int]] = None
    total_mem_mb: Optional[float] = None
    if cuda_ok and resolved.startswith("cuda"):
        idx = 0
        if ":" in resolved:
            try:
                idx = int(resolved.split(":", 1)[1])
            except ValueError:
                idx = 0
        name = torch.cuda.get_device_name(idx)
        props = torch.cuda.get_device_properties(idx)
        capability = (int(props.major), int(props.minor))
        total_mem_mb = round(props.total_memory / (1024.0 * 1024.0), 1)
    return {
        "torch_available": True,
        "torch_version": str(torch.__version__),
        "cuda_available": cuda_ok,
        "device": resolved,
        "device_name": name,
        "compute_capability": capability,
        "total_memory_mb": total_mem_mb,
        "is_tesla_t4": bool(name and "T4" in name.upper()),
    }


def resolve_v2_backend(
    backend: Optional[str] = "auto",
    device: Optional[Any] = None,
) -> Tuple[str, Optional[Any]]:
    """Resolve execution backend ('cuda', 'torch', or 'pure') and torch.device."""
    mode = (backend or "auto").lower().strip()
    if mode == "pytorch":
        mode = "torch"
    if mode not in ("auto", "cuda", "torch", "pure"):
        raise ValueError(f"Unsupported backend={backend!r}; choose auto|cuda|torch|pure")

    if mode == "pure":
        return "pure", None

    if not TORCH_AVAILABLE:
        if mode in ("cuda", "torch"):
            raise RuntimeError(
                f"Backend '{mode}' requested but PyTorch ('torch') is not installed in this runtime."
            )
        return "pure", None

    if device is not None:
        dev = torch.device(device) if isinstance(device, str) else device
        if dev.type == "cuda" and not torch.cuda.is_available():
            raise RuntimeError(
                "CUDA device requested but torch.cuda.is_available() is False. "
                "Select a T4 GPU runtime before running on CUDA."
            )
        resolved_mode = "cuda" if dev.type == "cuda" else "torch"
        return resolved_mode, dev

    if mode == "cuda":
        if not torch.cuda.is_available():
            raise RuntimeError(
                "CUDA backend requested but torch.cuda.is_available() is False. "
                "Select a Tesla T4 GPU runtime."
            )
        return "cuda", torch.device("cuda:0")

    if mode == "torch":
        if torch.cuda.is_available():
            return "cuda", torch.device("cuda:0")
        from v2.tpu_backend import detect_xla_availability

        xla_info = detect_xla_availability()
        if xla_info["xla_available"] and xla_info["xla_device"] is not None:
            return "torch", xla_info["xla_device"]
        return "torch", torch.device("cpu")

    # mode == "auto": dynamically check torch.cuda.is_available() and torch.xla
    if torch.cuda.is_available():
        return "cuda", torch.device("cuda:0")
    from v2.tpu_backend import detect_xla_availability

    xla_info = detect_xla_availability()
    if xla_info["xla_available"] and xla_info["xla_device"] is not None:
        return "torch", xla_info["xla_device"]
    return "pure", None


# ---------------------------------------------------------------------------
# Native PyTorch CUDA Transformer Architecture (1:1 Mathematical Match)
# ---------------------------------------------------------------------------

if TORCH_AVAILABLE:

    def precompute_rope_tables_torch(
        head_dim: int,
        max_seq_len: int,
        base_seq_len: int,
        rope_base: float,
        *,
        device: Optional[torch.device] = None,
        dtype: torch.dtype = torch.float32,
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        """Compute interleaved RoPE cos/sin tables with NTK context scaling on device."""
        if max_seq_len > base_seq_len:
            scale_factor = max_seq_len / float(base_seq_len)
            eff_base = rope_base * (scale_factor ** (head_dim / max(head_dim - 2, 2)))
        else:
            eff_base = rope_base

        half = head_dim // 2
        idx = torch.arange(half, device=device, dtype=torch.float64)
        inv_freq = 1.0 / (eff_base ** ((2.0 * idx) / float(head_dim)))
        positions = torch.arange(max_seq_len, device=device, dtype=torch.float64)
        angles = torch.outer(positions, inv_freq)
        return angles.cos().to(dtype=dtype), angles.sin().to(dtype=dtype)

    def apply_interleaved_rope_torch(
        q: torch.Tensor,
        k: torch.Tensor,
        cos_tab: torch.Tensor,
        sin_tab: torch.Tensor,
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        """Apply interleaved pairwise RoPE matching PureNativeTransformerLMV2:
        (x_{2p}, x_{2p+1}) -> (x_{2p}*cos - x_{2p+1}*sin, x_{2p}*sin + x_{2p+1}*cos).
        Expected q, k shape: (B, T, H, dh).
        """
        bsz, seq_len, n_heads, head_dim = q.shape
        half = head_dim // 2
        cos = cos_tab[:seq_len].to(device=q.device, dtype=q.dtype).view(1, seq_len, 1, half)
        sin = sin_tab[:seq_len].to(device=q.device, dtype=q.dtype).view(1, seq_len, 1, half)

        q_pairs = q.view(bsz, seq_len, n_heads, half, 2)
        k_pairs = k.view(bsz, seq_len, n_heads, half, 2)

        q0, q1 = q_pairs[..., 0], q_pairs[..., 1]
        k0, k1 = k_pairs[..., 0], k_pairs[..., 1]

        q_rot = torch.stack([q0 * cos - q1 * sin, q0 * sin + q1 * cos], dim=-1)
        k_rot = torch.stack([k0 * cos - k1 * sin, k0 * sin + k1 * cos], dim=-1)
        return q_rot.view(bsz, seq_len, n_heads, head_dim), k_rot.view(
            bsz, seq_len, n_heads, head_dim
        )

    class PureRMSNorm(nn.Module):
        def __init__(self, d_model: int, eps: float = 1e-5) -> None:
            super().__init__()
            self.eps = eps
            self.gamma = nn.Parameter(torch.ones(d_model))

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            mean_sq = (x * x).mean(dim=-1, keepdim=True)
            inv_rms = torch.rsqrt(mean_sq + self.eps)
            return (x * inv_rms) * self.gamma

    class PureCausalAttention(nn.Module):
        def __init__(self, cfg: PureZyrquenV2Config) -> None:
            super().__init__()
            self.d_model = cfg.d_model
            self.n_heads = cfg.n_heads
            self.head_dim = cfg.d_model // cfg.n_heads
            self.scale = 1.0 / math.sqrt(self.head_dim)

            # Shapes match legacy (in_d, out_d) convention: x @ w
            self.wq = nn.Parameter(torch.empty(cfg.d_model, cfg.d_model))
            self.wk = nn.Parameter(torch.empty(cfg.d_model, cfg.d_model))
            self.wv = nn.Parameter(torch.empty(cfg.d_model, cfg.d_model))
            self.wo = nn.Parameter(torch.empty(cfg.d_model, cfg.d_model))

        def forward(
            self,
            x: torch.Tensor,
            rope_cos: torch.Tensor,
            rope_sin: torch.Tensor,
            attention_mask: Optional[torch.Tensor] = None,
        ) -> torch.Tensor:
            bsz, seq_len, d_model = x.shape
            q = torch.matmul(x, self.wq).view(bsz, seq_len, self.n_heads, self.head_dim)
            k = torch.matmul(x, self.wk).view(bsz, seq_len, self.n_heads, self.head_dim)
            v = torch.matmul(x, self.wv).view(bsz, seq_len, self.n_heads, self.head_dim)

            q, k = apply_interleaved_rope_torch(q, k, rope_cos, rope_sin)

            # (B, H, T, dh)
            q = q.transpose(1, 2)
            k = k.transpose(1, 2)
            v = v.transpose(1, 2)

            scores = torch.matmul(q, k.transpose(-2, -1)) * self.scale
            causal_mask = torch.triu(
                torch.ones(seq_len, seq_len, device=x.device, dtype=torch.bool),
                diagonal=1,
            )
            scores = scores.masked_fill(causal_mask.unsqueeze(0).unsqueeze(0), float("-inf"))
            if attention_mask is not None:
                key_pad = (~attention_mask.to(device=x.device, dtype=torch.bool)).unsqueeze(1).unsqueeze(2)
                scores = scores.masked_fill(key_pad, float("-inf"))

            probs = F.softmax(scores, dim=-1)
            ctx = torch.matmul(probs, v).transpose(1, 2).contiguous().view(bsz, seq_len, d_model)
            return torch.matmul(ctx, self.wo)

    class PureSwiGLUFFN(nn.Module):
        def __init__(self, cfg: PureZyrquenV2Config) -> None:
            super().__init__()
            # Shapes match legacy (in_d, out_d) convention: x @ w
            self.w_gate = nn.Parameter(torch.empty(cfg.d_model, cfg.d_ff))
            self.w_up = nn.Parameter(torch.empty(cfg.d_model, cfg.d_ff))
            self.w_down = nn.Parameter(torch.empty(cfg.d_ff, cfg.d_model))

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            gate = F.silu(torch.matmul(x, self.w_gate))
            up = torch.matmul(x, self.w_up)
            return torch.matmul(gate * up, self.w_down)

    class PureTransformerBlock(nn.Module):
        def __init__(self, cfg: PureZyrquenV2Config) -> None:
            super().__init__()
            self.norm1 = PureRMSNorm(cfg.d_model)
            self.attn = PureCausalAttention(cfg)
            self.norm2 = PureRMSNorm(cfg.d_model)
            self.ffn = PureSwiGLUFFN(cfg)

        def forward(
            self,
            x: torch.Tensor,
            rope_cos: torch.Tensor,
            rope_sin: torch.Tensor,
            attention_mask: Optional[torch.Tensor] = None,
        ) -> torch.Tensor:
            h_mid = x + self.attn(self.norm1(x), rope_cos, rope_sin, attention_mask=attention_mask)
            return h_mid + self.ffn(self.norm2(h_mid))

    class NativeTorchTransformerLMV2(nn.Module):
        """Native PyTorch (CUDA/CPU) Transformer matching PureNativeTransformerLMV2 1:1."""

        def __init__(
            self,
            cfg: PureZyrquenV2Config,
            *,
            device: Optional[Any] = None,
            dtype: torch.dtype = torch.float32,
            init_weights: bool = True,
        ) -> None:
            super().__init__()
            self.cfg = cfg
            self.tok_emb = nn.Parameter(torch.empty(cfg.vocab_size, cfg.d_model, dtype=dtype))
            self.layers = nn.ModuleList([PureTransformerBlock(cfg) for _ in range(cfg.n_layers)])
            self.final_gamma = nn.Parameter(torch.ones(cfg.d_model, dtype=dtype))
            self.lm_head_w = nn.Parameter(torch.empty(cfg.d_model, cfg.vocab_size, dtype=dtype))

            cos_tab, sin_tab = precompute_rope_tables_torch(
                cfg.d_model // cfg.n_heads,
                cfg.max_seq_len,
                cfg.base_seq_len,
                cfg.rope_base,
                dtype=dtype,
            )
            self.register_buffer("rope_cos", cos_tab, persistent=False)
            self.register_buffer("rope_sin", sin_tab, persistent=False)

            if init_weights:
                self.load_legacy_params_dict(_init_pure_params_dict(cfg), strict=True)
            if device is not None:
                self.to(device)

        @property
        def device(self) -> torch.device:
            return self.tok_emb.device

        @property
        def dtype(self) -> torch.dtype:
            return self.tok_emb.dtype

        def parameter_count(self) -> int:
            return sum(int(p.numel()) for p in self.parameters())

        def verify_device_placement(self, expected_device: Optional[Any] = None) -> Dict[str, Any]:
            target = (
                torch.device(expected_device)
                if isinstance(expected_device, str)
                else (expected_device or self.device)
            )
            mismatched: List[str] = []
            checked = 0
            for name, param in self.named_parameters():
                checked += 1
                if param.device.type != target.type or (
                    target.index is not None and param.device.index != target.index
                ):
                    mismatched.append(f"param:{name}@{param.device}")
            for name, buf in self.named_buffers():
                checked += 1
                if buf.device.type != target.type or (
                    target.index is not None and buf.device.index != target.index
                ):
                    mismatched.append(f"buffer:{name}@{buf.device}")
            if mismatched:
                raise RuntimeError(
                    f"Tensor device mismatch (expected {target}): {mismatched}"
                )
            return {
                "expected_device": str(target),
                "checked_tensors": checked,
                "all_on_target_device": True,
                "is_cuda": target.type == "cuda",
            }

        def extend_context(self, new_max_seq_len: int) -> None:
            if new_max_seq_len <= self.cfg.max_seq_len:
                return
            self.cfg.max_seq_len = int(new_max_seq_len)
            cos_tab, sin_tab = precompute_rope_tables_torch(
                self.cfg.d_model // self.cfg.n_heads,
                self.cfg.max_seq_len,
                self.cfg.base_seq_len,
                self.cfg.rope_base,
                device=self.device,
                dtype=self.dtype,
            )
            self.rope_cos = cos_tab
            self.rope_sin = sin_tab

        def _final_rmsnorm(self, x: torch.Tensor) -> torch.Tensor:
            mean_sq = (x * x).mean(dim=-1, keepdim=True)
            inv_rms = torch.rsqrt(mean_sq + 1e-5)
            return (x * inv_rms) * self.final_gamma

        def forward(
            self,
            input_ids: torch.Tensor,
            attention_mask: Optional[torch.Tensor] = None,
        ) -> torch.Tensor:
            if input_ids.dim() == 1:
                ids_2d = input_ids.unsqueeze(0)
                squeeze_batch = True
            elif input_ids.dim() == 2:
                ids_2d = input_ids
                squeeze_batch = False
            else:
                raise ValueError(f"input_ids must be 1D or 2D, got shape {tuple(input_ids.shape)}")

            seq_len = ids_2d.shape[1]
            if seq_len > self.cfg.max_seq_len:
                raise ValueError(
                    f"Sequence length {seq_len} exceeds max_seq_len={self.cfg.max_seq_len}"
                )
            if ids_2d.device != self.device:
                ids_2d = ids_2d.to(device=self.device)
            if attention_mask is not None and attention_mask.device != self.device:
                attention_mask = attention_mask.to(device=self.device)

            h = F.embedding(ids_2d.long(), self.tok_emb)
            for block in self.layers:
                h = block(h, self.rope_cos, self.rope_sin, attention_mask=attention_mask)
            h_final = self._final_rmsnorm(h)
            logits = torch.matmul(h_final, self.lm_head_w)
            return logits.squeeze(0) if squeeze_batch else logits

        def compute_loss(
            self,
            input_ids: torch.Tensor,
            target_ids: torch.Tensor,
            attention_mask: Optional[torch.Tensor] = None,
        ) -> Tuple[torch.Tensor, int, int]:
            logits = self.forward(input_ids, attention_mask=attention_mask)
            if target_ids.device != logits.device:
                target_ids = target_ids.to(device=logits.device)
            targets_long = target_ids.long()
            valid_mask = targets_long != IGNORE_INDEX
            valid_count = int(valid_mask.sum().item())
            if valid_count == 0:
                zero = logits.sum() * 0.0
                return zero, 0, 0
            loss = F.cross_entropy(
                logits.reshape(-1, self.cfg.vocab_size),
                targets_long.reshape(-1),
                ignore_index=IGNORE_INDEX,
            )
            with torch.no_grad():
                preds = torch.argmax(logits, dim=-1)
                correct = int(((preds == targets_long) & valid_mask).sum().item())
            return loss, correct, valid_count

        def parameter_mapping(self) -> List[Tuple[str, nn.Parameter]]:
            mapping: List[Tuple[str, nn.Parameter]] = [("tok_emb", self.tok_emb)]
            for idx, blk in enumerate(self.layers):
                p = f"layers.{idx}"
                mapping.extend(
                    [
                        (f"{p}.gamma1", blk.norm1.gamma),
                        (f"{p}.wq", blk.attn.wq),
                        (f"{p}.wk", blk.attn.wk),
                        (f"{p}.wv", blk.attn.wv),
                        (f"{p}.wo", blk.attn.wo),
                        (f"{p}.gamma2", blk.norm2.gamma),
                        (f"{p}.w_gate", blk.ffn.w_gate),
                        (f"{p}.w_up", blk.ffn.w_up),
                        (f"{p}.w_down", blk.ffn.w_down),
                    ]
                )
            mapping.extend([("final_gamma", self.final_gamma), ("lm_head_w", self.lm_head_w)])
            return mapping

        @torch.no_grad()
        def load_legacy_params_dict(
            self, params: Dict[str, Any], *, strict: bool = True
        ) -> Dict[str, Any]:
            if strict:
                validate_legacy_tree_structure(params, self.cfg, label="params")
            dev = self.device
            dt = self.dtype

            def _assign(target: torch.Tensor, raw: Any, name: str) -> float:
                src = (
                    raw.detach().to(device=dev, dtype=dt)
                    if isinstance(raw, torch.Tensor)
                    else torch.tensor(raw, device=dev, dtype=dt)
                )
                if tuple(src.shape) != tuple(target.shape):
                    raise ValueError(
                        f"Shape mismatch assigning '{name}': expected {tuple(target.shape)}, got {tuple(src.shape)}"
                    )
                if not torch.isfinite(src).all():
                    raise ValueError(f"Non-finite value detected while loading '{name}'")
                target.copy_(src)
                if isinstance(raw, torch.Tensor):
                    diff = float((target.double() - raw.detach().to(device=dev, dtype=torch.float64)).abs().max().item())
                else:
                    src64 = torch.tensor(raw, device=dev, dtype=torch.float64)
                    diff = float((target.double() - src64).abs().max().item())
                return diff

            max_diff = 0.0
            max_diff = max(max_diff, _assign(self.tok_emb, params["tok_emb"], "tok_emb"))
            for idx, blk in enumerate(self.layers):
                lyr = params["layers"][idx]
                max_diff = max(max_diff, _assign(blk.norm1.gamma, lyr["gamma1"], f"layers.{idx}.gamma1"))
                max_diff = max(max_diff, _assign(blk.attn.wq, lyr["wq"], f"layers.{idx}.wq"))
                max_diff = max(max_diff, _assign(blk.attn.wk, lyr["wk"], f"layers.{idx}.wk"))
                max_diff = max(max_diff, _assign(blk.attn.wv, lyr["wv"], f"layers.{idx}.wv"))
                max_diff = max(max_diff, _assign(blk.attn.wo, lyr["wo"], f"layers.{idx}.wo"))
                max_diff = max(max_diff, _assign(blk.norm2.gamma, lyr["gamma2"], f"layers.{idx}.gamma2"))
                max_diff = max(max_diff, _assign(blk.ffn.w_gate, lyr["w_gate"], f"layers.{idx}.w_gate"))
                max_diff = max(max_diff, _assign(blk.ffn.w_up, lyr["w_up"], f"layers.{idx}.w_up"))
                max_diff = max(max_diff, _assign(blk.ffn.w_down, lyr["w_down"], f"layers.{idx}.w_down"))
            max_diff = max(max_diff, _assign(self.final_gamma, params["final_gamma"], "final_gamma"))
            max_diff = max(max_diff, _assign(self.lm_head_w, params["lm_head_w"], "lm_head_w"))
            return {"mapped_tensors": 2 + 9 * self.cfg.n_layers + 1, "max_abs_diff": max_diff}

        @torch.no_grad()
        def export_legacy_params_dict(self) -> Dict[str, Any]:
            return {
                "tok_emb": self.tok_emb.detach().cpu().tolist(),
                "layers": [
                    {
                        "gamma1": blk.norm1.gamma.detach().cpu().tolist(),
                        "wq": blk.attn.wq.detach().cpu().tolist(),
                        "wk": blk.attn.wk.detach().cpu().tolist(),
                        "wv": blk.attn.wv.detach().cpu().tolist(),
                        "wo": blk.attn.wo.detach().cpu().tolist(),
                        "gamma2": blk.norm2.gamma.detach().cpu().tolist(),
                        "w_gate": blk.ffn.w_gate.detach().cpu().tolist(),
                        "w_up": blk.ffn.w_up.detach().cpu().tolist(),
                        "w_down": blk.ffn.w_down.detach().cpu().tolist(),
                    }
                    for blk in self.layers
                ],
                "final_gamma": self.final_gamma.detach().cpu().tolist(),
                "lm_head_w": self.lm_head_w.detach().cpu().tolist(),
            }

    NativeCUDATransformerLMV2 = NativeTorchTransformerLMV2

else:

    class NativeTorchTransformerLMV2:  # type: ignore[no-redef]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            raise RuntimeError(
                "PyTorch ('torch') is required for NativeTorchTransformerLMV2."
            )

    NativeCUDATransformerLMV2 = NativeTorchTransformerLMV2


def _legacy_tree_from_torch_grads(model: "NativeTorchTransformerLMV2", zero_if_none: bool = True) -> Dict[str, Any]:
    def _to_list(param: Any) -> Any:
        if param.grad is not None:
            return param.grad.detach().cpu().tolist()
        if zero_if_none:
            return torch.zeros_like(param, device="cpu").tolist()
        return None

    return {
        "tok_emb": _to_list(model.tok_emb),
        "layers": [
            {
                "gamma1": _to_list(blk.norm1.gamma),
                "wq": _to_list(blk.attn.wq),
                "wk": _to_list(blk.attn.wk),
                "wv": _to_list(blk.attn.wv),
                "wo": _to_list(blk.attn.wo),
                "gamma2": _to_list(blk.norm2.gamma),
                "w_gate": _to_list(blk.ffn.w_gate),
                "w_up": _to_list(blk.ffn.w_up),
                "w_down": _to_list(blk.ffn.w_down),
            }
            for blk in model.layers
        ],
        "final_gamma": _to_list(model.final_gamma),
        "lm_head_w": _to_list(model.lm_head_w),
    }


def _apply_legacy_tree_to_torch_mapping(
    mapping: List[Tuple[str, Any]],
    tree: Dict[str, Any],
    *,
    device: Any,
    dtype: Any,
) -> Dict[str, Any]:
    """Convert a legacy nested-list dict (e.g. m_state, v_state, anchor_params, importance_diag)
    into a {param_name: torch.Tensor} dictionary on `device`, verifying keys & shapes."""
    out: Dict[str, Any] = {}
    lookup: Dict[str, Any] = {
        "tok_emb": tree.get("tok_emb"),
        "final_gamma": tree.get("final_gamma"),
        "lm_head_w": tree.get("lm_head_w"),
    }
    layers = tree.get("layers") or []
    for idx, lyr in enumerate(layers):
        if not isinstance(lyr, dict):
            continue
        for k, v in lyr.items():
            lookup[f"layers.{idx}.{k}"] = v

    for name, param in mapping:
        if name not in lookup or lookup[name] is None:
            raise KeyError(f"Missing legacy state entry '{name}'")
        raw = lookup[name]
        ten = (
            raw.detach().to(device=device, dtype=dtype)
            if isinstance(raw, torch.Tensor)
            else torch.tensor(raw, device=device, dtype=dtype)
        )
        if tuple(ten.shape) != tuple(param.shape):
            raise ValueError(
                f"Shape mismatch for state '{name}': expected {tuple(param.shape)}, got {tuple(ten.shape)}"
            )
        out[name] = ten
    return out


def _torch_mapping_to_legacy_tree(
    state_by_name: Dict[str, Any],
    n_layers: int,
) -> Dict[str, Any]:
    if not state_by_name:
        return {}
    layers = []
    for idx in range(n_layers):
        p = f"layers.{idx}"
        layers.append(
            {
                "gamma1": state_by_name[f"{p}.gamma1"].detach().cpu().tolist(),
                "wq": state_by_name[f"{p}.wq"].detach().cpu().tolist(),
                "wk": state_by_name[f"{p}.wk"].detach().cpu().tolist(),
                "wv": state_by_name[f"{p}.wv"].detach().cpu().tolist(),
                "wo": state_by_name[f"{p}.wo"].detach().cpu().tolist(),
                "gamma2": state_by_name[f"{p}.gamma2"].detach().cpu().tolist(),
                "w_gate": state_by_name[f"{p}.w_gate"].detach().cpu().tolist(),
                "w_up": state_by_name[f"{p}.w_up"].detach().cpu().tolist(),
                "w_down": state_by_name[f"{p}.w_down"].detach().cpu().tolist(),
            }
        )
    return {
        "tok_emb": state_by_name["tok_emb"].detach().cpu().tolist(),
        "layers": layers,
        "final_gamma": state_by_name["final_gamma"].detach().cpu().tolist(),
        "lm_head_w": state_by_name["lm_head_w"].detach().cpu().tolist(),
    }


# ---------------------------------------------------------------------------
# Unified Model Wrapper (`PureNativeTransformerLMV2`)
# ---------------------------------------------------------------------------


class PureNativeTransformerLMV2:
    """ZYRQUEN V2 Native Decoder Transformer supporting PyTorch CUDA and Pure-Python backends."""

    def __init__(
        self,
        cfg: PureZyrquenV2Config,
        *,
        backend: str = "auto",
        device: Optional[Any] = None,
        dtype: Optional[Any] = None,
    ) -> None:
        self.cfg = cfg
        resolved_backend, resolved_device = resolve_v2_backend(backend=backend, device=device)
        self.backend: str = resolved_backend
        self.device: Optional[Any] = resolved_device
        self.dtype: Optional[Any] = (
            (dtype if dtype is not None else torch.float32) if resolved_backend != "pure" else None
        )

        self.torch_model: Optional[NativeTorchTransformerLMV2] = None
        self._pure_params: Optional[Dict[str, Any]] = None
        self.rope_cos: List[List[float]] = []
        self.rope_sin: List[List[float]] = []

        if self.backend != "pure":
            assert TORCH_AVAILABLE and resolved_device is not None
            self.torch_model = NativeTorchTransformerLMV2(
                cfg, device=resolved_device, dtype=self.dtype, init_weights=True
            )
            self.rope_cos = self.torch_model.rope_cos.detach().cpu().tolist()
            self.rope_sin = self.torch_model.rope_sin.detach().cpu().tolist()
        else:
            self._pure_params = _init_pure_params_dict(cfg)
            self.rope_cos, self.rope_sin = _precompute_rope(
                cfg.d_model // cfg.n_heads,
                cfg.max_seq_len,
                cfg.base_seq_len,
                cfg.rope_base,
            )

    @property
    def is_torch_backend(self) -> bool:
        return self.torch_model is not None

    @property
    def is_cuda_backend(self) -> bool:
        return self.torch_model is not None and self.torch_model.device.type == "cuda"

    @property
    def params(self) -> Dict[str, Any]:
        if self.torch_model is not None:
            return self.torch_model.export_legacy_params_dict()
        assert self._pure_params is not None
        return self._pure_params

    @params.setter
    def params(self, value: Dict[str, Any]) -> None:
        validate_legacy_tree_structure(value, self.cfg, label="params")
        if self.torch_model is not None:
            self.torch_model.load_legacy_params_dict(value, strict=True)
        else:
            self._pure_params = value

    def verify_device_placement(self) -> Dict[str, Any]:
        if self.torch_model is not None:
            return self.torch_model.verify_device_placement(self.device)
        return {
            "expected_device": "pure_python",
            "checked_tensors": 0,
            "all_on_target_device": True,
            "is_cuda": False,
        }

    def extend_context(self, new_max_seq_len: int) -> None:
        if new_max_seq_len <= self.cfg.max_seq_len:
            return
        if self.torch_model is not None:
            self.torch_model.extend_context(new_max_seq_len)
            self.rope_cos = self.torch_model.rope_cos.detach().cpu().tolist()
            self.rope_sin = self.torch_model.rope_sin.detach().cpu().tolist()
        else:
            self.cfg.max_seq_len = int(new_max_seq_len)
            self.rope_cos, self.rope_sin = _precompute_rope(
                self.cfg.d_model // self.cfg.n_heads,
                self.cfg.max_seq_len,
                self.cfg.base_seq_len,
                self.cfg.rope_base,
            )

    def parameter_count(self) -> int:
        if self.torch_model is not None:
            return self.torch_model.parameter_count()
        total = 0

        def _count(obj: Any) -> None:
            nonlocal total
            if isinstance(obj, list):
                if obj and isinstance(obj[0], (float, int)):
                    total += len(obj)
                else:
                    for item in obj:
                        _count(item)
            elif isinstance(obj, dict):
                for val in obj.values():
                    _count(val)

        _count(self._pure_params)
        return total

    def zero_grads(self) -> Dict[str, Any]:
        V, D, F_dim = self.cfg.vocab_size, self.cfg.d_model, self.cfg.d_ff
        return {
            "tok_emb": _zeros_2d(V, D),
            "layers": [
                {
                    "gamma1": _zeros(D),
                    "wq": _zeros_2d(D, D),
                    "wk": _zeros_2d(D, D),
                    "wv": _zeros_2d(D, D),
                    "wo": _zeros_2d(D, D),
                    "gamma2": _zeros(D),
                    "w_gate": _zeros_2d(D, F_dim),
                    "w_up": _zeros_2d(D, F_dim),
                    "w_down": _zeros_2d(F_dim, D),
                }
                for _ in range(self.cfg.n_layers)
            ],
            "final_gamma": _zeros(D),
            "lm_head_w": _zeros_2d(D, V),
        }

    def forward_tensor(
        self,
        input_ids: Any,
        attention_mask: Optional[Any] = None,
    ) -> Any:
        if self.torch_model is None:
            raise RuntimeError("forward_tensor requires PyTorch/CUDA backend.")
        return self.torch_model.forward(input_ids, attention_mask=attention_mask)

    def legacy_forward_reference(self, token_ids: List[int]) -> List[List[float]]:
        """Run exact Pure-Python reference forward pass on current parameters (for parity tests)."""
        cos_ref, sin_ref = _precompute_rope(
            self.cfg.d_model // self.cfg.n_heads,
            self.cfg.max_seq_len,
            self.cfg.base_seq_len,
            self.cfg.rope_base,
        )
        logits, _ = _pure_forward_with_params(
            self.params, self.cfg, cos_ref, sin_ref, token_ids, record_cache=False
        )
        return logits

    def legacy_loss_reference(
        self, input_ids: List[int], target_ids: List[int]
    ) -> Tuple[float, int, int]:
        """Run exact Pure-Python reference loss on current parameters (for parity tests)."""
        cos_ref, sin_ref = _precompute_rope(
            self.cfg.d_model // self.cfg.n_heads,
            self.cfg.max_seq_len,
            self.cfg.base_seq_len,
            self.cfg.rope_base,
        )
        return _pure_loss_only(self.params, self.cfg, cos_ref, sin_ref, input_ids, target_ids)

    def forward(
        self, token_ids: List[int], *, record_cache: bool = False
    ) -> Tuple[List[List[float]], Optional[Dict[str, Any]]]:
        if self.torch_model is not None:
            if record_cache:
                raise RuntimeError(
                    "Legacy Python cache recording is disabled on PyTorch/CUDA backend; "
                    "use PyTorch Autograd via forward_tensor()/compute_loss()."
                )
            with torch.no_grad():
                ids_t = torch.tensor(token_ids, dtype=torch.long, device=self.torch_model.device)
                logits_t = self.torch_model.forward(ids_t)
                return logits_t.detach().cpu().tolist(), None

        assert self._pure_params is not None
        return _pure_forward_with_params(
            self._pure_params,
            self.cfg,
            self.rope_cos,
            self.rope_sin,
            token_ids,
            record_cache=record_cache,
        )

    def forward_loss_and_backward(
        self,
        input_ids: List[int],
        target_ids: List[int],
        grads: Optional[Dict[str, Any]] = None,
    ) -> Tuple[float, int, Dict[str, Any]]:
        T = min(len(input_ids), len(target_ids))
        if T <= 0:
            return 0.0, 0, (grads if grads is not None else self.zero_grads())

        if self.torch_model is not None:
            self.torch_model.zero_grad(set_to_none=True)
            inp_t = torch.tensor(input_ids[:T], dtype=torch.long, device=self.torch_model.device)
            tgt_t = torch.tensor(target_ids[:T], dtype=torch.long, device=self.torch_model.device)
            loss_t, correct, valid_count = self.torch_model.compute_loss(inp_t, tgt_t)
            if valid_count == 0:
                return 0.0, 0, (grads if grads is not None else self.zero_grads())
            loss_t.backward()
            step_grads = _legacy_tree_from_torch_grads(self.torch_model, zero_if_none=True)
            if grads is None:
                return float(loss_t.item()), correct, step_grads
            _accumulate_grad_trees(grads, step_grads)
            return float(loss_t.item()), correct, grads

        # Pure-Python analytical backprop
        assert self._pure_params is not None
        if grads is None:
            grads = self.zero_grads()

        logits, cache = self.forward(input_ids[:T], record_cache=True)
        assert cache is not None
        V = self.cfg.vocab_size
        D = self.cfg.d_model
        H = self.cfg.n_heads
        dh = D // H
        half = dh // 2
        scale = 1.0 / math.sqrt(dh)

        valid_count = sum(1 for t in range(T) if target_ids[t] != IGNORE_INDEX)
        if valid_count == 0:
            return 0.0, 0, grads
        inv_valid = 1.0 / valid_count

        dlogits = _zeros_2d(T, V)
        total_loss = 0.0
        correct = 0
        for t in range(T):
            tgt = target_ids[t]
            if tgt == IGNORE_INDEX:
                continue
            lt = logits[t]
            max_l = max(lt)
            exps = [math.exp(v - max_l) for v in lt]
            denom = sum(exps) or 1.0
            probs = [e / denom for e in exps]
            pred = max(range(V), key=lambda idx: probs[idx])
            if pred == tgt:
                correct += 1
            total_loss += -math.log(max(probs[tgt], 1e-12))
            dt = dlogits[t]
            for v in range(V):
                dt[v] = (probs[v] - (1.0 if v == tgt else 0.0)) * inv_valid

        dh_final = _linear_backward(
            dlogits,
            cache["h_final"],
            self._pure_params["lm_head_w"],
            grads["lm_head_w"],
        )
        dh_curr = _rmsnorm_backward(
            dh_final,
            self._pure_params["final_gamma"],
            cache["final_rms_cache"],
            grads["final_gamma"],
        )

        for l_idx in range(self.cfg.n_layers - 1, -1, -1):
            lyr = self._pure_params["layers"][l_idx]
            g_lyr = grads["layers"][l_idx]
            lc = cache["layer_caches"][l_idx]
            F_dim = self.cfg.d_ff

            dswiglu = _linear_backward(
                dh_curr, lc["swiglu"], lyr["w_down"], g_lyr["w_down"]
            )
            dgate_pre = _zeros_2d(T, F_dim)
            dup_pre = _zeros_2d(T, F_dim)
            for t in range(T):
                for j in range(F_dim):
                    ds = dswiglu[t][j]
                    dgate_pre[t][j] = ds * lc["up_pre"][t][j] * lc["gate_deriv"][t][j]
                    dup_pre[t][j] = ds * lc["gate_act"][t][j]

            dn2_gate = _linear_backward(
                dgate_pre, lc["norm2"], lyr["w_gate"], g_lyr["w_gate"]
            )
            dn2_up = _linear_backward(
                dup_pre, lc["norm2"], lyr["w_up"], g_lyr["w_up"]
            )
            dnorm2 = [
                [dn2_gate[t][d] + dn2_up[t][d] for d in range(D)] for t in range(T)
            ]
            dh_mid = _rmsnorm_backward(
                dnorm2, lyr["gamma2"], lc["rms2_cache"], g_lyr["gamma2"]
            )
            for t in range(T):
                for d in range(D):
                    dh_mid[t][d] += dh_curr[t][d]

            dctx = _linear_backward(dh_mid, lc["ctx"], lyr["wo"], g_lyr["wo"])
            dQ_rot = _zeros_2d(T, D)
            dK_rot = _zeros_2d(T, D)
            dV = _zeros_2d(T, D)
            Q_rot, K_rot, V_mat = lc["Q_rot"], lc["K_rot"], lc["V"]

            for hd in range(H):
                off = hd * dh
                hd_w = lc["attn_weights"][hd]
                for t in range(T):
                    probs = hd_w[t]
                    dct = dctx[t]
                    d_att = [0.0] * (t + 1)
                    for s in range(t + 1):
                        vs = V_mat[s]
                        pr = probs[s]
                        dvs = dV[s]
                        acc = 0.0
                        for k in range(dh):
                            gc = dct[off + k]
                            acc += gc * vs[off + k]
                            dvs[off + k] += pr * gc
                        d_att[s] = acc
                    dot_ap = sum(d_att[s] * probs[s] for s in range(t + 1))
                    qt = Q_rot[t]
                    dqt = dQ_rot[t]
                    for s in range(t + 1):
                        d_score = probs[s] * (d_att[s] - dot_ap) * scale
                        ks = K_rot[s]
                        dks = dK_rot[s]
                        for k in range(dh):
                            dqt[off + k] += d_score * ks[off + k]
                            dks[off + k] += d_score * qt[off + k]

            dQ_raw = _zeros_2d(T, D)
            dK_raw = _zeros_2d(T, D)
            for t in range(T):
                ct = self.rope_cos[t]
                st = self.rope_sin[t]
                for hd in range(H):
                    off = hd * dh
                    for p in range(half):
                        i0 = off + 2 * p
                        i1 = i0 + 1
                        c = ct[p]
                        s = st[p]
                        gq0, gq1 = dQ_rot[t][i0], dQ_rot[t][i1]
                        gk0, gk1 = dK_rot[t][i0], dK_rot[t][i1]
                        dQ_raw[t][i0] = gq0 * c + gq1 * s
                        dQ_raw[t][i1] = -gq0 * s + gq1 * c
                        dK_raw[t][i0] = gk0 * c + gk1 * s
                        dK_raw[t][i1] = -gk0 * s + gk1 * c

            dn1_q = _linear_backward(dQ_raw, lc["norm1"], lyr["wq"], g_lyr["wq"])
            dn1_k = _linear_backward(dK_raw, lc["norm1"], lyr["wk"], g_lyr["wk"])
            dn1_v = _linear_backward(dV, lc["norm1"], lyr["wv"], g_lyr["wv"])
            dnorm1 = [
                [dn1_q[t][d] + dn1_k[t][d] + dn1_v[t][d] for d in range(D)]
                for t in range(T)
            ]
            dh_attn = _rmsnorm_backward(
                dnorm1, lyr["gamma1"], lc["rms1_cache"], g_lyr["gamma1"]
            )
            dh_curr = [[dh_mid[t][d] + dh_attn[t][d] for d in range(D)] for t in range(T)]

        g_tok = grads["tok_emb"]
        for t, tid in enumerate(cache["ids"]):
            dt = dh_curr[t]
            gt = g_tok[tid]
            for d in range(D):
                gt[d] += dt[d]

        return total_loss * inv_valid, correct, grads

    def evaluate_texts(
        self, tokenizer: ByteTokenizer, texts: List[str]
    ) -> Dict[str, Any]:
        if self.torch_model is not None:
            total_loss = 0.0
            total_tokens = 0
            total_correct = 0
            was_training = self.torch_model.training
            self.torch_model.eval()
            with torch.no_grad():
                for text in texts:
                    ids = tokenizer.encode(text, add_eos=True)[: self.cfg.max_seq_len]
                    if len(ids) < 2:
                        continue
                    inp = torch.tensor(ids[:-1], dtype=torch.long, device=self.torch_model.device)
                    tgt_list = [
                        IGNORE_INDEX if (y == IGNORE_INDEX or y == tokenizer.pad_id) else y
                        for y in ids[1:]
                    ]
                    tgt = torch.tensor(tgt_list, dtype=torch.long, device=self.torch_model.device)
                    loss_t, correct, valid = self.torch_model.compute_loss(inp, tgt)
                    if valid > 0:
                        total_loss += float(loss_t.item()) * valid
                        total_tokens += valid
                        total_correct += correct
            self.torch_model.train(was_training)
            if total_tokens == 0:
                return {"loss": 0.0, "perplexity": 1.0, "accuracy": 0.0, "tokens": 0}
            avg_loss = total_loss / total_tokens
            return {
                "loss": round(avg_loss, 4),
                "perplexity": round(math.exp(min(avg_loss, 20.0)), 3),
                "accuracy": round(total_correct / total_tokens, 4),
                "tokens": total_tokens,
            }

        total_loss = 0.0
        total_tokens = 0
        total_correct = 0
        V = self.cfg.vocab_size
        for text in texts:
            ids = tokenizer.encode(text, add_eos=True)[: self.cfg.max_seq_len]
            if len(ids) < 2:
                continue
            inp = ids[:-1]
            tgt = ids[1:]
            logits, _ = self.forward(inp, record_cache=False)
            for t, y in enumerate(tgt):
                if y == IGNORE_INDEX or y == tokenizer.pad_id:
                    continue
                lt = logits[t]
                max_l = max(lt)
                exps = [math.exp(v - max_l) for v in lt]
                denom = sum(exps) or 1.0
                probs = [e / denom for e in exps]
                total_loss += -math.log(max(probs[y], 1e-12))
                total_tokens += 1
                pred = max(range(V), key=lambda idx: probs[idx])
                if pred == y:
                    total_correct += 1
        if total_tokens == 0:
            return {"loss": 0.0, "perplexity": 1.0, "accuracy": 0.0, "tokens": 0}
        avg_loss = total_loss / total_tokens
        return {
            "loss": round(avg_loss, 4),
            "perplexity": round(math.exp(min(avg_loss, 20.0)), 3),
            "accuracy": round(total_correct / total_tokens, 4),
            "tokens": total_tokens,
        }

    def generate_text(
        self, tokenizer: ByteTokenizer, prompt: str, max_new_tokens: int = 64
    ) -> str:
        ids = tokenizer.encode(prompt, add_eos=False)
        if self.torch_model is not None:
            was_training = self.torch_model.training
            self.torch_model.eval()
            cur = list(ids)
            with torch.no_grad():
                for _ in range(max_new_tokens):
                    window = cur[-self.cfg.max_seq_len :]
                    win_t = torch.tensor(window, dtype=torch.long, device=self.torch_model.device)
                    logits_t = self.torch_model.forward(win_t)[-1]
                    best_id = int(torch.argmax(logits_t).item())
                    if best_id == tokenizer.eos_id or best_id == tokenizer.pad_id:
                        break
                    cur.append(best_id)
            self.torch_model.train(was_training)
            return tokenizer.decode(cur, stop_at_eos=True)

        cur = list(ids)
        for _ in range(max_new_tokens):
            window = cur[-self.cfg.max_seq_len :]
            logits, _ = self.forward(window, record_cache=False)
            last_lt = logits[-1]
            best_id = max(range(len(last_lt)), key=lambda i: last_lt[i])
            if best_id == tokenizer.eos_id or best_id == tokenizer.pad_id:
                break
            cur.append(best_id)
        return tokenizer.decode(cur, stop_at_eos=True)


# ---------------------------------------------------------------------------
# Pure-Python Optimizer & Tree Utilities
# ---------------------------------------------------------------------------


def _accumulate_grad_trees(dst: Any, src: Any) -> None:
    if isinstance(dst, dict):
        for k in dst:
            _accumulate_grad_trees(dst[k], src[k])
    elif isinstance(dst, list):
        if dst and isinstance(dst[0], list):
            for r in range(len(dst)):
                _accumulate_grad_trees(dst[r], src[r])
        elif dst and isinstance(dst[0], (int, float)):
            for i in range(len(dst)):
                dst[i] += src[i]


def _grad_l2_norm(grads: Any, grad_scale: float) -> float:
    sq = 0.0

    def _walk(g: Any) -> None:
        nonlocal sq
        if isinstance(g, dict):
            for v in g.values():
                _walk(v)
        elif isinstance(g, list):
            if g and isinstance(g[0], (float, int)):
                for val in g:
                    gv = val * grad_scale
                    sq += gv * gv
            else:
                for item in g:
                    _walk(item)

    _walk(grads)
    return math.sqrt(sq)


def _align_optimizer_state(
    saved: Any, current: Any, orders: List[List[str]], shapes: Dict[str, Any]
) -> Any:
    """Match saved optimizer state to parameters by name.

    orders[0] is the order used now; later entries are orders used by older
    checkpoints. The saved order is identified from the state tensor shapes.
    """
    old, new = saved["param_groups"], current["param_groups"]

    def layout(order: List[str], count: int) -> List[List[str]]:
        if count == 1:
            return [list(order)]
        return [[n for n in order if n != "lm_head_w"], ["lm_head_w"]]

    matches: List[Dict[str, Any]] = []
    for order in orders:
        parts = layout(order, len(old))
        if [len(g["params"]) for g in old] != [len(x) for x in parts]:
            continue
        found = {
            name: saved["state"][idx]
            for group, part in zip(old, parts)
            for idx, name in zip(group["params"], part)
            if idx in saved["state"]
        }
        if all(
            tuple(st["exp_avg"].shape) == tuple(shapes[name])
            for name, st in found.items()
        ):
            if not any(
                found.keys() == m.keys() and all(found[k] is m[k] for k in m)
                for m in matches
            ):
                matches.append(found)
    if len(matches) != 1:
        raise ValueError("Cannot identify the saved optimizer parameter order")
    state = matches[0]
    groups, out = [], {}
    for group, part in zip(new, layout(orders[0], len(new))):
        merged = {k: v for k, v in old[0].items() if k != "is_frozen"}
        merged.update({k: group[k] for k in ("params", "is_frozen") if k in group})
        if group.get("is_frozen"):
            merged.update(lr=0.0, weight_decay=0.0)
        groups.append(merged)
        for idx, name in zip(group["params"], part):
            if name in state:
                out[idx] = state[name]
    return {"state": out, "param_groups": groups}


def _adamw_step(
    params: Any,
    grads: Any,
    m_state: Any,
    v_state: Any,
    *,
    lr: float,
    beta1: float,
    beta2: float,
    eps: float,
    weight_decay: float,
    step_num: int,
    grad_scale: float,
    clip_scale: float,
    frozen_keys: Any = None,
) -> None:
    bc1 = 1.0 - (beta1**step_num)
    bc2 = 1.0 - (beta2**step_num)

    def _walk(p: Any, g: Any, m: Any, v: Any) -> None:
        if isinstance(p, dict):
            for k in p:
                if frozen_keys is not None and k in frozen_keys:
                    continue
                _walk(p[k], g[k], m[k], v[k])
        elif isinstance(p, list):
            if p and isinstance(p[0], (list, dict)):
                for r in range(len(p)):
                    _walk(p[r], g[r], m[r], v[r])
            elif p and isinstance(p[0], (float, int)):
                for i in range(len(p)):
                    gi = g[i] * grad_scale * clip_scale
                    mi = beta1 * m[i] + (1.0 - beta1) * gi
                    vi = beta2 * v[i] + (1.0 - beta2) * (gi * gi)
                    m[i] = mi
                    v[i] = vi
                    m_hat = mi / bc1
                    v_hat = vi / bc2
                    p[i] = p[i] * (1.0 - lr * weight_decay) - lr * (
                        m_hat / (math.sqrt(v_hat) + eps)
                    )

    _walk(params, grads, m_state, v_state)


def _add_consolidation_grads(
    params: Any,
    anchor_params: Any,
    importance_diag: Any,
    grads: Any,
    l2_lambda: float,
) -> None:
    if l2_lambda <= 0.0 or not anchor_params:
        return

    def _walk(p: Any, ap: Any, imp: Any, g: Any) -> None:
        if isinstance(p, dict):
            for k in p:
                _walk(p[k], ap[k], imp[k] if imp else None, g[k])
        elif isinstance(p, list):
            if p and isinstance(p[0], (list, dict)):
                for r in range(len(p)):
                    _walk(p[r], ap[r], imp[r] if imp else None, g[r])
            elif p and isinstance(p[0], (float, int)):
                for i in range(len(p)):
                    w_imp = imp[i] if imp is not None else 1.0
                    g[i] += l2_lambda * w_imp * (p[i] - ap[i])

    _walk(params, anchor_params, importance_diag, grads)


def _is_non_empty_state_dict(obj: Any) -> bool:
    return isinstance(obj, dict) and bool(obj) and "tok_emb" in obj and "layers" in obj


# ---------------------------------------------------------------------------
# Continual Trainer V2 (`PureContinualTrainerV2` with CUDA + Legacy Resume)
# ---------------------------------------------------------------------------


class PureContinualTrainerV2:
    """ZYRQUEN V2 Continual Trainer supporting Native PyTorch CUDA and Pure-Python backends.

    Preserves optimizer state (m_state, v_state, global_step), continual-learning state
    (replay_buffer, anchor_params, importance_diag), and training_history across checkpoints.
    """

    def __init__(
        self,
        model: PureNativeTransformerLMV2,
        tokenizer: ByteTokenizer,
        *,
        lr: float = 0.008,
        min_lr_ratio: float = 0.15,
        warmup_steps: int = 10,
        total_decay_steps: int = 240,
        lr_decay_mode: str = "legacy",
        lr_schedule_start_step: int = 0,
        lr_schedule_decay_steps: int = 0,
        weight_decay: float = 0.01,
        replay_capacity: int = 128,
        consolidation_lambda: float = 0.02,
        seed: int = 42,
        freeze_lm_head: bool = False,
    ) -> None:
        if lr_decay_mode not in ("legacy", "none", "cosine", "linear"):
            raise ValueError(f"Unsupported lr_decay_mode: {lr_decay_mode!r}")
        self.model = model
        self.tokenizer = tokenizer
        self.lr = float(lr)
        self.min_lr_ratio = float(min_lr_ratio)
        self.warmup_steps = max(1, int(warmup_steps))
        self.total_decay_steps = max(self.warmup_steps + 1, int(total_decay_steps))
        self.lr_decay_mode = str(lr_decay_mode)
        self.lr_schedule_start_step = max(0, int(lr_schedule_start_step))
        self.lr_schedule_decay_steps = max(0, int(lr_schedule_decay_steps))
        self.weight_decay = weight_decay
        self.replay_capacity = replay_capacity
        self.consolidation_lambda = consolidation_lambda
        self.seed = int(seed)
        self.freeze_lm_head = bool(freeze_lm_head)
        self.rng = random.Random(self.seed)

        self.global_step: int = 0
        self.replay_buffer: List[str] = []
        self.training_history: List[Dict[str, Any]] = []
        self.optimizer_resume_info: Dict[str, Any] = {
            "resumed_from_checkpoint": False,
            "m_state_present": False,
            "v_state_present": False,
            "optimizer_state_complete": False,
            "rng_state_present": False,
            "rng_state_restored": False,
            "global_step_restored": 0,
        }

        if self.model.is_torch_backend:
            assert TORCH_AVAILABLE and self.model.torch_model is not None
            _trainable = []
            _frozen = []
            # named_parameters() order must match checkpoints saved with parameters()
            for _n, _p in self.model.torch_model.named_parameters():
                if self.freeze_lm_head and _n == "lm_head_w":
                    _p.requires_grad = False
                    _frozen.append(_p)
                else:
                    _trainable.append(_p)
            _param_groups = [{"params": _trainable, "lr": self.lr, "weight_decay": self.weight_decay}]
            if _frozen:
                _param_groups.append({"params": _frozen, "lr": 0.0, "weight_decay": 0.0, "is_frozen": True})
            self.optimizer: Optional[Any] = torch.optim.AdamW(
                _param_groups,
                lr=self.lr,
                betas=(0.9, 0.95),
                eps=1e-8,
                weight_decay=self.weight_decay,
            )
            self._torch_anchor_params: Dict[str, Any] = {}
            self._torch_importance_diag: Dict[str, Any] = {}
            self._pure_m_state: Dict[str, Any] = {}
            self._pure_v_state: Dict[str, Any] = {}
            self._pure_anchor_params: Dict[str, Any] = {}
            self._pure_importance_diag: Dict[str, Any] = {}
        else:
            self.optimizer = None
            self._torch_anchor_params = {}
            self._torch_importance_diag = {}
            self._pure_m_state = model.zero_grads()
            self._pure_v_state = model.zero_grads()
            self._pure_anchor_params = {}
            self._pure_importance_diag = {}

    @property
    def m_state(self) -> Dict[str, Any]:
        if self.model.is_torch_backend and self.optimizer is not None:
            assert self.model.torch_model is not None
            mapping = self.model.torch_model.parameter_mapping()
            state_by_name: Dict[str, Any] = {}
            for name, param in mapping:
                st = self.optimizer.state.get(param, {})
                exp_avg = st.get("exp_avg")
                state_by_name[name] = (
                    exp_avg if exp_avg is not None else torch.zeros_like(param)
                )
            return _torch_mapping_to_legacy_tree(state_by_name, self.model.cfg.n_layers)
        return self._pure_m_state

    @m_state.setter
    def m_state(self, value: Dict[str, Any]) -> None:
        if self.model.is_torch_backend and self.optimizer is not None:
            assert self.model.torch_model is not None
            if not _is_non_empty_state_dict(value):
                return
            validate_legacy_tree_structure(value, self.model.cfg, label="m_state")
            mapping = self.model.torch_model.parameter_mapping()
            m_tensors = _apply_legacy_tree_to_torch_mapping(
                mapping,
                value,
                device=self.model.torch_model.device,
                dtype=self.model.torch_model.dtype,
            )
            for name, param in mapping:
                st = self.optimizer.state[param]
                if "step" not in st:
                    st["step"] = torch.tensor(float(self.global_step), dtype=torch.float32)
                st["exp_avg"] = m_tensors[name].clone()
                if "exp_avg_sq" not in st:
                    st["exp_avg_sq"] = torch.zeros_like(param)
        else:
            self._pure_m_state = value

    @property
    def v_state(self) -> Dict[str, Any]:
        if self.model.is_torch_backend and self.optimizer is not None:
            assert self.model.torch_model is not None
            mapping = self.model.torch_model.parameter_mapping()
            state_by_name: Dict[str, Any] = {}
            for name, param in mapping:
                st = self.optimizer.state.get(param, {})
                exp_avg_sq = st.get("exp_avg_sq")
                state_by_name[name] = (
                    exp_avg_sq if exp_avg_sq is not None else torch.zeros_like(param)
                )
            return _torch_mapping_to_legacy_tree(state_by_name, self.model.cfg.n_layers)
        return self._pure_v_state

    @v_state.setter
    def v_state(self, value: Dict[str, Any]) -> None:
        if self.model.is_torch_backend and self.optimizer is not None:
            assert self.model.torch_model is not None
            if not _is_non_empty_state_dict(value):
                return
            validate_legacy_tree_structure(value, self.model.cfg, label="v_state")
            mapping = self.model.torch_model.parameter_mapping()
            v_tensors = _apply_legacy_tree_to_torch_mapping(
                mapping,
                value,
                device=self.model.torch_model.device,
                dtype=self.model.torch_model.dtype,
            )
            for name, param in mapping:
                st = self.optimizer.state[param]
                if "step" not in st:
                    st["step"] = torch.tensor(float(self.global_step), dtype=torch.float32)
                if "exp_avg" not in st:
                    st["exp_avg"] = torch.zeros_like(param)
                st["exp_avg_sq"] = v_tensors[name].clone()
        else:
            self._pure_v_state = value

    @property
    def anchor_params(self) -> Dict[str, Any]:
        if self.model.is_torch_backend:
            return _torch_mapping_to_legacy_tree(
                self._torch_anchor_params, self.model.cfg.n_layers
            )
        return self._pure_anchor_params

    @anchor_params.setter
    def anchor_params(self, value: Dict[str, Any]) -> None:
        if self.model.is_torch_backend:
            assert self.model.torch_model is not None
            if not value:
                self._torch_anchor_params = {}
                return
            validate_legacy_tree_structure(value, self.model.cfg, label="anchor_params")
            self._torch_anchor_params = _apply_legacy_tree_to_torch_mapping(
                self.model.torch_model.parameter_mapping(),
                value,
                device=self.model.torch_model.device,
                dtype=self.model.torch_model.dtype,
            )
        else:
            self._pure_anchor_params = value

    @property
    def importance_diag(self) -> Dict[str, Any]:
        if self.model.is_torch_backend:
            return _torch_mapping_to_legacy_tree(
                self._torch_importance_diag, self.model.cfg.n_layers
            )
        return self._pure_importance_diag

    @importance_diag.setter
    def importance_diag(self, value: Dict[str, Any]) -> None:
        if self.model.is_torch_backend:
            assert self.model.torch_model is not None
            if not value:
                self._torch_importance_diag = {}
                return
            validate_legacy_tree_structure(value, self.model.cfg, label="importance_diag")
            self._torch_importance_diag = _apply_legacy_tree_to_torch_mapping(
                self.model.torch_model.parameter_mapping(),
                value,
                device=self.model.torch_model.device,
                dtype=self.model.torch_model.dtype,
            )
        else:
            self._pure_importance_diag = value

    def _sync_torch_optimizer_steps(self, step_value: int) -> None:
        if not (self.model.is_torch_backend and self.optimizer is not None):
            return
        assert self.model.torch_model is not None
        for _, param in self.model.torch_model.parameter_mapping():
            st = self.optimizer.state.get(param)
            if st is not None and ("exp_avg" in st or "exp_avg_sq" in st):
                st["step"] = torch.tensor(float(step_value), dtype=torch.float32)

    def _current_lr(self, step: int) -> float:
        if self.lr_decay_mode == "none":
            return float(self.lr)
        if self.lr_decay_mode in ("cosine", "linear"):
            span = max(1, int(self.lr_schedule_decay_steps))
            prog = min(1.0, max(0.0, float(step - self.lr_schedule_start_step) / float(span)))
            if self.lr_decay_mode == "cosine":
                factor = 0.5 * (1.0 + math.cos(math.pi * prog))
            else:
                factor = 1.0 - prog
            ratio = self.min_lr_ratio + (1.0 - self.min_lr_ratio) * factor
            return float(self.lr) * ratio

        if step <= self.warmup_steps:
            ratio = max(self.min_lr_ratio, float(step) / float(self.warmup_steps))
        elif step >= self.total_decay_steps:
            ratio = self.min_lr_ratio
        else:
            prog = float(step - self.warmup_steps) / float(
                self.total_decay_steps - self.warmup_steps
            )
            cosine = 0.5 * (1.0 + math.cos(math.pi * prog))
            ratio = self.min_lr_ratio + (1.0 - self.min_lr_ratio) * cosine
        return self.lr * ratio

    def _sync_optimizer_param_group_lrs(self, lr_value: float) -> List[float]:
        if self.model.is_torch_backend and self.optimizer is not None:
            for pg in self.optimizer.param_groups:
                if pg.get("is_frozen"):
                    pg["lr"] = 0.0
                    continue
                pg["lr"] = float(lr_value)
            return [float(pg["lr"]) for pg in self.optimizer.param_groups]
        return [float(lr_value)]

    def configure_resume_lr(
        self,
        *,
        lr: Optional[float] = None,
        lr_decay: Optional[str] = None,
        decay_steps: Optional[int] = None,
        min_lr_ratio: Optional[float] = None,
        start_step: Optional[int] = None,
    ) -> Dict[str, Any]:
        if lr is not None:
            lr_val = float(lr)
            if not math.isfinite(lr_val) or lr_val <= 0.0:
                raise ValueError(f"--lr must be finite and > 0, got {lr!r}")
        if min_lr_ratio is not None:
            ratio_val = float(min_lr_ratio)
            if not math.isfinite(ratio_val) or not (0.0 <= ratio_val <= 1.0):
                raise ValueError(f"--min-lr-ratio must be in [0, 1], got {min_lr_ratio!r}")
            self.min_lr_ratio = ratio_val
        if lr_decay is not None and lr_decay not in ("legacy", "none", "cosine", "linear"):
            raise ValueError(f"Unsupported --lr-decay mode: {lr_decay!r}")

        prev_effective_lr = self._current_lr(self.global_step)
        if lr is not None:
            self.lr = float(lr)
            if lr_decay is None and self.lr_decay_mode == "legacy":
                self.lr_decay_mode = "none"
        elif lr_decay is not None and lr_decay != "legacy" and self.lr_decay_mode == "legacy":
            self.lr = float(prev_effective_lr)

        if lr_decay is not None:
            self.lr_decay_mode = str(lr_decay)

        if self.lr_decay_mode in ("cosine", "linear"):
            anchor = self.global_step if start_step is None else int(start_step)
            self.lr_schedule_start_step = max(0, anchor)
            if decay_steps is not None:
                if int(decay_steps) <= 0:
                    raise ValueError(f"--lr-decay-steps must be > 0, got {decay_steps!r}")
                self.lr_schedule_decay_steps = int(decay_steps)
            elif self.lr_schedule_decay_steps <= 0:
                raise ValueError(
                    "decay_steps must be positive when lr_decay is 'cosine' or 'linear'"
                )
        elif self.lr_decay_mode == "none":
            self.lr_schedule_start_step = self.global_step if start_step is None else max(0, int(start_step))
            self.lr_schedule_decay_steps = 0

        active_lr = self._current_lr(self.global_step)
        opt_lrs = self._sync_optimizer_param_group_lrs(active_lr)
        return {
            "base_lr": self.lr,
            "effective_lr": active_lr,
            "lr_decay_mode": self.lr_decay_mode,
            "min_lr_ratio": self.min_lr_ratio,
            "lr_schedule_start_step": self.lr_schedule_start_step,
            "lr_schedule_decay_steps": self.lr_schedule_decay_steps,
            "optimizer_param_group_lrs": opt_lrs,
        }

    def add_replay_samples(self, samples: List[str]) -> None:
        for s in samples:
            if s in self.replay_buffer:
                continue
            if len(self.replay_buffer) < self.replay_capacity:
                self.replay_buffer.append(s)
            else:
                self.replay_buffer[self.rng.randrange(self.replay_capacity)] = s

    def snapshot_consolidation_state(self, texts: List[str]) -> None:
        if self.model.is_torch_backend:
            assert TORCH_AVAILABLE and self.model.torch_model is not None
            tm = self.model.torch_model
            self._torch_anchor_params = {
                name: param.detach().clone() for name, param in tm.parameter_mapping()
            }
            acc = {
                name: torch.zeros_like(param) for name, param in tm.parameter_mapping()
            }
            count = 0
            was_training = tm.training
            tm.eval()
            for text in texts:
                ids = self.tokenizer.encode(text, add_eos=True)[: self.model.cfg.max_seq_len]
                if len(ids) < 2:
                    continue
                tm.zero_grad(set_to_none=True)
                inp = torch.tensor(ids[:-1], dtype=torch.long, device=tm.device)
                tgt = torch.tensor(ids[1:], dtype=torch.long, device=tm.device)
                loss_t, _, valid = tm.compute_loss(inp, tgt)
                if valid == 0:
                    continue
                loss_t.backward()
                for name, param in tm.parameter_mapping():
                    if param.grad is not None:
                        acc[name] += param.grad.detach() ** 2
                count += 1
            tm.zero_grad(set_to_none=True)
            tm.train(was_training)
            if count > 0:
                inv = 1.0 / count
                for name in acc:
                    acc[name].mul_(inv)
            self._torch_importance_diag = acc
            return

        self._pure_anchor_params = copy.deepcopy(self.model.params)
        acc = self.model.zero_grads()
        count = 0
        for text in texts:
            ids = self.tokenizer.encode(text, add_eos=True)[: self.model.cfg.max_seq_len]
            if len(ids) < 2:
                continue
            _, _, g = self.model.forward_loss_and_backward(ids[:-1], ids[1:])

            def _accum_sq(dst: Any, src: Any) -> None:
                if isinstance(dst, dict):
                    for k in dst:
                        _accum_sq(dst[k], src[k])
                elif isinstance(dst, list):
                    if dst and isinstance(dst[0], list):
                        for r in range(len(dst)):
                            _accum_sq(dst[r], src[r])
                    elif dst and isinstance(dst[0], (float, int)):
                        for i in range(len(dst)):
                            dst[i] += src[i] * src[i]

            _accum_sq(acc, g)
            count += 1

        if count > 0:
            inv = 1.0 / count

            def _scale(dst: Any) -> None:
                if isinstance(dst, dict):
                    for k in dst:
                        _scale(dst[k])
                elif isinstance(dst, list):
                    if dst and isinstance(dst[0], list):
                        for r in range(len(dst)):
                            _scale(dst[r])
                    elif dst and isinstance(dst[0], (float, int)):
                        for i in range(len(dst)):
                            dst[i] *= inv

            _scale(acc)
        self._pure_importance_diag = acc

    def _encode_batch_torch(
        self, texts: List[str]
    ) -> Tuple[Any, Any, Any, int]:
        assert TORCH_AVAILABLE and self.model.torch_model is not None
        dev = self.model.torch_model.device
        max_len = self.model.cfg.max_seq_len
        pad_id = self.tokenizer.pad_id
        encoded = [
            self.tokenizer.encode(t, add_eos=True)[:max_len]
            for t in texts
        ]
        encoded = [seq for seq in encoded if len(seq) >= 2]
        if not encoded:
            empty = torch.empty((0, 0), dtype=torch.long, device=dev)
            return empty, empty, empty.bool(), 0

        longest = max(len(seq) for seq in encoded)
        input_rows: List[List[int]] = []
        target_rows: List[List[int]] = []
        mask_rows: List[List[bool]] = []
        for seq in encoded:
            pad_len = longest - len(seq)
            padded = seq + [pad_id] * pad_len
            input_rows.append(padded[:-1])
            target_rows.append(
                [tok if tok != pad_id else IGNORE_INDEX for tok in padded[1:]]
            )
            mask_rows.append([tok != pad_id for tok in padded[:-1]])
        return (
            torch.tensor(input_rows, dtype=torch.long, device=dev),
            torch.tensor(target_rows, dtype=torch.long, device=dev),
            torch.tensor(mask_rows, dtype=torch.bool, device=dev),
            len(encoded),
        )

    def _torch_consolidation_loss(self) -> Any:
        assert TORCH_AVAILABLE and self.model.torch_model is not None
        tm = self.model.torch_model
        if not self._torch_anchor_params or self.consolidation_lambda <= 0.0:
            return torch.tensor(0.0, device=tm.device, dtype=tm.dtype)
        pen = torch.tensor(0.0, device=tm.device, dtype=tm.dtype)
        for name, param in tm.parameter_mapping():
            if name in self._torch_anchor_params:
                imp = self._torch_importance_diag.get(name, 1.0)
                pen = pen + (imp * ((param - self._torch_anchor_params[name]) ** 2)).sum()
        return 0.5 * self.consolidation_lambda * pen

    def train_steps(
        self,
        train_texts: List[str],
        *,
        steps: int = 40,
        batch_size: int = 3,
        replay_ratio: float = 0.5,
        max_grad_norm: float = 1.0,
        report_every: int = 0,
    ) -> Dict[str, Any]:
        if not train_texts:
            return {
                "steps": 0,
                "final_loss": 0.0,
                "global_step": self.global_step,
                "backend": self.model.backend,
                "device": str(self.model.device or "pure_python"),
            }

        if self.model.is_torch_backend:
            assert TORCH_AVAILABLE and self.model.torch_model is not None and self.optimizer is not None
            tm = self.model.torch_model
            tm.train()
            last_loss = 0.0
            last_grad_norm = 0.0
            last_lr = self._current_lr(max(1, self.global_step))
            t_start = time.time()
            total_tokens = 0

            for _ in range(steps):
                chosen = self.rng.choices(train_texts, k=batch_size)
                if self.replay_buffer and replay_ratio > 0.0:
                    n_rep = min(
                        int(round(batch_size * replay_ratio)),
                        len(self.replay_buffer),
                        batch_size,
                    )
                    if n_rep > 0:
                        chosen = chosen[: batch_size - n_rep] + self.rng.sample(
                            self.replay_buffer, n_rep
                        )

                x, y, mask, valid_items = self._encode_batch_torch(chosen)
                if valid_items == 0:
                    continue

                self.optimizer.zero_grad(set_to_none=True)
                # Compute per-sample average loss matching PureContinualTrainerV2
                sample_losses: List[Any] = []
                for idx in range(valid_items):
                    seq_mask = mask[idx]
                    seq_len = int(seq_mask.sum().item())
                    if seq_len < 1:
                        continue
                    ce_i, _, cnt_i = tm.compute_loss(x[idx, :seq_len], y[idx, :seq_len])
                    if cnt_i > 0:
                        sample_losses.append(ce_i)
                        total_tokens += cnt_i

                if not sample_losses:
                    continue
                ce_loss = torch.stack(sample_losses).mean()
                total_loss = ce_loss + self._torch_consolidation_loss()

                if not torch.isfinite(total_loss):
                    raise RuntimeError("Training halted: NaN/Inf loss detected")

                total_loss.backward()
                grad_norm_t = torch.nn.utils.clip_grad_norm_(tm.parameters(), max_grad_norm)
                last_grad_norm = float(grad_norm_t.item()) if hasattr(grad_norm_t, "item") else float(grad_norm_t)

                self.global_step += 1
                cur_lr = self._current_lr(self.global_step)
                self._sync_optimizer_param_group_lrs(cur_lr)
                self.optimizer.step()
                self._sync_torch_optimizer_steps(self.global_step)

                last_loss = float(ce_loss.item())
                last_lr = cur_lr
                record = {
                    "global_step": self.global_step,
                    "loss": round(last_loss, 6),
                    "lr": cur_lr,
                    "grad_norm": round(last_grad_norm, 6),
                    "device": str(tm.device),
                }
                self.training_history.append(record)
                if report_every > 0 and (self.global_step % report_every == 0):
                    elapsed = max(time.time() - t_start, 1e-6)
                    print(
                        f"[CUDA Train] step={self.global_step} | loss={last_loss:.4f} | "
                        f"grad_norm={last_grad_norm:.4f} | lr={cur_lr:.6f} | "
                        f"tok/s={total_tokens / elapsed:.1f} | device={tm.device}"
                    )

            self.add_replay_samples(train_texts)
            return {
                "steps": steps,
                "final_loss": round(last_loss, 4),
                "last_grad_norm": round(last_grad_norm, 6),
                "last_lr": last_lr,
                "global_step": self.global_step,
                "backend": self.model.backend,
                "device": str(tm.device),
                "tokens_processed": total_tokens,
            }

        # Pure-Python training loop
        last_loss = 0.0
        last_grad_norm = 0.0
        last_lr = self._current_lr(max(1, self.global_step))
        for _ in range(steps):
            chosen = self.rng.choices(train_texts, k=batch_size)
            if self.replay_buffer and replay_ratio > 0.0:
                n_rep = min(
                    int(round(batch_size * replay_ratio)),
                    len(self.replay_buffer),
                    batch_size,
                )
                if n_rep > 0:
                    chosen = chosen[: batch_size - n_rep] + self.rng.sample(
                        self.replay_buffer, n_rep
                    )

            accum = self.model.zero_grads()
            batch_loss = 0.0
            valid_items = 0
            for text in chosen:
                ids = self.tokenizer.encode(text, add_eos=True)[
                    : self.model.cfg.max_seq_len
                ]
                if len(ids) < 2:
                    continue
                loss_val, _, accum = self.model.forward_loss_and_backward(
                    ids[:-1], ids[1:], grads=accum
                )
                if math.isnan(loss_val) or math.isinf(loss_val):
                    raise RuntimeError("Training halted: NaN/Inf loss detected")
                batch_loss += loss_val
                valid_items += 1

            if valid_items == 0:
                continue

            self.global_step += 1
            _add_consolidation_grads(
                self.model.params,
                self._pure_anchor_params,
                self._pure_importance_diag,
                accum,
                self.consolidation_lambda * valid_items,
            )
            g_scale = 1.0 / valid_items
            clip_grads = {
                k: v for k, v in accum.items()
                if not (self.freeze_lm_head and k == "lm_head_w")
            }
            gnorm = _grad_l2_norm(clip_grads, g_scale)
            last_grad_norm = gnorm
            clip_scale = (
                min(1.0, max_grad_norm / gnorm)
                if gnorm > max_grad_norm and gnorm > 0.0
                else 1.0
            )
            cur_lr = self._current_lr(self.global_step)
            last_lr = cur_lr
            _adamw_step(
                self.model.params,
                accum,
                self._pure_m_state,
                self._pure_v_state,
                lr=cur_lr,
                beta1=0.9,
                beta2=0.95,
                eps=1e-8,
                weight_decay=self.weight_decay,
                step_num=self.global_step,
                grad_scale=g_scale,
                clip_scale=clip_scale,
                frozen_keys={"lm_head_w"} if self.freeze_lm_head else None,
            )
            last_loss = batch_loss / valid_items
            self.training_history.append(
                {
                    "global_step": self.global_step,
                    "loss": round(last_loss, 6),
                    "lr": cur_lr,
                    "grad_norm": round(last_grad_norm, 6),
                    "device": "pure_python",
                }
            )
            if report_every > 0 and (self.global_step % report_every == 0):
                print(
                    f"[Pure Train] step={self.global_step} | loss={last_loss:.4f} | "
                    f"grad_norm={last_grad_norm:.4f} | lr={cur_lr:.6f}"
                )

        self.add_replay_samples(train_texts)
        return {
            "steps": steps,
            "final_loss": round(last_loss, 4),
            "last_grad_norm": round(last_grad_norm, 6),
            "last_lr": last_lr,
            "global_step": self.global_step,
            "backend": "pure",
            "device": "pure_python",
        }

    def save_checkpoint(self, path: str | Path) -> Tuple[Path, str]:
        out_path = Path(path)
        if out_path.exists():
            raise FileExistsError(
                f"Refusing to overwrite existing checkpoint: {out_path}"
            )
        out_path.parent.mkdir(parents=True, exist_ok=True)

        trainer_hparams = {
            "lr": self.lr,
            "min_lr_ratio": self.min_lr_ratio,
            "warmup_steps": self.warmup_steps,
            "total_decay_steps": self.total_decay_steps,
            "lr_decay_mode": self.lr_decay_mode,
            "lr_schedule_start_step": self.lr_schedule_start_step,
            "lr_schedule_decay_steps": self.lr_schedule_decay_steps,
            "weight_decay": self.weight_decay,
            "replay_capacity": self.replay_capacity,
            "consolidation_lambda": self.consolidation_lambda,
            "seed": self.seed, "freeze_lm_head": bool(getattr(self, "freeze_lm_head", False))
        }
        py_st = self.rng.getstate()
        serialized_py_rng = [int(py_st[0]), [int(v) for v in py_st[1]], py_st[2]]

        if out_path.name.endswith((".pt", ".pth")):
            if not TORCH_AVAILABLE:
                raise RuntimeError("PyTorch is required to save .pt/.pth checkpoints.")
            if self.model.torch_model is None:
                raise RuntimeError("Saving .pt checkpoint requires PyTorch/CUDA model backend.")
            payload = {
                "schema": "zyrquen.v2.cuda_checkpoint",
                "config": asdict(self.model.cfg),
                "model_state_dict": {
                    k: v.detach().cpu() for k, v in self.model.torch_model.state_dict().items()
                },
                "optimizer_state_dict": (
                    self.optimizer.state_dict() if self.optimizer is not None else None
                ),
                "global_step": self.global_step,
                "replay_buffer": list(self.replay_buffer),
                "anchor_params": {
                    k: v.detach().cpu() for k, v in self._torch_anchor_params.items()
                },
                "importance_diag": {
                    k: v.detach().cpu() for k, v in self._torch_importance_diag.items()
                },
                "trainer_hparams": trainer_hparams,
                "py_rng_state": serialized_py_rng,
                "torch_rng_state": torch.get_rng_state().detach().cpu(),
                "training_history": list(self.training_history),
                "backend_metadata": get_cuda_device_summary(self.model.device),
            }
            torch.save(payload, out_path)
            _, digest = save_checkpoint_sha256(out_path)
            return out_path, digest

        payload_json = {
            "schema": "zyrquen.v2.pure_checkpoint",
            "config": asdict(self.model.cfg),
            "params": self.model.params,
            "m_state": self.m_state,
            "v_state": self.v_state,
            "global_step": self.global_step,
            "replay_buffer": self.replay_buffer,
            "anchor_params": self.anchor_params,
            "importance_diag": self.importance_diag,
            "trainer_hparams": trainer_hparams,
            "py_rng_state": serialized_py_rng,
            "training_history": list(self.training_history),
            "backend_metadata": get_cuda_device_summary(self.model.device),
        }
        if TORCH_AVAILABLE:
            payload_json["torch_rng_state"] = [int(v) for v in torch.get_rng_state().tolist()]
        raw = json.dumps(payload_json, ensure_ascii=False).encode("utf-8")
        tmp_path = out_path.with_name(out_path.name + ".tmp")
        with gzip.open(tmp_path, "wb") as fh:
            fh.write(raw)
        os.replace(tmp_path, out_path)
        _, digest = save_checkpoint_sha256(out_path)
        return out_path, digest

    @staticmethod
    def _read_checkpoint_payload(ckpt_path: Path) -> Tuple[str, Any]:
        """Read a checkpoint file read-only without mutating the source file.

        Supports:
        - PyTorch `.pt`/`.pth` files
        - `.zip` archives containing a `.json.gz`, `.json`, or `.pt`/`.pth` checkpoint
        - gzip-compressed JSON (`.json.gz` or `.zip` containing gzip stream)
        - uncompressed UTF-8 JSON
        """
        if ckpt_path.name.endswith((".pt", ".pth")):
            if not TORCH_AVAILABLE:
                raise RuntimeError("PyTorch is required to load .pt/.pth checkpoints.")
            return "pt", torch.load(ckpt_path, map_location="cpu", weights_only=False)

        with ckpt_path.open("rb") as fh:
            magic = fh.read(4)

        if magic == b"PK\x03\x04":
            with zipfile.ZipFile(ckpt_path, "r") as zf:
                members = [
                    info
                    for info in zf.infolist()
                    if not info.is_dir()
                    and not info.filename.startswith(("/", "\\"))
                    and ".." not in Path(info.filename).parts
                    and not info.filename.endswith((".sha256", ".approval.json", ".md", ".txt"))
                ]
                preferred = [
                    info
                    for info in members
                    if info.filename.endswith((".json.gz", ".json", ".pt", ".pth"))
                ]
                candidates = preferred or members
                if not candidates:
                    raise ValueError(f"Zip archive contains no checkpoint payload: {ckpt_path}")
                # Prefer checkpoints with highest step or largest payload if multiple exist
                chosen = max(candidates, key=lambda i: (i.filename.endswith(".json.gz"), i.file_size))
                raw_bytes = zf.read(chosen.filename)
                if chosen.filename.endswith((".pt", ".pth")):
                    if not TORCH_AVAILABLE:
                        raise RuntimeError("PyTorch is required to load .pt/.pth checkpoints.")
                    return "pt", torch.load(io.BytesIO(raw_bytes), map_location="cpu", weights_only=False)
                if raw_bytes[:2] == b"\x1f\x8b":
                    return "json", json.loads(gzip.decompress(raw_bytes).decode("utf-8"))
                return "json", json.loads(raw_bytes.decode("utf-8"))

        if magic[:2] == b"\x1f\x8b":
            with gzip.open(ckpt_path, "rb") as fh:
                return "json", json.loads(fh.read().decode("utf-8"))

        raw_text = ckpt_path.read_text(encoding="utf-8")
        return "json", json.loads(raw_text)

    @classmethod
    def load_checkpoint(
        cls,
        path: str | Path,
        tokenizer: ByteTokenizer,
        *,
        expected_sha256: Optional[str] = None,
        resume_optimizer: bool = True,
        restore_continual_state: bool = True,
        consolidation_lambda: Optional[float] = None,
        backend: str = "auto",
        device: Optional[Any] = None,
        dtype: Optional[Any] = None,
        freeze_lm_head: Optional[bool] = None,
    ) -> "PureContinualTrainerV2":
        ckpt_path = Path(path)
        if not ckpt_path.is_file():
            raise FileNotFoundError(f"Checkpoint not found: {ckpt_path}")
        if expected_sha256 is not None:
            actual = compute_file_sha256(ckpt_path)
            if actual != expected_sha256:
                raise ValueError("Checkpoint SHA-256 verification failed")

        payload_kind, loaded_payload = cls._read_checkpoint_payload(ckpt_path)

        # Handle PyTorch .pt/.pth checkpoint (direct or inside .zip)
        if payload_kind == "pt":
            ckpt = loaded_payload
            cfg = PureZyrquenV2Config(**ckpt["config"])
            model = PureNativeTransformerLMV2(
                cfg,
                backend=("torch" if backend == "pure" else backend),
                device=device,
                dtype=dtype,
            )
            assert model.torch_model is not None
            model.torch_model.load_state_dict(ckpt["model_state_dict"], strict=True)
            hp = ckpt.get("trainer_hparams") or {}
            c_lambda = (
                float(hp.get("consolidation_lambda", 0.02))
                if consolidation_lambda is None
                else float(consolidation_lambda)
            )
            trainer = cls(
                model=model,
                tokenizer=tokenizer,
                lr=float(hp.get("lr", 0.008)),
                min_lr_ratio=float(hp.get("min_lr_ratio", 0.15)),
                warmup_steps=int(hp.get("warmup_steps", 10)),
                total_decay_steps=int(hp.get("total_decay_steps", 240)),
                lr_decay_mode=str(hp.get("lr_decay_mode", "legacy")),
                lr_schedule_start_step=int(hp.get("lr_schedule_start_step", 0)),
                lr_schedule_decay_steps=int(hp.get("lr_schedule_decay_steps", 0)),
                weight_decay=float(hp.get("weight_decay", 0.01)),
                replay_capacity=int(hp.get("replay_capacity", 128)),
                consolidation_lambda=c_lambda,
                seed=int(hp.get("seed", 42)),
                freeze_lm_head=bool(freeze_lm_head) if freeze_lm_head is not None else bool(hp.get("freeze_lm_head", False)),
            )
            if not restore_continual_state:
                print("CONTINUAL_STATE: SKIPPED replay/anchor/importance restore (restore_continual_state=False)")
            if restore_continual_state:
                trainer.replay_buffer = list(ckpt.get("replay_buffer", []))
                raw_anchor = ckpt.get("anchor_params") or {}
                raw_imp = ckpt.get("importance_diag") or {}
                trainer._torch_anchor_params = {
                    k: v.to(device=model.torch_model.device, dtype=model.torch_model.dtype)
                    for k, v in raw_anchor.items()
                }
                trainer._torch_importance_diag = {
                    k: v.to(device=model.torch_model.device, dtype=model.torch_model.dtype)
                    for k, v in raw_imp.items()
                }
            trainer.training_history = list(ckpt.get("training_history", []))
            opt_sd = ckpt.get("optimizer_state_dict")
            has_opt = bool(opt_sd and isinstance(opt_sd, dict) and opt_sd.get("state"))
            if resume_optimizer:
                if not has_opt:
                    raise ValueError("optimizer state missing from checkpoint")
                trainer.global_step = int(ckpt.get("global_step", 0))
                if trainer.optimizer is not None:
                    opt_sd = _align_optimizer_state(
                        opt_sd,
                        trainer.optimizer.state_dict(),
                        [
                            [n for n, _ in model.torch_model.named_parameters()],
                            [  # same parameter objects, under their named_parameters() names
                                {id(p): n for n, p in model.torch_model.named_parameters()}[id(q)]
                                for _, q in model.torch_model.parameter_mapping()
                            ],
                        ],
                        {n: p.shape for n, p in model.torch_model.named_parameters()},
                    )
                    trainer.optimizer.load_state_dict(opt_sd)
                    # Move optimizer state tensors to model device cleanly
                    for st in trainer.optimizer.state.values():
                        for sk, sv in list(st.items()):
                            if isinstance(sv, torch.Tensor):
                                if sk == "step":
                                    st[sk] = sv.detach().cpu()
                                else:
                                    st[sk] = sv.to(
                                        device=model.torch_model.device,
                                        dtype=model.torch_model.dtype,
                                    )
                trainer._sync_optimizer_param_group_lrs(trainer._current_lr(trainer.global_step))
            raw_py_rng = ckpt.get("py_rng_state")
            py_rng_present = raw_py_rng is not None
            py_rng_restored = False
            if isinstance(raw_py_rng, (list, tuple)) and len(raw_py_rng) == 3:
                trainer.rng.setstate((int(raw_py_rng[0]), tuple(int(x) for x in raw_py_rng[1]), raw_py_rng[2]))
                py_rng_restored = True
            raw_torch_rng = ckpt.get("torch_rng_state")
            torch_rng_present = raw_torch_rng is not None
            torch_rng_restored = False
            if torch_rng_present and TORCH_AVAILABLE:
                if isinstance(raw_torch_rng, torch.Tensor):
                    torch.set_rng_state(raw_torch_rng.detach().cpu().to(dtype=torch.uint8))
                elif isinstance(raw_torch_rng, list):
                    torch.set_rng_state(torch.tensor(raw_torch_rng, dtype=torch.uint8))
                else:
                    raise ValueError("invalid torch RNG state in checkpoint")
                torch_rng_restored = True
            trainer.optimizer_resume_info = {
                "resumed_from_checkpoint": True,
                "checkpoint_format": "pt",
                "m_state_present": has_opt,
                "v_state_present": has_opt,
                "optimizer_state_complete": bool(has_opt and resume_optimizer),
                "python_rng_state_present": py_rng_present,
                "python_rng_state_restored": py_rng_restored,
                "torch_rng_state_present": torch_rng_present,
                "torch_rng_state_restored": torch_rng_restored,
                "rng_state_present": py_rng_present or torch_rng_present,
                "rng_state_restored": bool(
                    (py_rng_present or torch_rng_present)
                    and (not py_rng_present or py_rng_restored)
                    and (not torch_rng_present or torch_rng_restored)
                ),
                "active_lr": trainer._current_lr(trainer.global_step),
                "lr_decay_mode": trainer.lr_decay_mode,
                "global_step_restored": trainer.global_step,
            }
            return trainer

        # Handle legacy .json.gz / JSON checkpoint (direct or inside .zip)
        data = loaded_payload

        cfg = PureZyrquenV2Config(**data["config"])
        model = PureNativeTransformerLMV2(
            cfg, backend=backend, device=device, dtype=dtype
        )
        validate_legacy_tree_structure(data["params"], cfg, label="params")
        model.params = data["params"]
        hp = data.get("trainer_hparams") or {}

        c_lambda = (
            float(hp.get("consolidation_lambda", 0.02))
            if consolidation_lambda is None
            else float(consolidation_lambda)
        )
        trainer = cls(
            model=model,
            tokenizer=tokenizer,
            lr=float(hp.get("lr", 0.008)),
            min_lr_ratio=float(hp.get("min_lr_ratio", 0.15)),
            warmup_steps=int(hp.get("warmup_steps", 10)),
            total_decay_steps=int(hp.get("total_decay_steps", 240)),
            lr_decay_mode=str(hp.get("lr_decay_mode", "legacy")),
            lr_schedule_start_step=int(hp.get("lr_schedule_start_step", 0)),
            lr_schedule_decay_steps=int(hp.get("lr_schedule_decay_steps", 0)),
            weight_decay=float(hp.get("weight_decay", 0.01)),
            replay_capacity=int(hp.get("replay_capacity", 128)),
            consolidation_lambda=c_lambda,
            seed=int(hp.get("seed", 42)),
            freeze_lm_head=bool(freeze_lm_head) if freeze_lm_head is not None else bool(hp.get("freeze_lm_head", False)),
        )
        if restore_continual_state:
            trainer.replay_buffer = list(data.get("replay_buffer", []))
            trainer.anchor_params = data.get("anchor_params") or {}
            trainer.importance_diag = data.get("importance_diag") or {}
        trainer.training_history = list(data.get("training_history", []))

        raw_m = data.get("m_state")
        raw_v = data.get("v_state")
        has_m = _is_non_empty_state_dict(raw_m)
        has_v = _is_non_empty_state_dict(raw_v)
        if resume_optimizer and has_m != has_v:
            raise ValueError("optimizer state incomplete: m_state/v_state must both exist")
        if resume_optimizer:
            if not has_m:
                raise ValueError("optimizer state missing from checkpoint")
            trainer.global_step = int(data.get("global_step", 0))
            if has_m:
                trainer.m_state = raw_m
            if has_v:
                trainer.v_state = raw_v
            if trainer.model.is_torch_backend:
                trainer._sync_torch_optimizer_steps(trainer.global_step)
            trainer._sync_optimizer_param_group_lrs(trainer._current_lr(trainer.global_step))

        raw_py_rng = data.get("py_rng_state")
        py_rng_present = raw_py_rng is not None
        py_rng_restored = False
        if isinstance(raw_py_rng, (list, tuple)) and len(raw_py_rng) == 3:
            trainer.rng.setstate((int(raw_py_rng[0]), tuple(int(x) for x in raw_py_rng[1]), raw_py_rng[2]))
            py_rng_restored = True
        raw_torch_rng = data.get("torch_rng_state")
        torch_rng_present = raw_torch_rng is not None
        torch_rng_restored = False
        if torch_rng_present and TORCH_AVAILABLE:
            if isinstance(raw_torch_rng, list):
                torch.set_rng_state(torch.tensor(raw_torch_rng, dtype=torch.uint8))
            elif isinstance(raw_torch_rng, torch.Tensor):
                torch.set_rng_state(raw_torch_rng.detach().cpu().to(dtype=torch.uint8))
            else:
                raise ValueError("invalid torch RNG state in checkpoint")
            torch_rng_restored = True

        trainer.optimizer_resume_info = {
            "resumed_from_checkpoint": True,
            "checkpoint_format": "json.gz",
            "m_state_present": has_m,
            "v_state_present": has_v,
            "optimizer_state_complete": bool(has_m and has_v and resume_optimizer),
            "python_rng_state_present": py_rng_present,
            "python_rng_state_restored": py_rng_restored,
            "torch_rng_state_present": torch_rng_present,
            "torch_rng_state_restored": torch_rng_restored,
            "rng_state_present": py_rng_present or torch_rng_present,
            "rng_state_restored": bool(
                (py_rng_present or torch_rng_present)
                and (not py_rng_present or py_rng_restored)
                and (not torch_rng_present or torch_rng_restored)
            ),
            "active_lr": trainer._current_lr(trainer.global_step),
            "lr_decay_mode": trainer.lr_decay_mode,
            "global_step_restored": trainer.global_step,
        }
        return trainer


# ---------------------------------------------------------------------------
# Gradient Verification Utilities
# ---------------------------------------------------------------------------


def verify_v2_gradients(seed: int = 7, *, backend: str = "pure") -> Dict[str, Any]:
    """Finite-difference gradient verification for RoPE + SwiGLU + RMSNorm backprop."""
    cfg = PureZyrquenV2Config(
        vocab_size=258,
        d_model=8,
        n_heads=2,
        n_layers=1,
        d_ff=16,
        base_seq_len=8,
        max_seq_len=16,
        seed=seed,
    )
    model = PureNativeTransformerLMV2(cfg, backend=backend)
    inp = [65, 66, 67, 68]
    tgt = [66, 67, 68, EOS_TOKEN_ID]

    if model.is_torch_backend:
        assert TORCH_AVAILABLE and model.torch_model is not None
        tm = model.torch_model
        tm.zero_grad(set_to_none=True)
        inp_t = torch.tensor(inp, dtype=torch.long, device=tm.device)
        tgt_t = torch.tensor(tgt, dtype=torch.long, device=tm.device)
        loss_t, _, _ = tm.compute_loss(inp_t, tgt_t)
        loss_t.backward()
        eps = 1e-4 if tm.dtype == torch.float32 else 1e-5
        probes_torch = [
            ("tok_emb[66,1]", tm.tok_emb, (66, 1)),
            ("wq[0,2]", tm.layers[0].attn.wq, (0, 2)),
            ("wk[1,3]", tm.layers[0].attn.wk, (1, 3)),
            ("wv[2,1]", tm.layers[0].attn.wv, (2, 1)),
            ("wo[3,0]", tm.layers[0].attn.wo, (3, 0)),
            ("w_gate[1,4]", tm.layers[0].ffn.w_gate, (1, 4)),
            ("w_up[2,5]", tm.layers[0].ffn.w_up, (2, 5)),
            ("w_down[4,1]", tm.layers[0].ffn.w_down, (4, 1)),
            ("gamma1[0]", tm.layers[0].norm1.gamma, (0,)),
            ("lm_head_w[2,67]", tm.lm_head_w, (2, 67)),
        ]
        max_rel_err = 0.0
        checks = []
        for name, param, idx in probes_torch:
            assert param.grad is not None
            anal_grad = float(param.grad[idx].item())
            with torch.no_grad():
                orig = float(param[idx].item())
                param[idx] = orig + eps
                l_plus = float(tm.compute_loss(inp_t, tgt_t)[0].item())
                param[idx] = orig - eps
                l_minus = float(tm.compute_loss(inp_t, tgt_t)[0].item())
                param[idx] = orig
            num_grad = (l_plus - l_minus) / (2.0 * eps)
            denom = max(1e-6, abs(num_grad) + abs(anal_grad))
            rel_err = abs(num_grad - anal_grad) / denom
            max_rel_err = max(max_rel_err, rel_err)
            checks.append((name, round(anal_grad, 6), round(num_grad, 6), round(rel_err, 8)))
        tol = 5e-2 if tm.dtype == torch.float32 else 1e-4
        return {
            "passed": max_rel_err < tol,
            "backend": model.backend,
            "device": str(tm.device),
            "max_relative_error": max_rel_err,
            "probes": checks,
        }

    _, _, grads = model.forward_loss_and_backward(inp, tgt)
    eps = 1e-5
    probes = [
        ("tok_emb[66][1]", model.params["tok_emb"][66], 1, grads["tok_emb"][66][1]),
        ("wq[0][2]", model.params["layers"][0]["wq"][0], 2, grads["layers"][0]["wq"][0][2]),
        ("wk[1][3]", model.params["layers"][0]["wk"][1], 3, grads["layers"][0]["wk"][1][3]),
        ("wv[2][1]", model.params["layers"][0]["wv"][2], 1, grads["layers"][0]["wv"][2][1]),
        ("wo[3][0]", model.params["layers"][0]["wo"][3], 0, grads["layers"][0]["wo"][3][0]),
        ("w_gate[1][4]", model.params["layers"][0]["w_gate"][1], 4, grads["layers"][0]["w_gate"][1][4]),
        ("w_up[2][5]", model.params["layers"][0]["w_up"][2], 5, grads["layers"][0]["w_up"][2][5]),
        ("w_down[4][1]", model.params["layers"][0]["w_down"][4], 1, grads["layers"][0]["w_down"][4][1]),
        ("gamma1[0]", model.params["layers"][0]["gamma1"], 0, grads["layers"][0]["gamma1"][0]),
        ("lm_head_w[2][67]", model.params["lm_head_w"][2], 67, grads["lm_head_w"][2][67]),
    ]

    max_rel_err = 0.0
    checks = []
    for name, vec, idx, anal_grad in probes:
        orig = vec[idx]
        vec[idx] = orig + eps
        l_plus, _, _ = model.forward_loss_and_backward(inp, tgt)
        vec[idx] = orig - eps
        l_minus, _, _ = model.forward_loss_and_backward(inp, tgt)
        vec[idx] = orig
        num_grad = (l_plus - l_minus) / (2.0 * eps)
        denom = max(1e-7, abs(num_grad) + abs(anal_grad))
        rel_err = abs(num_grad - anal_grad) / denom
        if rel_err > max_rel_err:
            max_rel_err = rel_err
        checks.append((name, round(anal_grad, 6), round(num_grad, 6), round(rel_err, 8)))

    return {
        "passed": max_rel_err < 1e-4,
        "backend": "pure",
        "device": "pure_python",
        "max_relative_error": max_rel_err,
        "probes": checks,
    }


__all__ = [
    "TORCH_AVAILABLE",
    "CUDA_AVAILABLE",
    "PureZyrquenV2Config",
    "PureNativeTransformerLMV2",
    "PureContinualTrainerV2",
    "NativeTorchTransformerLMV2",
    "NativeCUDATransformerLMV2",
    "get_cuda_device_summary",
    "resolve_v2_backend",
    "validate_legacy_tree_structure",
    "verify_v2_gradients",
]
