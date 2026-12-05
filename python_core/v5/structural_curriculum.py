"""ZYRQUEN V5 Adaptive Structural Curriculum & General Problem-Solving Splits.

Extends V4's leak-free curriculum with:
  - Tier 1..4 progressive code & structural reasoning examples
  - Leak-free executable training challenges (`train_exec_tasks`) for Execution-Guided Learning
  - Strictly disjoint Validation, Regression, and Held-Out General Problem-Solving Test tasks
  - AdaptiveCurriculumScheduler driven by measured execution & AST metrics (not raw loss)
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Sequence

_PYTHON_CORE = Path(__file__).resolve().parents[1]
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (_REPO_ROOT, _PYTHON_CORE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from v2.repo_corpus_builder import normalize_ast_sha256  # noqa: E402
from v2.zyrquen_v2_trainer import CodingTask, detect_task_leakage  # noqa: E402
from v4.core.ast_validator import ASTValidator  # noqa: E402
from v4.data.curriculum_data import (  # noqa: E402
    CURRICULUM_STAGES,
    build_regression_tasks,
    build_unseen_test_tasks,
    build_validation_tasks,
)

V5_STAGE4_STRUCTURAL_REASONING: List[str] = [
    "def two_sum_indices(nums, target):\n    seen = {}\n    for idx, val in enumerate(nums):\n        need = target - val\n        if need in seen:\n            return (seen[need], idx)\n        seen[val] = idx\n    return None\n",
    "def matrix_transpose(grid):\n    if not grid or not grid[0]:\n        return []\n    rows, cols = len(grid), len(grid[0])\n    return [[grid[r][c] for r in range(rows)] for c in range(cols)]\n",
    "def run_length_encode(items):\n    if not items:\n        return []\n    out = []\n    cur, cnt = items[0], 1\n    for x in items[1:]:\n        if x == cur:\n            cnt += 1\n        else:\n            out.append((cur, cnt))\n            cur, cnt = x, 1\n    out.append((cur, cnt))\n    return out\n",
    "def topological_indegree(nodes, edges):\n    indeg = {u: 0 for u in nodes}\n    for _, dst in edges:\n        indeg[dst] = indeg.get(dst, 0) + 1\n    return [u for u in nodes if indeg.get(u, 0) == 0]\n",
    "def evaluate_rpn_add_sub(tokens):\n    stack = []\n    for tok in tokens:\n        if tok in ('+', '-'):\n            b = stack.pop()\n            a = stack.pop()\n            stack.append(a + b if tok == '+' else a - b)\n        else:\n            stack.append(int(tok))\n    return stack[-1] if stack else 0\n",
]


def build_v5_train_exec_tasks() -> List[CodingTask]:
    """Executable challenges strictly from the training distribution for Execution-Guided Learning."""
    return [
        CodingTask(
            task_id="train_exec_clamp",
            family="train_bounds",
            prompt="def clamp_val(x, lo, hi):\n    return ",
            reference_solution="def clamp_val(x, lo, hi):\n    return max(lo, min(hi, x))\n",
            test_code="assert clamp_val(5, 0, 10) == 5 and clamp_val(-3, 0, 10) == 0 and clamp_val(99, 0, 10) == 10",
            category="train_exec",
        ),
        CodingTask(
            task_id="train_exec_sum_pos",
            family="train_aggregation",
            prompt="def sum_positive(nums):\n    total = 0\n",
            reference_solution="def sum_positive(nums):\n    total = 0\n    for n in nums:\n        if n > 0:\n            total += n\n    return total\n",
            test_code="assert sum_positive([-1, 3, 0, 4]) == 7 and sum_positive([]) == 0",
            category="train_exec",
        ),
        CodingTask(
            task_id="train_exec_balanced",
            family="train_stack_structure",
            prompt="def balanced_brackets(s):\n    pairs = {')': '(', ']': '[', '}': '{'}\n",
            reference_solution="def balanced_brackets(s):\n    pairs = {')': '(', ']': '[', '}': '{'}\n    stack = []\n    for ch in s:\n        if ch in '([{':\n            stack.append(ch)\n        elif ch in pairs:\n            if not stack or stack.pop() != pairs[ch]:\n                return False\n    return len(stack) == 0\n",
            test_code="assert balanced_brackets('([{}])') is True and balanced_brackets('([)]') is False",
            category="train_exec",
        ),
        CodingTask(
            task_id="train_exec_bsearch",
            family="train_binary_search",
            prompt="def binary_search_idx(arr, target):\n    lo, hi = 0, len(arr) - 1\n",
            reference_solution="def binary_search_idx(arr, target):\n    lo, hi = 0, len(arr) - 1\n    while lo <= hi:\n        mid = (lo + hi) // 2\n        if arr[mid] == target:\n            return mid\n        if arr[mid] < target:\n            lo = mid + 1\n        else:\n            hi = mid - 1\n    return -1\n",
            test_code="assert binary_search_idx([1, 3, 5, 9], 5) == 2 and binary_search_idx([1, 3, 5], 2) == -1",
            category="train_exec",
        ),
    ]


def build_v5_unseen_test_tasks() -> List[CodingTask]:
    """Held-out evaluation suite preserving canonical V2/V4 unseen tasks plus general problem solving."""
    base_unseen = build_unseen_test_tasks()
    extra_general = [
        CodingTask(
            task_id="unseen_v5_second_largest",
            family="second_order_statistic",
            prompt="def second_largest(nums):\n    uniq = ",
            reference_solution="def second_largest(nums):\n    uniq = sorted(set(nums))\n    return uniq[-2] if len(uniq) >= 2 else None\n",
            test_code="assert second_largest([5, 1, 5, 3]) == 3 and second_largest([7]) is None",
            category="unseen",
        ),
    ]
    return base_unseen + extra_general


@dataclass
class V5CurriculumBundle:
    tier1_syntax: List[str]
    tier2_composition: List[str]
    tier3_semantics: List[str]
    tier4_reasoning: List[str]
    train_exec_tasks: List[CodingTask]
    validation_tasks: List[CodingTask]
    regression_tasks: List[CodingTask]
    unseen_test_tasks: List[CodingTask]

    @property
    def all_train_texts(self) -> List[str]:
        return list(
            dict.fromkeys(
                self.tier1_syntax
                + self.tier2_composition
                + self.tier3_semantics
                + self.tier4_reasoning
            )
        )

    def texts_up_to_tier(self, tier: int) -> List[str]:
        t = max(1, min(4, int(tier)))
        pools: List[str] = list(self.tier1_syntax)
        if t >= 2:
            pools.extend(self.tier2_composition)
        if t >= 3:
            pools.extend(self.tier3_semantics)
        if t >= 4:
            pools.extend(self.tier4_reasoning)
        return list(dict.fromkeys(pools))


class AdaptiveCurriculumScheduler:
    """Adjusts curriculum tier & structural focus strictly from execution/AST evidence."""

    def __init__(self, initial_tier: int = 1, max_tier: int = 4) -> None:
        self.current_tier = max(1, min(max_tier, int(initial_tier)))
        self.max_tier = int(max_tier)
        self.history: List[Dict[str, Any]] = []

    def update(
        self,
        *,
        cycle: int,
        val_ast_rate: float,
        val_pass_rate: float,
        reg_pass_rate: float,
    ) -> Dict[str, Any]:
        prev_tier = self.current_tier
        reason = "maintain_current_tier"

        if reg_pass_rate < 0.5 and self.current_tier > 1 and val_ast_rate < 0.5:
            self.current_tier -= 1
            reason = "regression_or_syntax_drop_reinforce_foundation"
        elif val_pass_rate >= 0.5 or (val_ast_rate >= 0.75 and cycle >= self.current_tier):
            if self.current_tier < self.max_tier:
                self.current_tier += 1
                reason = "structural_readiness_verified_advance_tier"
        elif cycle == 1 and self.current_tier < 2 and val_ast_rate >= 0.5:
            self.current_tier = 2
            reason = "syntax_baseline_met_advance_composition"

        record = {
            "cycle": cycle,
            "previous_tier": prev_tier,
            "next_tier": self.current_tier,
            "val_ast_rate": round(val_ast_rate, 4),
            "val_pass_rate": round(val_pass_rate, 4),
            "reg_pass_rate": round(reg_pass_rate, 4),
            "reason": reason,
        }
        self.history.append(record)
        return record


def verify_v5_isolation(bundle: V5CurriculumBundle) -> Dict[str, Any]:
    train_texts = bundle.all_train_texts
    for idx, txt in enumerate(train_texts):
        ok, meta = ASTValidator.validate_code(txt)
        if not ok:
            raise RuntimeError(f"Invalid syntax in V5 curriculum train item #{idx}: {meta}")

    protected = bundle.validation_tasks + bundle.unseen_test_tasks
    leaks = detect_task_leakage(train_texts, protected)

    protected_hashes: Dict[str, str] = {}
    for task in protected:
        if task.reference_solution:
            protected_hashes[normalize_ast_sha256(task.reference_solution)] = task.task_id

    ast_leaks: List[Dict[str, str]] = []
    for txt in train_texts:
        ah = normalize_ast_sha256(txt)
        if ah in protected_hashes:
            ast_leaks.append({"protected_task": protected_hashes[ah], "reason": "ast_clone"})

    # Ensure train_exec_tasks also never collide with protected val/unseen tasks
    exec_refs = [t.reference_solution or t.prompt for t in bundle.train_exec_tasks]
    exec_leaks = detect_task_leakage(exec_refs, protected)

    all_leaks = leaks + ast_leaks + exec_leaks
    if all_leaks:
        raise RuntimeError(f"V5 Curriculum isolation violation detected: {all_leaks}")

    return {
        "passed": True,
        "train_counts": {
            "tier1_syntax": len(bundle.tier1_syntax),
            "tier2_composition": len(bundle.tier2_composition),
            "tier3_semantics": len(bundle.tier3_semantics),
            "tier4_reasoning": len(bundle.tier4_reasoning),
            "total_unique": len(train_texts),
            "train_exec_challenges": len(bundle.train_exec_tasks),
        },
        "validation_count": len(bundle.validation_tasks),
        "regression_count": len(bundle.regression_tasks),
        "unseen_test_count": len(bundle.unseen_test_tasks),
        "leakage_count": 0,
    }


def load_v5_curriculum_bundle() -> V5CurriculumBundle:
    bundle = V5CurriculumBundle(
        tier1_syntax=list(CURRICULUM_STAGES["stage1_syntax"]),
        tier2_composition=list(CURRICULUM_STAGES["stage2_composition"]),
        tier3_semantics=list(CURRICULUM_STAGES["stage3_semantics"]),
        tier4_reasoning=list(V5_STAGE4_STRUCTURAL_REASONING),
        train_exec_tasks=build_v5_train_exec_tasks(),
        validation_tasks=build_validation_tasks(),
        regression_tasks=build_regression_tasks(),
        unseen_test_tasks=build_v5_unseen_test_tasks(),
    )
    verify_v5_isolation(bundle)
    return bundle
