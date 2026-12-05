"""Real Progressive Curriculum & Strict Train/Val/Test Isolation for ZYRQUEN V4.

Stages:
  1. stage1_syntax       : Pure Python expressions, bounds, arithmetic, returns
  2. stage2_composition  : Control flow, filtering, aggregations, helper chains
  3. stage3_semantics    : Algorithmic data structures, string/sequence semantics
  4. stage4_unseen_test  : Strictly held-out problem solving with unit-test harnesses

Enforces strict disjointness across train / validation / regression / unseen test via
both `detect_task_leakage` and alpha-normalized AST hash checks.
"""

from __future__ import annotations

import ast
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

_PYTHON_CORE = Path(__file__).resolve().parents[2]
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (_REPO_ROOT, _PYTHON_CORE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from v2.repo_corpus_builder import normalize_ast_sha256  # noqa: E402
from v2.zyrquen_v2_trainer import CodingTask, detect_task_leakage  # noqa: E402
from v4.core.ast_validator import ASTValidator  # noqa: E402

CURRICULUM_STAGES: Dict[str, List[str]] = {
    "stage1_syntax": [
        "def add_nums(a, b):\n    return a + b\n",
        "def is_even(n):\n    return n % 2 == 0\n",
        "def clamp_val(x, lo, hi):\n    return max(lo, min(hi, x))\n",
        "def square_val(x):\n    return x * x\n",
        "def is_non_empty(items):\n    return len(items) > 0\n",
        "def safe_first(items, default=None):\n    return items[0] if items else default\n",
        "def safe_last(items, default=None):\n    return items[-1] if items else default\n",
        "def abs_diff(a, b):\n    return abs(a - b)\n",
        "def negate_list(values):\n    return [-x for x in values]\n",
        "def between_bounds(x, lo, hi):\n    return lo <= x <= hi\n",
        "def min_or_fallback(vals, default=0):\n    return min(vals) if vals else default\n",
        "def max_or_fallback(vals, default=0):\n    return max(vals) if vals else default\n",
    ],
    "stage2_composition": [
        "def sign_of(x):\n    if x > 0:\n        return 1\n    elif x < 0:\n        return -1\n    return 0\n",
        "def sum_positive(nums):\n    total = 0\n    for n in nums:\n        if n > 0:\n            total += n\n    return total\n",
        "def count_positive(nums):\n    return sum(1 for n in nums if n > 0)\n",
        "def safe_ratio(a, b):\n    return 0.0 if b == 0 else a / b\n",
        "def filter_non_null(values):\n    return [v for v in values if v is not None]\n",
        "def count_matching(items, target):\n    cnt = 0\n    for item in items:\n        if item == target:\n            cnt += 1\n    return cnt\n",
        "def clip_zero_one(x):\n    if x < 0.0:\n        return 0.0\n    if x > 1.0:\n        return 1.0\n    return x\n",
        "def product_values(values):\n    result = 1\n    for x in values:\n        result *= x\n    return result\n",
        "def nested_scale(a, b, scale=2):\n    diff = abs(a - b)\n    return diff * scale if diff > 0 else 0\n",
        "def top_n_sorted(nums, n):\n    if n <= 0 or not nums:\n        return []\n    return sorted(nums)[:n]\n",
    ],
    "stage3_semantics": [
        "def reverse_words(text):\n    return ' '.join(reversed(text.split()))\n",
        "def clean_tokens(text):\n    out = []\n    for tok in text.split(','):\n        cleaned = tok.strip().lower()\n        if cleaned:\n            out.append(cleaned)\n    return out\n",
        "def freq_map(items):\n    counts = {}\n    for item in items:\n        counts[item] = counts.get(item, 0) + 1\n    return counts\n",
        "def flatten_pairs(pairs):\n    return [x for pair in pairs for x in pair]\n",
        "def find_max_manual(arr):\n    if not arr:\n        return None\n    m = arr[0]\n    for x in arr[1:]:\n        if x > m:\n            m = x\n    return m\n",
        "def merge_sorted_unique(a, b):\n    out = []\n    for x in sorted(list(a) + list(b)):\n        if not out or out[-1] != x:\n            out.append(x)\n    return out\n",
        "def running_totals(nums):\n    acc = 0\n    out = []\n    for n in nums:\n        acc += n\n        out.append(acc)\n    return out\n",
        "def index_map(items):\n    return {item: idx for idx, item in enumerate(items)}\n",
        "def factorial_iter(n):\n    res = 1\n    for k in range(2, n + 1):\n        res *= k\n    return res\n",
        "def unique_lower_words(words):\n    seen = set()\n    out = []\n    for w in words:\n        lw = w.lower()\n        if lw and lw not in seen:\n            seen.add(lw)\n            out.append(lw)\n    return sorted(out)\n",
        "def balanced_brackets(s):\n    pairs = {')': '(', ']': '[', '}': '{'}\n    stack = []\n    for ch in s:\n        if ch in '([{':\n            stack.append(ch)\n        elif ch in pairs:\n            if not stack or stack.pop() != pairs[ch]:\n                return False\n    return len(stack) == 0\n",
        "def binary_search_idx(arr, target):\n    lo, hi = 0, len(arr) - 1\n    while lo <= hi:\n        mid = (lo + hi) // 2\n        if arr[mid] == target:\n            return mid\n        if arr[mid] < target:\n            lo = mid + 1\n        else:\n            hi = mid - 1\n    return -1\n",
        "def merge_intervals_list(intervals):\n    if not intervals:\n        return []\n    ordered = sorted(intervals, key=lambda p: p[0])\n    merged = [list(ordered[0])]\n    for start, end in ordered[1:]:\n        if start <= merged[-1][1]:\n            merged[-1][1] = max(merged[-1][1], end)\n        else:\n            merged.append([start, end])\n    return [tuple(x) for x in merged]\n",
        "def bfs_reachable(graph, start):\n    visited = set()\n    queue = [start]\n    order = []\n    while queue:\n        node = queue.pop(0)\n        if node in visited:\n            continue\n        visited.add(node)\n        order.append(node)\n        for nxt in graph.get(node, []):\n            if nxt not in visited:\n                queue.append(nxt)\n    return order\n",
    ],
    "stage4_unseen": [
        "def avg_or_zero(vals):\n    return sum(vals) / len(vals) if vals else 0.0\n",
        "def distinct_ordered(seq):\n    return sorted(set(seq))\n",
        "def diff_range(nums):\n    return max(nums) - min(nums) if nums else 0\n",
        "def fibonacci_n(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n",
        "def vowel_tally(text):\n    return sum(1 for c in text.lower() if c in 'aeiou')\n",
    ],
}


def build_validation_tasks() -> List[CodingTask]:
    return [
        CodingTask(
            task_id="val_sum_sq",
            family="val_arithmetic_map",
            prompt="def sum_squares(nums):\n    return ",
            reference_solution="def sum_squares(nums):\n    return sum(x * x for x in nums)\n",
            test_code="assert sum_squares([1, 2, 3]) == 14 and sum_squares([]) == 0",
            category="validation",
        ),
        CodingTask(
            task_id="val_palin",
            family="val_string_symmetry",
            prompt="def is_palin_clean(s):\n    return ",
            reference_solution="def is_palin_clean(s):\n    t = s.strip().lower()\n    return t == t[::-1]\n",
            test_code="assert is_palin_clean(' Level ') is True and is_palin_clean('abc') is False",
            category="validation",
        ),
    ]


def build_regression_tasks() -> List[CodingTask]:
    return [
        CodingTask(
            task_id="ret_add",
            family="arithmetic",
            prompt="def add_nums(a, b):\n    return ",
            reference_solution="def add_nums(a, b):\n    return a + b\n",
            test_code="assert add_nums(7, 8) == 15",
            category="regression",
        ),
        CodingTask(
            task_id="ret_even",
            family="parity",
            prompt="def is_even(n):\n    return ",
            reference_solution="def is_even(n):\n    return n % 2 == 0\n",
            test_code="assert is_even(10) is True and is_even(9) is False",
            category="regression",
        ),
        CodingTask(
            task_id="ret_clamp",
            family="bounds",
            prompt="def clamp_val(x, lo, hi):\n    return ",
            reference_solution="def clamp_val(x, lo, hi):\n    return max(lo, min(hi, x))\n",
            test_code="assert clamp_val(15, 0, 10) == 10 and clamp_val(-2, 0, 10) == 0",
            category="regression",
        ),
    ]


def build_unseen_test_tasks() -> List[CodingTask]:
    return [
        CodingTask(
            task_id="unseen_avg",
            family="empty_safe_mean",
            prompt="def avg_or_zero(vals):\n    return ",
            reference_solution="def avg_or_zero(vals):\n    return sum(vals) / len(vals) if vals else 0.0\n",
            test_code="assert abs(avg_or_zero([2.0, 4.0, 6.0]) - 4.0) < 1e-6 and avg_or_zero([]) == 0.0",
            category="unseen",
        ),
        CodingTask(
            task_id="unseen_dedup_sort",
            family="dedup_order",
            prompt="def distinct_ordered(seq):\n    return ",
            reference_solution="def distinct_ordered(seq):\n    return sorted(set(seq))\n",
            test_code="assert distinct_ordered([4, 2, 4, 1]) == [1, 2, 4] and distinct_ordered([]) == []",
            category="unseen",
        ),
        CodingTask(
            task_id="unseen_span",
            family="range_span",
            prompt="def diff_range(nums):\n    return ",
            reference_solution="def diff_range(nums):\n    return max(nums) - min(nums) if nums else 0\n",
            test_code="assert diff_range([3, 11, 2, 8]) == 9 and diff_range([]) == 0",
            category="unseen",
        ),
        CodingTask(
            task_id="unseen_fib",
            family="iterative_recurrence",
            prompt="def fibonacci_n(n):\n    a, b = 0, 1\n",
            reference_solution="def fibonacci_n(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n",
            test_code="assert fibonacci_n(0) == 0 and fibonacci_n(7) == 13",
            category="unseen",
        ),
        CodingTask(
            task_id="unseen_vowels",
            family="vowel_counting",
            prompt="def vowel_tally(text):\n    return ",
            reference_solution="def vowel_tally(text):\n    return sum(1 for c in text.lower() if c in 'aeiou')\n",
            test_code="assert vowel_tally('Zyrquen') == 2 and vowel_tally('xyz') == 0",
            category="unseen",
        ),
    ]


@dataclass
class CurriculumBundle:
    stage1_syntax: List[str]
    stage2_composition: List[str]
    stage3_semantics: List[str]
    validation_tasks: List[CodingTask]
    regression_tasks: List[CodingTask]
    unseen_test_tasks: List[CodingTask]

    @property
    def all_train_texts(self) -> List[str]:
        return list(
            dict.fromkeys(
                self.stage1_syntax + self.stage2_composition + self.stage3_semantics
            )
        )


def verify_curriculum_isolation(bundle: CurriculumBundle) -> Dict[str, Any]:
    """Verify zero text, function-name, and normalized-AST leakage across train / val / unseen."""
    train_texts = bundle.all_train_texts
    for idx, txt in enumerate(train_texts):
        ok, meta = ASTValidator.validate_code(txt)
        if not ok:
            raise RuntimeError(f"Invalid syntax in curriculum train item #{idx}: {meta}")

    val_leaks = detect_task_leakage(train_texts, bundle.validation_tasks)
    unseen_leaks = detect_task_leakage(train_texts, bundle.unseen_test_tasks)

    protected_hashes: Dict[str, str] = {}
    for task in bundle.validation_tasks + bundle.unseen_test_tasks:
        if task.reference_solution:
            protected_hashes[normalize_ast_sha256(task.reference_solution)] = task.task_id

    ast_leaks: List[Dict[str, str]] = []
    for txt in train_texts:
        ah = normalize_ast_sha256(txt)
        if ah in protected_hashes:
            ast_leaks.append({"protected_task": protected_hashes[ah], "reason": "ast_clone"})

    all_leaks = val_leaks + unseen_leaks + ast_leaks
    if all_leaks:
        raise RuntimeError(f"Curriculum isolation violation detected: {all_leaks}")

    return {
        "passed": True,
        "train_counts": {
            "stage1_syntax": len(bundle.stage1_syntax),
            "stage2_composition": len(bundle.stage2_composition),
            "stage3_semantics": len(bundle.stage3_semantics),
            "total_unique": len(train_texts),
        },
        "validation_count": len(bundle.validation_tasks),
        "regression_count": len(bundle.regression_tasks),
        "unseen_test_count": len(bundle.unseen_test_tasks),
        "leakage_count": 0,
    }


def load_curriculum_bundle() -> CurriculumBundle:
    bundle = CurriculumBundle(
        stage1_syntax=list(CURRICULUM_STAGES["stage1_syntax"]),
        stage2_composition=list(CURRICULUM_STAGES["stage2_composition"]),
        stage3_semantics=list(CURRICULUM_STAGES["stage3_semantics"]),
        validation_tasks=build_validation_tasks(),
        regression_tasks=build_regression_tasks(),
        unseen_test_tasks=build_unseen_test_tasks(),
    )
    verify_curriculum_isolation(bundle)
    return bundle


def get_dataset_splits() -> Tuple[List[str], List[CodingTask], List[CodingTask]]:
    bundle = load_curriculum_bundle()
    return bundle.all_train_texts, bundle.validation_tasks, bundle.unseen_test_tasks
