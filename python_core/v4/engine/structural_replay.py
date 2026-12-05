"""Structural & Failure-Aware Continual Replay Buffer for ZYRQUEN V4."""

from __future__ import annotations

import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

_PYTHON_CORE = Path(__file__).resolve().parents[2]
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (_REPO_ROOT, _PYTHON_CORE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from v2.zyrquen_v2_trainer import CodingTask, detect_task_leakage  # noqa: E402


class StructuralReplayBuffer:
    """Continual replay buffer supporting pinned retention anchors, failure priority, and zero leakage."""

    def __init__(
        self,
        max_size: int = 512,
        *,
        seed: int = 42,
        protected_tasks: Optional[Sequence[CodingTask]] = None,
    ) -> None:
        self.max_size = max(16, int(max_size))
        self.rng = random.Random(seed)
        self.protected_tasks: List[CodingTask] = list(protected_tasks or [])
        self.pinned: List[str] = []
        self.buffer: List[Dict[str, Any]] = []
        self._seen_codes: set[str] = set()

    def _assert_leak_free(self, sample: str) -> None:
        if self.protected_tasks:
            leaks = detect_task_leakage([sample], self.protected_tasks)
            if leaks:
                raise ValueError(f"Refusing to insert leaked task into replay buffer: {leaks}")

    def pin_samples(self, samples: Sequence[str]) -> None:
        for s in samples:
            self._assert_leak_free(s)
            if s not in self.pinned:
                self.pinned.append(s)

    def push(
        self,
        sample: str,
        *,
        failure_reason: str = "retention",
        family: str = "general",
        priority: float = 1.0,
    ) -> bool:
        self._assert_leak_free(sample)
        if sample in self._seen_codes:
            for item in self.buffer:
                if item["code"] == sample:
                    item["priority"] = max(float(item["priority"]), float(priority))
                    item["reason"] = failure_reason
                    return False
        if len(self.buffer) >= self.max_size:
            # Evict lowest-priority non-pinned entry
            victim_idx = min(
                range(len(self.buffer)), key=lambda i: float(self.buffer[i]["priority"])
            )
            removed = self.buffer.pop(victim_idx)
            self._seen_codes.discard(removed["code"])
        self.buffer.append(
            {
                "code": sample,
                "reason": failure_reason,
                "family": family,
                "priority": float(priority),
            }
        )
        self._seen_codes.add(sample)
        return True

    def push_many(
        self,
        samples: Sequence[str],
        *,
        failure_reason: str = "curriculum",
        priority: float = 1.0,
    ) -> int:
        added = 0
        for s in samples:
            if self.push(s, failure_reason=failure_reason, priority=priority):
                added += 1
        return added

    def boost_from_error_analysis(
        self,
        eval_details: Sequence[Dict[str, Any]],
        train_pool: Sequence[str],
    ) -> Dict[str, Any]:
        """Translate sandbox failure types into higher-priority replay of matching leak-free train patterns."""
        syntax_failures = sum(
            1 for d in eval_details if not d.get("passed") and d.get("error_type") == "SyntaxError"
        )
        name_or_logic_failures = sum(
            1
            for d in eval_details
            if not d.get("passed") and d.get("error_type") in ("NameError", "TypeError", "AssertionError")
        )
        boosted = 0
        for code in train_pool:
            prio = 1.0
            reason = "curriculum"
            if syntax_failures > 0 and ("return " in code or "if " in code):
                prio += 0.5 * syntax_failures
                reason = "structural_syntax_reinforcement"
            if name_or_logic_failures > 0 and any(
                kw in code for kw in ("sum(", "len(", "sorted(", "max(", "min(", "set(")
            ):
                prio += 0.75 * name_or_logic_failures
                reason = "semantic_logic_reinforcement"
            self.push(code, failure_reason=reason, priority=prio)
            boosted += 1
        return {
            "syntax_failures_observed": syntax_failures,
            "logic_failures_observed": name_or_logic_failures,
            "train_items_reweighted": boosted,
            "total_buffer_size": len(self),
        }

    def sample_texts(self, count: int) -> List[str]:
        if count <= 0:
            return []
        pool: List[str] = []
        # Reserve up to half of replay slots for pinned retention anchors
        if self.pinned:
            n_pin = min(len(self.pinned), max(1, count // 2))
            pool.extend(self.rng.sample(self.pinned, n_pin))
        rem = count - len(pool)
        if rem > 0 and self.buffer:
            weights = [max(0.1, float(item["priority"])) for item in self.buffer]
            chosen = self.rng.choices(self.buffer, weights=weights, k=rem)
            pool.extend(item["code"] for item in chosen)
        elif rem > 0 and self.pinned:
            pool.extend(self.rng.choices(self.pinned, k=rem))
        return pool[:count]

    def __len__(self) -> int:
        return len(self.pinned) + len(self.buffer)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "max_size": self.max_size,
            "pinned": list(self.pinned),
            "buffer": list(self.buffer),
        }

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        *,
        seed: int = 42,
        protected_tasks: Optional[Sequence[CodingTask]] = None,
    ) -> "StructuralReplayBuffer":
        buf = cls(
            max_size=int(data.get("max_size", 512)),
            seed=seed,
            protected_tasks=protected_tasks,
        )
        buf.pin_samples(list(data.get("pinned", [])))
        for entry in data.get("buffer", []):
            if isinstance(entry, dict) and "code" in entry:
                buf.push(
                    str(entry["code"]),
                    failure_reason=str(entry.get("reason", "restored")),
                    family=str(entry.get("family", "general")),
                    priority=float(entry.get("priority", 1.0)),
                )
            elif isinstance(entry, str):
                buf.push(entry, failure_reason="migrated_v2_replay", priority=1.0)
        return buf
