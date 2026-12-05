"""Deterministic, stage-weighted sampling of training records (seeded; no randomness from the OS)."""

from __future__ import annotations

import random
from collections import Counter
from typing import Any, Sequence


class StageAwareSampler:
    def __init__(
        self,
        records: Sequence[dict[str, Any]],
        *,
        stage_weights: dict[str, float],
        seed: int = 0,
        num_samples: int | None = None,
    ) -> None:
        if not records:
            raise ValueError("StageAwareSampler requires at least one record.")
        self.records = records
        self.seed = int(seed)
        self.num_samples = int(num_samples if num_samples is not None else len(records))
        self.stage_counts: dict[str, int] = dict(Counter(str(r.get("stage")) for r in records))
        raw = {st: max(0.0, float(stage_weights.get(st, 0.0))) for st in self.stage_counts}
        total = sum(raw.values())
        if total <= 0:  # no usable weights: fall back to uniform across stages
            raw = {st: 1.0 for st in self.stage_counts}
            total = float(len(raw))
        self.normalized_weights = {st: round(w / total, 6) for st, w in raw.items()}
        self._weights = [
            self.normalized_weights[str(r.get("stage"))] / self.stage_counts[str(r.get("stage"))] for r in records
        ]

    def sample_indices(self) -> list[int]:
        rng = random.Random(self.seed)
        return rng.choices(range(len(self.records)), weights=self._weights, k=self.num_samples)

    def measure_stage_distribution(self, indices: Sequence[int]) -> dict[str, float]:
        if not indices:
            return {}
        c = Counter(str(self.records[i].get("stage")) for i in indices)
        n = len(indices)
        return {st: round(c.get(st, 0) / n, 6) for st in self.stage_counts}
