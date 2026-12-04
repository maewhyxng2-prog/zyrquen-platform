"""ZYRQUEN V5 Experience Replay Buffer (Verified Successes + Execution Failure Diagnostics)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

_PYTHON_CORE = Path(__file__).resolve().parents[1]
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (_REPO_ROOT, _PYTHON_CORE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from v2.repo_corpus_builder import normalize_ast_sha256  # noqa: E402
from v2.zyrquen_v2_trainer import CodingTask  # noqa: E402
from v4.core.ast_validator import ASTValidator  # noqa: E402
from v4.engine.structural_replay import StructuralReplayBuffer  # noqa: E402


class ExperienceReplayBuffer(StructuralReplayBuffer):
    """Extends V4 StructuralReplayBuffer to track verified execution successes and failure patterns."""

    def __init__(
        self,
        max_size: int = 768,
        *,
        seed: int = 42,
        protected_tasks: Optional[Sequence[CodingTask]] = None,
    ) -> None:
        super().__init__(max_size=max_size, seed=seed, protected_tasks=protected_tasks)
        self._protected_ast_hashes = {
            normalize_ast_sha256(t.reference_solution)
            for t in self.protected_tasks
            if t.reference_solution
        }
        self.success_count: int = 0
        self.failure_count: int = 0

    def _assert_leak_free(self, sample: str) -> None:
        super()._assert_leak_free(sample)
        if self._protected_ast_hashes:
            try:
                ah = normalize_ast_sha256(sample)
            except (SyntaxError, ValueError, TypeError):
                ah = None
            if ah is not None and ah in self._protected_ast_hashes:
                raise ValueError("Refusing to insert AST-equivalent protected task into V5 replay buffer")

    def record_execution_experience(
        self,
        *,
        generated_code: str,
        reference_code: Optional[str],
        execution_result: Dict[str, Any],
        family: str = "general",
    ) -> Dict[str, Any]:
        """Record a real execution outcome from a leak-free training challenge.

        - If the model's generated solution actually passed real sandbox assertions & AST,
          store the model's own verified successful trace with elevated replay priority.
        - If it failed, classify the error (`SyntaxError`, `NameError`, `AssertionError`, etc.),
          increment failure stats, and reinforce the leak-free reference structural pattern.
        """
        passed = bool(execution_result.get("success"))
        err_type = str(execution_result.get("error_type", "other"))

        if passed:
            ok_ast, _ = ASTValidator.validate_code(generated_code)
            if ok_ast:
                self.push(
                    generated_code,
                    failure_reason="verified_self_success",
                    family=family,
                    priority=2.5,
                )
                self.success_count += 1
                return {"recorded": "verified_self_success", "error_type": "passed"}

        self.failure_count += 1
        if reference_code:
            ok_ref, _ = ASTValidator.validate_code(reference_code)
            if ok_ref:
                self.push(
                    reference_code,
                    failure_reason=f"failure_remediation:{err_type}",
                    family=family,
                    priority=3.0 if err_type == "SyntaxError" else 2.25,
                )
                return {"recorded": "failure_remediation", "error_type": err_type}

        return {"recorded": "failure_logged_only", "error_type": err_type}

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        base["success_count"] = self.success_count
        base["failure_count"] = self.failure_count
        return base

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        *,
        seed: int = 42,
        protected_tasks: Optional[Sequence[CodingTask]] = None,
    ) -> "ExperienceReplayBuffer":
        buf = cls(
            max_size=int(data.get("max_size", 768)),
            seed=seed,
            protected_tasks=protected_tasks,
        )
        buf.success_count = int(data.get("success_count", 0))
        buf.failure_count = int(data.get("failure_count", 0))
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
                buf.push(entry, failure_reason="migrated_replay", priority=1.0)
        return buf
