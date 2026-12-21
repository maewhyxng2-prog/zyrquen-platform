from __future__ import annotations

import unittest

import torch
import torch.nn as nn
import torch.nn.functional as F

from python_core.zyrquen_800m.model import (
    Zyrquen800M,
    Zyrquen800MConfig,
    apply_rope,
    build_rope_cache,
)
from python_core.zyrquen_800m.train import IGNORE_ID, run_epoch


class TinyByteModel(nn.Module):
    def __init__(self):
        super().__init__()
        self.embedding = nn.Embedding(258, 16)
        self.projection = nn.Linear(16, 258)

    def forward(self, input_ids):
        return self.projection(self.embedding(input_ids))


class Zyrquen800MRuntimeTests(unittest.TestCase):
    def test_cached_rope_matches_reference_formula(self):
        torch.manual_seed(7)
        batch, heads, seq, head_dim = 2, 4, 9, 8
        x = torch.randn(batch, heads, seq, head_dim)
        positions = torch.arange(seq, dtype=torch.float32)
        inv_freq = 1.0 / (
            10000.0 ** (torch.arange(0, head_dim, 2, dtype=torch.float32) / head_dim)
        )
        angles = torch.outer(positions, inv_freq)
        cos = angles.cos()[None, None, :, :]
        sin = angles.sin()[None, None, :, :]
        expected = torch.empty_like(x)
        expected[..., 0::2] = x[..., 0::2] * cos - x[..., 1::2] * sin
        expected[..., 1::2] = x[..., 0::2] * sin + x[..., 1::2] * cos
        cached_cos, cached_sin = build_rope_cache(seq, head_dim, x.device, x.dtype)
        actual = apply_rope(x, cached_cos, cached_sin)
        self.assertTrue(torch.allclose(actual, expected, atol=1e-6, rtol=1e-6))

    def test_small_transformer_forward_backward_with_checkpointing(self):
        cfg = Zyrquen800MConfig(
            vocab_size=258,
            d_model=16,
            n_layers=2,
            n_heads=4,
            d_ff=32,
            max_seq_len=16,
        )
        model = Zyrquen800M(cfg)
        model.gradient_checkpointing = True
        input_ids = torch.tensor([[65, 66, 67, 68]], dtype=torch.long)
        logits = model(input_ids)
        self.assertEqual(tuple(logits.shape), (1, 4, 258))
        loss = F.cross_entropy(logits.reshape(-1, 258), input_ids.reshape(-1))
        loss.backward()
        self.assertTrue(all(
            parameter.grad is None or torch.isfinite(parameter.grad).all()
            for parameter in model.parameters()
        ))

    def test_gradient_accumulation_handles_partial_final_window(self):
        torch.manual_seed(11)
        model = TinyByteModel()
        optimizer = torch.optim.SGD(model.parameters(), lr=0.05)
        rows = [
            {"task_id": "a", "input": "fix:", "target": "one"},
            {"task_id": "b", "input": "fix:", "target": "two"},
            {"task_id": "c", "input": "fix:", "target": "three"},
        ]
        before = [parameter.detach().clone() for parameter in model.parameters()]
        metrics = run_epoch(
            model, rows, optimizer, torch.device("cpu"), 32,
            train=True, scaler=None, grad_accum_steps=2,
        )
        self.assertEqual(metrics["optimizer_updates"], 2)
        self.assertTrue(torch.isfinite(torch.tensor(metrics["loss"])))
        self.assertTrue(any(
            not torch.equal(old, new.detach())
            for old, new in zip(before, model.parameters())
        ))

    def test_validation_does_not_update_weights(self):
        model = TinyByteModel()
        optimizer = torch.optim.SGD(model.parameters(), lr=0.05)
        rows = [{"task_id": "v", "input": "fix:", "target": "ok"}]
        before = [parameter.detach().clone() for parameter in model.parameters()]
        metrics = run_epoch(
            model, rows, optimizer, torch.device("cpu"), 32,
            train=False, scaler=None,
        )
        self.assertEqual(metrics["optimizer_updates"], 0)
        self.assertTrue(all(
            torch.equal(old, new.detach())
            for old, new in zip(before, model.parameters())
        ))


if __name__ == "__main__":
    unittest.main()
