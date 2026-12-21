"""ZYRQUEN 800M: independent decoder-only Transformer architecture.

This is a new model family. It does not load or mutate Native V2 checkpoints.
Parameter count is derived from the instantiated PyTorch modules.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F


@dataclass(frozen=True)
class Zyrquen800MConfig:
    vocab_size: int = 258
    d_model: int = 2048
    n_layers: int = 16
    n_heads: int = 16
    d_ff: int = 5400
    max_seq_len: int = 2048
    norm_eps: float = 1e-5

    def __post_init__(self):
        if self.d_model % self.n_heads:
            raise ValueError("d_model must be divisible by n_heads")
        if (self.d_model // self.n_heads) % 2:
            raise ValueError("head_dim must be even for RoPE")


class RMSNorm(nn.Module):
    def __init__(self, dim: int, eps: float):
        super().__init__()
        self.weight = nn.Parameter(torch.ones(dim))
        self.eps = eps

    def forward(self, x):
        scale = torch.rsqrt(x.float().pow(2).mean(dim=-1, keepdim=True) + self.eps)
        return (x * scale.to(dtype=x.dtype)) * self.weight


def build_rope_cache(seq_len: int, head_dim: int, device, dtype, base: float = 10000.0):
    """Build rotary position factors once per forward and reuse across all layers."""
    positions = torch.arange(seq_len, device=device, dtype=torch.float32)
    inv_freq = 1.0 / (
        base ** (torch.arange(0, head_dim, 2, device=device, dtype=torch.float32) / head_dim)
    )
    angles = torch.outer(positions, inv_freq)
    return (
        angles.cos().to(dtype=dtype)[None, None, :, :],
        angles.sin().to(dtype=dtype)[None, None, :, :],
    )


def apply_rope(x, cos, sin):
    x_even = x[..., 0::2]
    x_odd = x[..., 1::2]
    out = torch.empty_like(x)
    out[..., 0::2] = x_even * cos - x_odd * sin
    out[..., 1::2] = x_even * sin + x_odd * cos
    return out


class SwiGLU(nn.Module):
    def __init__(self, cfg):
        super().__init__()
        self.gate = nn.Linear(cfg.d_model, cfg.d_ff, bias=False)
        self.up = nn.Linear(cfg.d_model, cfg.d_ff, bias=False)
        self.down = nn.Linear(cfg.d_ff, cfg.d_model, bias=False)

    def forward(self, x):
        return self.down(F.silu(self.gate(x)) * self.up(x))


class SelfAttention(nn.Module):
    def __init__(self, cfg):
        super().__init__()
        self.heads = cfg.n_heads
        self.head_dim = cfg.d_model // cfg.n_heads
        self.q = nn.Linear(cfg.d_model, cfg.d_model, bias=False)
        self.k = nn.Linear(cfg.d_model, cfg.d_model, bias=False)
        self.v = nn.Linear(cfg.d_model, cfg.d_model, bias=False)
        self.o = nn.Linear(cfg.d_model, cfg.d_model, bias=False)

    def forward(self, x, rope_cos, rope_sin):
        batch, seq, dim = x.shape
        shape = (batch, seq, self.heads, self.head_dim)
        q = apply_rope(self.q(x).view(shape).transpose(1, 2), rope_cos, rope_sin)
        k = apply_rope(self.k(x).view(shape).transpose(1, 2), rope_cos, rope_sin)
        v = self.v(x).view(shape).transpose(1, 2)
        y = F.scaled_dot_product_attention(q, k, v, is_causal=True)
        return self.o(y.transpose(1, 2).contiguous().view(batch, seq, dim))


class TransformerBlock(nn.Module):
    def __init__(self, cfg):
        super().__init__()
        self.norm1 = RMSNorm(cfg.d_model, cfg.norm_eps)
        self.attn = SelfAttention(cfg)
        self.norm2 = RMSNorm(cfg.d_model, cfg.norm_eps)
        self.mlp = SwiGLU(cfg)

    def forward(self, x, rope_cos, rope_sin):
        x = x + self.attn(self.norm1(x), rope_cos, rope_sin)
        return x + self.mlp(self.norm2(x))


class Zyrquen800M(nn.Module):
    def __init__(self, cfg: Zyrquen800MConfig = Zyrquen800MConfig()):
        super().__init__()
        self.cfg = cfg
        self.token_embedding = nn.Embedding(cfg.vocab_size, cfg.d_model)
        self.layers = nn.ModuleList([TransformerBlock(cfg) for _ in range(cfg.n_layers)])
        self.final_norm = RMSNorm(cfg.d_model, cfg.norm_eps)
        self.lm_head = nn.Linear(cfg.d_model, cfg.vocab_size, bias=False)

    def forward(self, input_ids):
        if input_ids.ndim != 2:
            raise ValueError("input_ids must have shape [batch, sequence]")
        if input_ids.shape[1] > self.cfg.max_seq_len:
            raise ValueError("sequence exceeds max_seq_len")
        x = self.token_embedding(input_ids)
        if input_ids.device.type == "cuda" and torch.is_autocast_enabled("cuda"):
            rope_dtype = torch.get_autocast_dtype("cuda")
        else:
            rope_dtype = x.dtype
        rope_cos, rope_sin = build_rope_cache(
            input_ids.shape[1], self.cfg.d_model // self.cfg.n_heads, x.device, rope_dtype
        )
        for layer in self.layers:
            if self.training and getattr(self, "gradient_checkpointing", False):
                from torch.utils.checkpoint import checkpoint
                x = checkpoint(layer, x, rope_cos, rope_sin, use_reentrant=False)
            else:
                x = layer(x, rope_cos, rope_sin)
        return self.lm_head(self.final_norm(x))

    def parameter_count(self):
        return sum(p.numel() for p in self.parameters())

    def save_config(self, path):
        Path(path).write_text(json.dumps(asdict(self.cfg), indent=2) + "\n", encoding="utf-8")
