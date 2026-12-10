"""V6 Transformer ranker runtime.

Architecture and tensor names match the recovered e1_b_ranker_v6_best checkpoint.
Input encoding is deliberately external: callers must use the exact
ranker_b_v2_256_framed tokenizer and must not silently truncate inputs.
"""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

import torch
from torch import nn


PAD = 0
VOCAB_SIZE = 257
D_MODEL = 128
N_HEAD = 4
D_FF = 512
LAYERS = 4
DROPOUT = 0.1
MAX_LEN = 256


class V6Ranker(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.emb = nn.Embedding(VOCAB_SIZE, D_MODEL, padding_idx=PAD)
        self.pos = nn.Embedding(MAX_LEN, D_MODEL)
        layer = nn.TransformerEncoderLayer(
            d_model=D_MODEL,
            nhead=N_HEAD,
            dim_feedforward=D_FF,
            dropout=DROPOUT,
            batch_first=True,
        )
        self.enc = nn.TransformerEncoder(layer, num_layers=LAYERS)
        self.head = nn.Linear(D_MODEL, 1)

    def forward(self, token_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        if token_ids.ndim != 2 or attention_mask.shape != token_ids.shape:
            raise ValueError("token_ids and attention_mask must have shape [batch, seq]")
        if token_ids.size(1) == 0 or token_ids.size(1) > MAX_LEN:
            raise ValueError(f"sequence length must be 1..{MAX_LEN}")
        if token_ids.dtype != torch.long:
            raise TypeError("token_ids must use torch.long")
        if torch.any(token_ids < 0) or torch.any(token_ids >= VOCAB_SIZE):
            raise ValueError(f"token IDs must be in [0, {VOCAB_SIZE - 1}]")
        positions = torch.arange(token_ids.size(1), device=token_ids.device)
        hidden = self.emb(token_ids) + self.pos(positions).unsqueeze(0)
        padding_mask = attention_mask.eq(0)
        hidden = self.enc(hidden, src_key_padding_mask=padding_mask)
        valid = attention_mask.to(hidden.dtype).unsqueeze(-1)
        pooled = (hidden * valid).sum(dim=1) / valid.sum(dim=1).clamp(min=1)
        return self.head(pooled).squeeze(-1)


def load_v6_ranker(checkpoint_path: str | Path, device: str | torch.device = "cpu") -> V6Ranker:
    """Load the recovered checkpoint without changing or rewriting it."""
    target = torch.device(device)
    if target.type == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA requested but unavailable; refusing CPU fallback")
    payload = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    if not isinstance(payload, dict) or "model_state_dict" not in payload:
        raise ValueError("Unsupported V6 checkpoint payload")
    metadata = payload.get("metadata", {})
    if metadata.get("architecture") != "V6_Autonomous_Intelligence":
        raise ValueError("Checkpoint architecture metadata mismatch")
    if metadata.get("vocab_size") != VOCAB_SIZE or metadata.get("sequence_len") != MAX_LEN:
        raise ValueError("Checkpoint tokenizer/sequence metadata mismatch")
    model = V6Ranker()
    model.load_state_dict(payload["model_state_dict"], strict=True)
    model.to(target)
    model.eval()
    return model


@torch.inference_mode()
def rank_encoded_candidates(
    model: V6Ranker,
    encoded_candidates: Sequence[tuple[Sequence[int], Sequence[int]]],
) -> list[dict]:
    """Score already-tokenized candidates; higher score ranks first.

    Each item is (token_ids, attention_mask). This function does not invent
    candidate labels or claim a patch is correct; it only ranks model scores.
    """
    if not encoded_candidates:
        return []
    ids, masks = [], []
    for index, (token_ids, attention_mask) in enumerate(encoded_candidates):
        if len(token_ids) != len(attention_mask):
            raise ValueError(f"candidate {index}: token/mask length mismatch")
        if not 1 <= len(token_ids) <= MAX_LEN:
            raise ValueError(f"candidate {index}: invalid sequence length")
        ids.append(list(token_ids))
        masks.append(list(attention_mask))
    max_len = max(map(len, ids))
    batch_ids = torch.full((len(ids), max_len), PAD, dtype=torch.long)
    batch_mask = torch.zeros((len(ids), max_len), dtype=torch.long)
    for i, (row, mask) in enumerate(zip(ids, masks)):
        batch_ids[i, :len(row)] = torch.tensor(row, dtype=torch.long)
        batch_mask[i, :len(mask)] = torch.tensor(mask, dtype=torch.long)
    device = next(model.parameters()).device
    scores = model(batch_ids.to(device), batch_mask.to(device)).detach().cpu().tolist()
    order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
    return [
        {"candidate_index": i, "score": float(scores[i]), "rank": rank + 1}
        for rank, i in enumerate(order)
    ]
