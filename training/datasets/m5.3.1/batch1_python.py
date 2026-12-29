"""M5.3.1 Batch 1: 48 new distinct executable Python tasks (+ negative/quarantine audit cases).

Zero overlap with M5.3 baseline tasks. Every repair/diagnosis/regression task is run
against BOTH buggy_code (must fail) and repaired_code (must pass) in isolated subprocesses.
"""
from __future__ import annotations

from typing import Any

# Category 1: Python bug diagnosis and repair (16 new distinct tasks)
BUG_REPAIR_BATCH1: list[dict[str, Any]] = [
    {
        "task_id": "m531_pybug_001",
        "group_id": "b1_pybug_closure_late_bind",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "closures", "scoping"],
        "is_replay_candidate": True,
        "problem": "Fix `make_adders(n)` so returned functions add their own index `0..n-1` instead of all adding `n-1`.",
        "expected_behavior": "`[f(10) for f in make_adders(3)] == [10, 11, 12]`.",
        "diagnosis": "Lambda captures loop variable `i` by reference (late binding); bind via default arg `i=i`.",
        "buggy_code": (
            "def make_adders(n: int):\n"
            "    return [lambda x: x + i for i in range(n)]\n"
        ),
        "repaired_code": (
            "def make_adders(n: int):\n"
            "    return [lambda x, i=i: x + i for i in range(n)]\n"
        ),
        "test_code": (
            "funcs = make_adders(4)\n"
            "assert [f(10) for f in funcs] == [10, 11, 12, 13]\n"
            "assert make_adders(0) == []\n"
        ),
    },
    {
        "task_id": "m531_pybug_002",
        "group_id": "b1_pybug_remove_all_occurrences",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "lists", "iteration"],
        "is_replay_candidate": False,
        "problem": "Fix `strip_value(items, target)` so adjacent matching elements are all removed.",
        "expected_behavior": "Removes every occurrence of `target` while preserving order of remaining elements.",
        "diagnosis": "Mutating a list via `.remove()` while iterating forward skips the next shifted element.",
        "buggy_code": (
            "def strip_value(items: list[int], target: int) -> list[int]:\n"
            "    for x in items:\n"
            "        if x == target:\n"
            "            items.remove(x)\n"
            "    return items\n"
        ),
        "repaired_code": (
            "def strip_value(items: list[int], target: int) -> list[int]:\n"
            "    return [x for x in items if x != target]\n"
        ),
        "test_code": (
            "assert strip_value([1, 2, 2, 3, 2, 4], 2) == [1, 3, 4]\n"
            "assert strip_value([5, 5, 5], 5) == []\n"
            "assert strip_value([], 1) == []\n"
        ),
    },
    {
        "task_id": "m531_pybug_003",
        "group_id": "b1_pybug_dict_merge_precedence",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "dicts", "config"],
        "is_replay_candidate": False,
        "problem": "Fix `apply_overrides(defaults, overrides)` so overrides win without mutating `defaults`.",
        "expected_behavior": "Returns a new dict where keys in `overrides` take precedence over `defaults`.",
        "diagnosis": "Wrong merge order `{**overrides, **defaults}` lets defaults overwrite user overrides.",
        "buggy_code": (
            "def apply_overrides(defaults: dict, overrides: dict) -> dict:\n"
            "    return {**overrides, **defaults}\n"
        ),
        "repaired_code": (
            "def apply_overrides(defaults: dict, overrides: dict) -> dict:\n"
            "    return {**defaults, **overrides}\n"
        ),
        "test_code": (
            "d = {'timeout': 30, 'retries': 3}\n"
            "o = {'timeout': 60}\n"
            "assert apply_overrides(d, o) == {'timeout': 60, 'retries': 3}\n"
            "assert d['timeout'] == 30\n"
        ),
    },
    {
        "task_id": "m531_pybug_004",
        "group_id": "b1_pybug_leap_year_century",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "calendar", "logic"],
        "is_replay_candidate": False,
        "problem": "Fix `is_leap_year(year)` so century years like 1900 return False while 2000 returns True.",
        "expected_behavior": "Implements full Gregorian leap year rule.",
        "diagnosis": "Checking only `year % 4 == 0` misses the 100/400 century exceptions.",
        "buggy_code": (
            "def is_leap_year(year: int) -> bool:\n"
            "    return year % 4 == 0\n"
        ),
        "repaired_code": (
            "def is_leap_year(year: int) -> bool:\n"
            "    return (year % 4 == 0 and year % 100 != 0) or (year % 400 == 0)\n"
        ),
        "test_code": (
            "assert is_leap_year(2024) is True\n"
            "assert is_leap_year(1900) is False\n"
            "assert is_leap_year(2000) is True\n"
            "assert is_leap_year(2023) is False\n"
        ),
    },
    {
        "task_id": "m531_pybug_005",
        "group_id": "b1_pybug_negative_modulo_wrap",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "arrays", "rotation"],
        "is_replay_candidate": False,
        "problem": "Fix `rotate_right(items, k)` so `k > len(items)` and empty lists work properly.",
        "expected_behavior": "Rotates list right by `k % len(items)`; returns `[]` on empty list.",
        "diagnosis": "Without modulo `k % len(items)`, slicing breaks when `k` exceeds list length or list is empty.",
        "buggy_code": (
            "def rotate_right(items: list[int], k: int) -> list[int]:\n"
            "    return items[-k:] + items[:-k]\n"
        ),
        "repaired_code": (
            "def rotate_right(items: list[int], k: int) -> list[int]:\n"
            "    if not items:\n"
            "        return []\n"
            "    shift = k % len(items)\n"
            "    if shift == 0:\n"
            "        return list(items)\n"
            "    return items[-shift:] + items[:-shift]\n"
        ),
        "test_code": (
            "assert rotate_right([1, 2, 3, 4], 6) == [3, 4, 1, 2]\n"
            "assert rotate_right([1, 2, 3], 3) == [1, 2, 3]\n"
            "assert rotate_right([], 5) == []\n"
        ),
    },
    {
        "task_id": "m531_pybug_006",
        "group_id": "b1_pybug_string_truthy_bool",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "parsing", "env"],
        "is_replay_candidate": True,
        "problem": "Fix `parse_bool_flag(raw)` so `'false'`, `'0'`, and `'no'` return False instead of True.",
        "expected_behavior": "Parses `'true'/'1'/'yes'/'on'` as True and `'false'/'0'/'no'/'off'/''` as False; raises ValueError otherwise.",
        "diagnosis": "`bool('false')` returns True in Python because any non-empty string is truthy.",
        "buggy_code": (
            "def parse_bool_flag(raw: str) -> bool:\n"
            "    return bool(raw.strip())\n"
        ),
        "repaired_code": (
            "def parse_bool_flag(raw: str) -> bool:\n"
            "    val = raw.strip().lower()\n"
            "    if val in ('1', 'true', 'yes', 'on'):\n"
            "        return True\n"
            "    if val in ('', '0', 'false', 'no', 'off'):\n"
            "        return False\n"
            "    raise ValueError(f'invalid bool flag: {raw}')\n"
        ),
        "test_code": (
            "assert parse_bool_flag('true') is True\n"
            "assert parse_bool_flag('false') is False\n"
            "assert parse_bool_flag(' 0 ') is False\n"
            "try:\n"
            "    parse_bool_flag('maybe')\n"
            "    raise AssertionError('expected ValueError')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
    {
        "task_id": "m531_pybug_007",
        "group_id": "b1_pybug_heap_topk_order",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "sorting", "topk"],
        "is_replay_candidate": False,
        "problem": "Fix `top_k_desc(nums, k)` so it returns the `k` largest values descending, or `[]` if `k <= 0`.",
        "expected_behavior": "Returns up to `k` largest elements in descending order without mutating input.",
        "diagnosis": "Slicing `sorted(nums)[-k:]` returns ascending order and returns the full list when `k == 0`.",
        "buggy_code": (
            "def top_k_desc(nums: list[int], k: int) -> list[int]:\n"
            "    return sorted(nums)[-k:]\n"
        ),
        "repaired_code": (
            "def top_k_desc(nums: list[int], k: int) -> list[int]:\n"
            "    if k <= 0:\n"
            "        return []\n"
            "    return sorted(nums, reverse=True)[:k]\n"
        ),
        "test_code": (
            "assert top_k_desc([3, 1, 9, 4], 2) == [9, 4]\n"
            "assert top_k_desc([3, 1, 9], 0) == []\n"
            "assert top_k_desc([5], 3) == [5]\n"
        ),
    },
    {
        "task_id": "m531_pybug_008",
        "group_id": "b1_pybug_is_none_vs_zero",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "falsy", "defaults"],
        "is_replay_candidate": False,
        "problem": "Fix `pick_limit(configured, fallback)` so explicit `0` is preserved instead of replaced by `fallback`.",
        "expected_behavior": "Returns `fallback` only when `configured is None`.",
        "diagnosis": "`configured or fallback` treats valid `0` as falsy and replaces it.",
        "buggy_code": (
            "def pick_limit(configured: int | None, fallback: int) -> int:\n"
            "    return configured or fallback\n"
        ),
        "repaired_code": (
            "def pick_limit(configured: int | None, fallback: int) -> int:\n"
            "    return fallback if configured is None else configured\n"
        ),
        "test_code": (
            "assert pick_limit(0, 100) == 0\n"
            "assert pick_limit(None, 100) == 100\n"
            "assert pick_limit(25, 100) == 25\n"
        ),
    },
    {
        "task_id": "m531_pybug_009",
        "group_id": "b1_pybug_ip_octet_leading_zero",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "validation", "network"],
        "is_replay_candidate": False,
        "problem": "Fix `is_ipv4(addr)` so octets like `01`, `256`, or negative values are rejected.",
        "expected_behavior": "Accepts only canonical dotted-quad IPv4 addresses without leading zeros.",
        "diagnosis": "`int(p)` accepts negative signs, whitespace, and leading zeros like `'01'`.",
        "buggy_code": (
            "def is_ipv4(addr: str) -> bool:\n"
            "    parts = addr.split('.')\n"
            "    return len(parts) == 4 and all(0 <= int(p) <= 255 for p in parts if p.lstrip('-').isdigit())\n"
        ),
        "repaired_code": (
            "def is_ipv4(addr: str) -> bool:\n"
            "    parts = addr.split('.')\n"
            "    if len(parts) != 4:\n"
            "        return False\n"
            "    for p in parts:\n"
            "        if not p.isdigit() or (len(p) > 1 and p[0] == '0'):\n"
            "            return False\n"
            "        if not (0 <= int(p) <= 255):\n"
            "            return False\n"
            "    return True\n"
        ),
        "test_code": (
            "assert is_ipv4('127.0.0.1') is True\n"
            "assert is_ipv4('0.0.0.0') is True\n"
            "assert is_ipv4('127.01.0.1') is False\n"
            "assert is_ipv4('256.0.0.1') is False\n"
            "assert is_ipv4('1.2.3') is False\n"
        ),
    },
    {
        "task_id": "m531_pybug_010",
        "group_id": "b1_pybug_tuple_single_comma",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "tuples", "syntax_semantics"],
        "is_replay_candidate": False,
        "problem": "Fix `wrap_singleton(item)` so it always returns a 1-element tuple.",
        "expected_behavior": "`isinstance(wrap_singleton('abc'), tuple)` and `len(...) == 1`.",
        "diagnosis": "`(item)` is just grouping parentheses, not a tuple; requires trailing comma `(item,)`.",
        "buggy_code": (
            "def wrap_singleton(item):\n"
            "    return (item)\n"
        ),
        "repaired_code": (
            "def wrap_singleton(item):\n"
            "    return (item,)\n"
        ),
        "test_code": (
            "res = wrap_singleton('abc')\n"
            "assert isinstance(res, tuple)\n"
            "assert res == ('abc',)\n"
            "assert wrap_singleton(5) == (5,)\n"
        ),
    },
    {
        "task_id": "m531_pybug_011",
        "group_id": "b1_pybug_counter_tie_break",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "counting", "determinism"],
        "is_replay_candidate": False,
        "problem": "Fix `most_frequent(words)` so ties break lexicographically smallest word first.",
        "expected_behavior": "Returns the highest-frequency word (smallest alphabetically on ties), or None if empty.",
        "diagnosis": "`Counter.most_common(1)` breaks ties by insertion order instead of alphabetical order.",
        "buggy_code": (
            "from collections import Counter\n"
            "def most_frequent(words: list[str]) -> str | None:\n"
            "    if not words:\n"
            "        return None\n"
            "    return Counter(words).most_common(1)[0][0]\n"
        ),
        "repaired_code": (
            "from collections import Counter\n"
            "def most_frequent(words: list[str]) -> str | None:\n"
            "    if not words:\n"
            "        return None\n"
            "    counts = Counter(words)\n"
            "    return min(counts.keys(), key=lambda w: (-counts[w], w))\n"
        ),
        "test_code": (
            "assert most_frequent(['pear', 'apple', 'pear', 'apple']) == 'apple'\n"
            "assert most_frequent(['b', 'b', 'a']) == 'b'\n"
            "assert most_frequent([]) is None\n"
        ),
    },
    {
        "task_id": "m531_pybug_012",
        "group_id": "b1_pybug_safe_int_round",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "numbers", "rounding"],
        "is_replay_candidate": False,
        "problem": "Fix `round_half_up_cents(amount)` using `Decimal` so `1.005` rounds to `1.01`.",
        "expected_behavior": "Uses decimal ROUND_HALF_UP to 2 decimal places returning float.",
        "diagnosis": "Binary float `round(1.005, 2)` yields `1.0` due to representation error and banker's rounding.",
        "buggy_code": (
            "def round_half_up_cents(amount: str) -> float:\n"
            "    return round(float(amount), 2)\n"
        ),
        "repaired_code": (
            "from decimal import Decimal, ROUND_HALF_UP\n"
            "def round_half_up_cents(amount: str) -> float:\n"
            "    return float(Decimal(amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))\n"
        ),
        "test_code": (
            "assert round_half_up_cents('1.005') == 1.01\n"
            "assert round_half_up_cents('2.344') == 2.34\n"
            "assert round_half_up_cents('0') == 0.0\n"
        ),
    },
    {
        "task_id": "m531_pybug_013",
        "group_id": "b1_pybug_url_join_double_slash",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "urls", "strings"],
        "is_replay_candidate": False,
        "problem": "Fix `join_api_url(base, path)` so there is always exactly one `/` between base and path.",
        "expected_behavior": "Produces clean URL without `//` or missing `/` between host and endpoint.",
        "diagnosis": "String concatenation fails when both sides have or lack slashes.",
        "buggy_code": (
            "def join_api_url(base: str, path: str) -> str:\n"
            "    return base + '/' + path\n"
        ),
        "repaired_code": (
            "def join_api_url(base: str, path: str) -> str:\n"
            "    return f\"{base.rstrip('/')}/{path.lstrip('/')}\"\n"
        ),
        "test_code": (
            "assert join_api_url('https://example.com/', '/api/v1') == 'https://example.com/api/v1'\n"
            "assert join_api_url('https://example.com', 'health') == 'https://example.com/health'\n"
        ),
    },
    {
        "task_id": "m531_pybug_014",
        "group_id": "b1_pybug_unique_preserve_order",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "sets", "ordering"],
        "is_replay_candidate": False,
        "problem": "Fix `dedupe_steps(steps)` so step ordering is preserved instead of scrambled by `set()`.",
        "expected_behavior": "Removes duplicates while preserving first occurrence order.",
        "diagnosis": "`list(set(steps))` destroys deterministic step order.",
        "buggy_code": (
            "def dedupe_steps(steps: list[str]) -> list[str]:\n"
            "    return list(set(steps))\n"
        ),
        "repaired_code": (
            "def dedupe_steps(steps: list[str]) -> list[str]:\n"
            "    return list(dict.fromkeys(steps))\n"
        ),
        "test_code": (
            "assert dedupe_steps(['lint', 'build', 'lint', 'test', 'build']) == ['lint', 'build', 'test']\n"
            "assert dedupe_steps([]) == []\n"
        ),
    },
    {
        "task_id": "m531_pybug_015",
        "group_id": "b1_pybug_chunk_list_step",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "batching", "validation"],
        "is_replay_candidate": False,
        "problem": "Fix `batches(items, size)` so invalid `size <= 0` raises ValueError instead of crashing with obscure range error or returning empty.",
        "expected_behavior": "Splits `items` into contiguous sublists of up to `size`; raises ValueError if `size <= 0`.",
        "diagnosis": "Returning `[]` silently on `size <= 0` hides misconfigured batch sizes.",
        "buggy_code": (
            "def batches(items: list[int], size: int) -> list[list[int]]:\n"
            "    if size <= 0:\n"
            "        return []\n"
            "    return [items[i:i + size] for i in range(0, len(items), size)]\n"
        ),
        "repaired_code": (
            "def batches(items: list[int], size: int) -> list[list[int]]:\n"
            "    if size <= 0:\n"
            "        raise ValueError('batch size must be positive')\n"
            "    return [items[i:i + size] for i in range(0, len(items), size)]\n"
        ),
        "test_code": (
            "assert batches([1, 2, 3, 4, 5], 2) == [[1, 2], [3, 4], [5]]\n"
            "assert batches([], 3) == []\n"
            "try:\n"
            "    batches([1, 2], 0)\n"
            "    raise AssertionError('expected ValueError')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
    {
        "task_id": "m531_pybug_016",
        "group_id": "b1_pybug_env_line_equals_in_val",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["bug_repair", "env", "parsing"],
        "is_replay_candidate": True,
        "problem": "Fix `parse_env_line(line)` so values containing `=` (like base64 tokens or query strings) are preserved.",
        "expected_behavior": "Splits only on the first `=`, strips key/value outer whitespace.",
        "diagnosis": "`line.split('=')` raises ValueError when the value itself contains `=`.",
        "buggy_code": (
            "def parse_env_line(line: str) -> tuple[str, str]:\n"
            "    k, v = line.split('=')\n"
            "    return (k.strip(), v.strip())\n"
        ),
        "repaired_code": (
            "def parse_env_line(line: str) -> tuple[str, str]:\n"
            "    if '=' not in line:\n"
            "        raise ValueError('missing equals')\n"
            "    k, v = line.split('=', 1)\n"
            "    return (k.strip(), v.strip())\n"
        ),
        "test_code": (
            "assert parse_env_line('URL=https://x.test?a=1&b=2') == ('URL', 'https://x.test?a=1&b=2')\n"
            "assert parse_env_line('KEY = val==') == ('KEY', 'val==')\n"
        ),
    },
]

# Category 2: Python function implementation (14 new distinct tasks)
CODE_GEN_BATCH1: list[dict[str, Any]] = [
    {
        "task_id": "m531_pygen_001",
        "group_id": "b1_pygen_flatten_nested",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "recursion", "lists"],
        "is_replay_candidate": False,
        "problem": "Implement `flatten_ints(nested)` flattening arbitrarily nested lists/tuples of ints in order.",
        "expected_behavior": "Preserves order across arbitrary nesting depth; returns `[]` for empty input.",
        "target_code": (
            "def flatten_ints(nested) -> list[int]:\n"
            "    out: list[int] = []\n"
            "    for item in nested:\n"
            "        if isinstance(item, (list, tuple)):\n"
            "            out.extend(flatten_ints(item))\n"
            "        else:\n"
            "            out.append(item)\n"
            "    return out\n"
        ),
        "test_code": (
            "assert flatten_ints([1, [2, (3, 4)], [], [[5]]]) == [1, 2, 3, 4, 5]\n"
            "assert flatten_ints([]) == []\n"
        ),
    },
    {
        "task_id": "m531_pygen_002",
        "group_id": "b1_pygen_group_by_key",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "grouping", "dicts"],
        "is_replay_candidate": False,
        "problem": "Implement `group_records(records, key)` returning dict mapping field value -> list of matching records.",
        "expected_behavior": "Preserves input order within each group and skips records missing `key`.",
        "target_code": (
            "def group_records(records: list[dict], key: str) -> dict[object, list[dict]]:\n"
            "    grouped: dict[object, list[dict]] = {}\n"
            "    for rec in records:\n"
            "        if key in rec:\n"
            "            grouped.setdefault(rec[key], []).append(rec)\n"
            "    return grouped\n"
        ),
        "test_code": (
            "rows = [{'t': 'a', 'v': 1}, {'t': 'b', 'v': 2}, {'t': 'a', 'v': 3}, {'v': 4}]\n"
            "res = group_records(rows, 't')\n"
            "assert res == {'a': [{'t': 'a', 'v': 1}, {'t': 'a', 'v': 3}], 'b': [{'t': 'b', 'v': 2}]}\n"
        ),
    },
    {
        "task_id": "m531_pygen_003",
        "group_id": "b1_pygen_levenshtein_dist",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "dp", "strings"],
        "is_replay_candidate": True,
        "problem": "Implement `edit_distance(a, b)` computing Levenshtein edit distance in O(min(m,n)) space.",
        "expected_behavior": "Exact single-char insert/delete/substitute distance between two strings.",
        "target_code": (
            "def edit_distance(a: str, b: str) -> int:\n"
            "    if len(a) < len(b):\n"
            "        a, b = b, a\n"
            "    prev = list(range(len(b) + 1))\n"
            "    for i, ca in enumerate(a, start=1):\n"
            "        cur = [i]\n"
            "        for j, cb in enumerate(b, start=1):\n"
            "            cost = 0 if ca == cb else 1\n"
            "            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost))\n"
            "        prev = cur\n"
            "    return prev[-1]\n"
        ),
        "test_code": (
            "assert edit_distance('kitten', 'sitting') == 3\n"
            "assert edit_distance('', 'abc') == 3\n"
            "assert edit_distance('same', 'same') == 0\n"
        ),
    },
    {
        "task_id": "m531_pygen_004",
        "group_id": "b1_pygen_slugify_ascii",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "strings", "identifiers"],
        "is_replay_candidate": False,
        "problem": "Implement `slugify(text)` converting text into lowercase hyphen-separated alphanumeric slug.",
        "expected_behavior": "Collapses repeated separators and trims leading/trailing hyphens.",
        "target_code": (
            "import re\n"
            "def slugify(text: str) -> str:\n"
            "    lowered = text.strip().lower()\n"
            "    return re.sub(r'[^a-z0-9]+', '-', lowered).strip('-')\n"
        ),
        "test_code": (
            "assert slugify('  Hello, World! v2.0 ') == 'hello-world-v2-0'\n"
            "assert slugify('___') == ''\n"
        ),
    },
    {
        "task_id": "m531_pygen_005",
        "group_id": "b1_pygen_percentile_nearest",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "stats", "latency"],
        "is_replay_candidate": False,
        "problem": "Implement `nearest_rank_percentile(samples, p)` for `0 <= p <= 100`; raise ValueError on empty input.",
        "expected_behavior": "Returns nearest-rank value from sorted samples.",
        "target_code": (
            "import math\n"
            "def nearest_rank_percentile(samples: list[float], p: float) -> float:\n"
            "    if not samples:\n"
            "        raise ValueError('empty samples')\n"
            "    if not (0.0 <= p <= 100.0):\n"
            "        raise ValueError('p must be within [0, 100]')\n"
            "    ordered = sorted(samples)\n"
            "    if p == 0.0:\n"
            "        return ordered[0]\n"
            "    idx = max(0, min(len(ordered) - 1, math.ceil((p / 100.0) * len(ordered)) - 1))\n"
            "    return ordered[idx]\n"
        ),
        "test_code": (
            "assert nearest_rank_percentile([10, 20, 30, 40, 50], 50) == 30\n"
            "assert nearest_rank_percentile([5, 1, 9], 100) == 9\n"
            "assert nearest_rank_percentile([5, 1, 9], 0) == 1\n"
        ),
    },
    {
        "task_id": "m531_pygen_006",
        "group_id": "b1_pygen_sha256_manifest_diff",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "integrity", "diff"],
        "is_replay_candidate": True,
        "problem": "Implement `diff_hash_maps(old, new)` returning sorted `added`, `removed`, `changed` keys.",
        "expected_behavior": "Detects all file hash changes accurately between two manifests.",
        "target_code": (
            "def diff_hash_maps(old: dict[str, str], new: dict[str, str]) -> dict[str, list[str]]:\n"
            "    old_keys, new_keys = set(old.keys()), set(new.keys())\n"
            "    return {\n"
            "        'added': sorted(new_keys - old_keys),\n"
            "        'removed': sorted(old_keys - new_keys),\n"
            "        'changed': sorted(k for k in (old_keys & new_keys) if old[k] != new[k]),\n"
            "    }\n"
        ),
        "test_code": (
            "res = diff_hash_maps({'a': '1', 'b': '2'}, {'b': '9', 'c': '3'})\n"
            "assert res == {'added': ['c'], 'removed': ['a'], 'changed': ['b']}\n"
        ),
    },
    {
        "task_id": "m531_pygen_007",
        "group_id": "b1_pygen_interval_total_covered",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "intervals", "sweep"],
        "is_replay_candidate": False,
        "problem": "Implement `total_covered_length(intervals)` returning total length covered without double-counting overlaps.",
        "expected_behavior": "Handles empty list, unsorted input, nested and touching intervals.",
        "target_code": (
            "def total_covered_length(intervals: list[tuple[int, int]]) -> int:\n"
            "    valid = sorted((a, b) for a, b in intervals if b > a)\n"
            "    if not valid:\n"
            "        return 0\n"
            "    cur_s, cur_e = valid[0]\n"
            "    total = 0\n"
            "    for s, e in valid[1:]:\n"
            "        if s <= cur_e:\n"
            "            cur_e = max(cur_e, e)\n"
            "        else:\n"
            "            total += cur_e - cur_s\n"
            "            cur_s, cur_e = s, e\n"
            "    return total + (cur_e - cur_s)\n"
        ),
        "test_code": (
            "assert total_covered_length([(1, 4), (2, 6), (8, 10)]) == 7\n"
            "assert total_covered_length([(5, 5), (3, 1)]) == 0\n"
            "assert total_covered_length([]) == 0\n"
        ),
    },
    {
        "task_id": "m531_pygen_008",
        "group_id": "b1_pygen_deep_merge_dicts",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "dicts", "recursion"],
        "is_replay_candidate": False,
        "problem": "Implement `deep_merge(base, patch)` recursively merging nested dicts without mutating inputs.",
        "expected_behavior": "Dict values merge recursively; non-dict values in `patch` replace `base`.",
        "target_code": (
            "import copy\n"
            "def deep_merge(base: dict, patch: dict) -> dict:\n"
            "    out = copy.deepcopy(base)\n"
            "    for k, v in patch.items():\n"
            "        if isinstance(v, dict) and isinstance(out.get(k), dict):\n"
            "            out[k] = deep_merge(out[k], v)\n"
            "        else:\n"
            "            out[k] = copy.deepcopy(v)\n"
            "    return out\n"
        ),
        "test_code": (
            "b = {'a': {'x': 1, 'y': 2}, 'z': 3}\n"
            "p = {'a': {'y': 9}, 'w': 4}\n"
            "assert deep_merge(b, p) == {'a': {'x': 1, 'y': 9}, 'z': 3, 'w': 4}\n"
            "assert b['a']['y'] == 2\n"
        ),
    },
    {
        "task_id": "m531_pygen_009",
        "group_id": "b1_pygen_mask_email_log",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "privacy", "logging"],
        "is_replay_candidate": False,
        "problem": "Implement `mask_email(email)` keeping first char and domain visible (e.g. `a***@example.com`).",
        "expected_behavior": "Returns masked form for valid email strings; returns `'***'` if malformed.",
        "target_code": (
            "def mask_email(email: str) -> str:\n"
            "    s = email.strip()\n"
            "    if '@' not in s:\n"
            "        return '***'\n"
            "    local, domain = s.split('@', 1)\n"
            "    if not local or not domain:\n"
            "        return '***'\n"
            "    return f'{local[0]}***@{domain}'\n"
        ),
        "test_code": (
            "assert mask_email('alice@example.com') == 'a***@example.com'\n"
            "assert mask_email('x@y.co') == 'x***@y.co'\n"
            "assert mask_email('invalid') == '***'\n"
        ),
    },
    {
        "task_id": "m531_pygen_010",
        "group_id": "b1_pygen_matrix_transpose",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "matrix", "validation"],
        "is_replay_candidate": False,
        "problem": "Implement `transpose(matrix)` validating rectangular shape and returning transposed rows.",
        "expected_behavior": "Returns `[]` on empty matrix; raises ValueError on ragged rows.",
        "target_code": (
            "def transpose(matrix: list[list[int]]) -> list[list[int]]:\n"
            "    if not matrix:\n"
            "        return []\n"
            "    width = len(matrix[0])\n"
            "    if any(len(row) != width for row in matrix):\n"
            "        raise ValueError('ragged matrix')\n"
            "    return [[row[c] for row in matrix] for c in range(width)]\n"
        ),
        "test_code": (
            "assert transpose([[1, 2, 3], [4, 5, 6]]) == [[1, 4], [2, 5], [3, 6]]\n"
            "assert transpose([]) == []\n"
            "try:\n"
            "    transpose([[1, 2], [3]])\n"
            "    raise AssertionError('expected ValueError')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
    {
        "task_id": "m531_pygen_011",
        "group_id": "b1_pygen_cosine_lr_scalar",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "math", "schedules"],
        "is_replay_candidate": True,
        "problem": "Implement `linear_warmup_value(step, warmup_steps, peak)` clamping to `[0, peak]`.",
        "expected_behavior": "Ramps linearly from `peak / warmup_steps` up to `peak` when `step >= warmup_steps`.",
        "target_code": (
            "def linear_warmup_value(step: int, warmup_steps: int, peak: float) -> float:\n"
            "    if step < 0:\n"
            "        return 0.0\n"
            "    if warmup_steps <= 0 or step >= warmup_steps:\n"
            "        return float(peak)\n"
            "    return float(peak) * (float(step) / float(warmup_steps))\n"
        ),
        "test_code": (
            "assert linear_warmup_value(0, 10, 1.0) == 0.0\n"
            "assert linear_warmup_value(5, 10, 1.0) == 0.5\n"
            "assert linear_warmup_value(12, 10, 1.0) == 1.0\n"
            "assert linear_warmup_value(0, 0, 2.0) == 2.0\n"
        ),
    },
    {
        "task_id": "m531_pygen_012",
        "group_id": "b1_pygen_glob_match_ext",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "files", "filtering"],
        "is_replay_candidate": False,
        "problem": "Implement `filter_by_extensions(paths, exts)` matching extensions case-insensitively with leading dot normalization.",
        "expected_behavior": "Returns matching paths preserving original order.",
        "target_code": (
            "from pathlib import PurePosixPath\n"
            "def filter_by_extensions(paths: list[str], exts: list[str]) -> list[str]:\n"
            "    norm = {e.lower() if e.startswith('.') else '.' + e.lower() for e in exts}\n"
            "    return [p for p in paths if PurePosixPath(p).suffix.lower() in norm]\n"
        ),
        "test_code": (
            "res = filter_by_extensions(['a.PY', 'b.ts', 'c.md', 'd.py'], ['py', '.md'])\n"
            "assert res == ['a.PY', 'c.md', 'd.py']\n"
        ),
    },
    {
        "task_id": "m531_pygen_013",
        "group_id": "b1_pygen_word_jaccard",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "similarity", "nlp"],
        "is_replay_candidate": False,
        "problem": "Implement `word_jaccard(a, b)` returning lowercase word-set Jaccard similarity rounded to 4 decimals.",
        "expected_behavior": "Returns `0.0` if either string has no alphanumeric word tokens.",
        "target_code": (
            "import re\n"
            "def word_jaccard(a: str, b: str) -> float:\n"
            "    ta = set(re.findall(r'[a-z0-9_]+', a.lower()))\n"
            "    tb = set(re.findall(r'[a-z0-9_]+', b.lower()))\n"
            "    if not ta or not tb:\n"
            "        return 0.0\n"
            "    return round(len(ta & tb) / len(ta | tb), 4)\n"
        ),
        "test_code": (
            "assert word_jaccard('fix bug A', 'fix bug B') == 0.5\n"
            "assert word_jaccard('same text', 'SAME TEXT!') == 1.0\n"
            "assert word_jaccard('', 'hello') == 0.0\n"
        ),
    },
    {
        "task_id": "m531_pygen_014",
        "group_id": "b1_pygen_duration_fmt",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite_m531",
        "tags": ["code_gen", "formatting", "time"],
        "is_replay_candidate": False,
        "problem": "Implement `format_duration(seconds)` formatting non-negative integer seconds as `Hh Mm Ss` omitting zero leading units.",
        "expected_behavior": "0 -> `'0s'`, 65 -> `'1m 5s'`, 3661 -> `'1h 1m 1s'`; raises ValueError if negative.",
        "target_code": (
            "def format_duration(seconds: int) -> str:\n"
            "    if seconds < 0:\n"
            "        raise ValueError('seconds must be non-negative')\n"
            "    if seconds == 0:\n"
            "        return '0s'\n"
            "    h, rem = divmod(seconds, 3600)\n"
            "    m, s = divmod(rem, 60)\n"
            "    parts = []\n"
            "    if h:\n"
            "        parts.append(f'{h}h')\n"
            "    if m:\n"
            "        parts.append(f'{m}m')\n"
            "    if s:\n"
            "        parts.append(f'{s}s')\n"
            "    return ' '.join(parts)\n"
        ),
        "test_code": (
            "assert format_duration(0) == '0s'\n"
            "assert format_duration(65) == '1m 5s'\n"
            "assert format_duration(3661) == '1h 1m 1s'\n"
            "assert format_duration(3600) == '1h'\n"
        ),
    },
]

# Category 4: Unit-test failure diagnosis (10 new distinct tasks)
TEST_DIAGNOSIS_BATCH1: list[dict[str, Any]] = [
    {
        "task_id": "m531_pydiag_001",
        "group_id": "b1_pydiag_index_error_pop",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["test_diagnosis", "index_error"],
        "is_replay_candidate": False,
        "problem": "Diagnose IndexError in `pop_last_or_none(stack)` when stack is empty.",
        "expected_behavior": "Pops and returns last element, or returns None on empty list.",
        "diagnosis": "Calling `stack.pop()` without emptiness check raises IndexError.",
        "buggy_code": "def pop_last_or_none(stack: list):\n    return stack.pop()\n",
        "repaired_code": "def pop_last_or_none(stack: list):\n    return stack.pop() if stack else None\n",
        "test_code": "assert pop_last_or_none([1, 2]) == 2\nassert pop_last_or_none([]) is None\n",
    },
    {
        "task_id": "m531_pydiag_002",
        "group_id": "b1_pydiag_zero_step_range",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["test_diagnosis", "value_error", "range"],
        "is_replay_candidate": False,
        "problem": "Diagnose ValueError in `even_numbers(limit)` returning `[0, 2, 4, ...]` up to `limit` inclusive.",
        "expected_behavior": "Returns even integers in `[0, limit]`; returns `[]` if `limit < 0`.",
        "diagnosis": "Third argument to `range()` was `0` (step) instead of `2`, raising ValueError.",
        "buggy_code": "def even_numbers(limit: int) -> list[int]:\n    return list(range(0, limit + 1, 0))\n",
        "repaired_code": "def even_numbers(limit: int) -> list[int]:\n    if limit < 0:\n        return []\n    return list(range(0, limit + 1, 2))\n",
        "test_code": "assert even_numbers(6) == [0, 2, 4, 6]\nassert even_numbers(-1) == []\n",
    },
    {
        "task_id": "m531_pydiag_003",
        "group_id": "b1_pydiag_unpack_too_many",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["test_diagnosis", "value_error", "unpacking"],
        "is_replay_candidate": False,
        "problem": "Diagnose ValueError in `split_first_rest(items)` when input has more than 2 elements.",
        "expected_behavior": "Returns `(first, rest_list)` or `(None, [])` when empty.",
        "diagnosis": "Unpacking `a, b = items` requires exact length 2; use starred `first, *rest = items`.",
        "buggy_code": "def split_first_rest(items: list[int]):\n    a, b = items\n    return (a, [b])\n",
        "repaired_code": "def split_first_rest(items: list[int]):\n    if not items:\n        return (None, [])\n    first, *rest = items\n    return (first, rest)\n",
        "test_code": "assert split_first_rest([1, 2, 3, 4]) == (1, [2, 3, 4])\nassert split_first_rest([9]) == (9, [])\nassert split_first_rest([]) == (None, [])\n",
    },
    {
        "task_id": "m531_pydiag_004",
        "group_id": "b1_pydiag_json_decode_none",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["test_diagnosis", "json", "error_handling"],
        "is_replay_candidate": False,
        "problem": "Diagnose JSONDecodeError in `safe_load_json(text)` when input is malformed or blank.",
        "expected_behavior": "Returns parsed object or `None` on invalid/empty JSON strings.",
        "diagnosis": "`json.loads()` raises JSONDecodeError on corrupt text without try/except handling.",
        "buggy_code": "import json\ndef safe_load_json(text: str):\n    return json.loads(text)\n",
        "repaired_code": (
            "import json\n"
            "def safe_load_json(text: str):\n"
            "    try:\n"
            "        return json.loads(text)\n"
            "    except (ValueError, TypeError):\n"
            "        return None\n"
        ),
        "test_code": "assert safe_load_json('{\"ok\": true}') == {'ok': True}\nassert safe_load_json('{bad') is None\nassert safe_load_json('') is None\n",
    },
    {
        "task_id": "m531_pydiag_005",
        "group_id": "b1_pydiag_encode_bytes_hash",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["test_diagnosis", "type_error", "hashlib"],
        "is_replay_candidate": True,
        "problem": "Diagnose TypeError in `digest_text(text)` when hashing a Python `str`.",
        "expected_behavior": "Returns lowercase hex SHA-256 digest of UTF-8 encoded text.",
        "diagnosis": "`hashlib.sha256()` requires `bytes`, not `str`; encode as UTF-8 first.",
        "buggy_code": "import hashlib\ndef digest_text(text: str) -> str:\n    return hashlib.sha256(text).hexdigest()\n",
        "repaired_code": "import hashlib\ndef digest_text(text: str) -> str:\n    return hashlib.sha256(text.encode('utf-8')).hexdigest()\n",
        "test_code": "import hashlib\nassert digest_text('hello') == hashlib.sha256(b'hello').hexdigest()\n",
    },
    {
        "task_id": "m531_pydiag_006",
        "group_id": "b1_pydiag_sort_none_key",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["test_diagnosis", "type_error", "sorting"],
        "is_replay_candidate": False,
        "problem": "Diagnose TypeError in `sort_with_none_last(nums)` when list contains `None`.",
        "expected_behavior": "Sorts integers ascending with all `None` values placed at the end.",
        "diagnosis": "Python 3 cannot compare `int` and `NoneType` directly during sorting.",
        "buggy_code": "def sort_with_none_last(nums: list[int | None]) -> list[int | None]:\n    return sorted(nums)\n",
        "repaired_code": (
            "def sort_with_none_last(nums: list[int | None]) -> list[int | None]:\n"
            "    return sorted(nums, key=lambda x: (x is None, 0 if x is None else x))\n"
        ),
        "test_code": "assert sort_with_none_last([3, None, 1, None, 2]) == [1, 2, 3, None, None]\n",
    },
    {
        "task_id": "m531_pydiag_007",
        "group_id": "b1_pydiag_lstrip_prefix",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["test_diagnosis", "strings", "prefix"],
        "is_replay_candidate": False,
        "problem": "Diagnose why `strip_test_prefix('test_task_table')` removes extra characters after `test_`.",
        "expected_behavior": "Removes only exact leading `'test_'` prefix once.",
        "diagnosis": "`lstrip('test_')` strips any leading char in `{'t','e','s','_'}` rather than the literal prefix.",
        "buggy_code": "def strip_test_prefix(name: str) -> str:\n    return name.lstrip('test_')\n",
        "repaired_code": "def strip_test_prefix(name: str) -> str:\n    return name.removeprefix('test_')\n",
        "test_code": "assert strip_test_prefix('test_task_table') == 'task_table'\nassert strip_test_prefix('test_set_a') == 'set_a'\n",
    },
    {
        "task_id": "m531_pydiag_008",
        "group_id": "b1_pydiag_dict_unhashable_key",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["test_diagnosis", "type_error", "caching"],
        "is_replay_candidate": False,
        "problem": "Diagnose TypeError in `count_rows(rows)` when counting frequency of lists.",
        "expected_behavior": "Returns dict mapping tuple representation -> count.",
        "diagnosis": "Python `list` objects are unhashable and cannot be used directly as dict keys.",
        "buggy_code": (
            "def count_rows(rows: list[list[int]]) -> dict:\n"
            "    counts = {}\n"
            "    for r in rows:\n"
            "        counts[r] = counts.get(r, 0) + 1\n"
            "    return counts\n"
        ),
        "repaired_code": (
            "def count_rows(rows: list[list[int]]) -> dict:\n"
            "    counts = {}\n"
            "    for r in rows:\n"
            "        k = tuple(r)\n"
            "        counts[k] = counts.get(k, 0) + 1\n"
            "    return counts\n"
        ),
        "test_code": "assert count_rows([[1, 2], [3], [1, 2]]) == {(1, 2): 2, (3,): 1}\n",
    },
    {
        "task_id": "m531_pydiag_009",
        "group_id": "b1_pydiag_recursive_base_case",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["test_diagnosis", "recursion_error"],
        "is_replay_candidate": False,
        "problem": "Diagnose RecursionError in `factorial(n)` when called with `0` or negative values.",
        "expected_behavior": "Returns `n!` for `n >= 0`; raises ValueError for `n < 0`.",
        "diagnosis": "Base case checked `n == 1` only, so `0` recursed infinitely downward.",
        "buggy_code": (
            "def factorial(n: int) -> int:\n"
            "    if n == 1:\n"
            "        return 1\n"
            "    return n * factorial(n - 1)\n"
        ),
        "repaired_code": (
            "def factorial(n: int) -> int:\n"
            "    if n < 0:\n"
            "        raise ValueError('negative factorial undefined')\n"
            "    if n <= 1:\n"
            "        return 1\n"
            "    return n * factorial(n - 1)\n"
        ),
        "test_code": (
            "assert factorial(0) == 1\n"
            "assert factorial(5) == 120\n"
            "try:\n"
            "    factorial(-2)\n"
            "    raise AssertionError('expected ValueError')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
    {
        "task_id": "m531_pydiag_010",
        "group_id": "b1_pydiag_zip_truncate_mismatch",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["test_diagnosis", "zip", "data_loss"],
        "is_replay_candidate": False,
        "problem": "Diagnose why `pair_strict(keys, values)` silently drops trailing keys when lengths differ.",
        "expected_behavior": "Returns `dict(zip(...))` when lengths match; raises ValueError on length mismatch.",
        "diagnosis": "Plain `zip()` silently truncates to the shorter iterable; use `strict=True`.",
        "buggy_code": (
            "def pair_strict(keys: list[str], values: list[int]) -> dict[str, int]:\n"
            "    return dict(zip(keys, values))\n"
        ),
        "repaired_code": (
            "def pair_strict(keys: list[str], values: list[int]) -> dict[str, int]:\n"
            "    return dict(zip(keys, values, strict=True))\n"
        ),
        "test_code": (
            "assert pair_strict(['a', 'b'], [1, 2]) == {'a': 1, 'b': 2}\n"
            "try:\n"
            "    pair_strict(['a', 'b'], [1])\n"
            "    raise AssertionError('expected ValueError')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
]

# Category 5: Regression prevention (8 new distinct tasks)
REGRESSION_BATCH1: list[dict[str, Any]] = [
    {
        "task_id": "m531_pyreg_001",
        "group_id": "b1_pyreg_null_byte_cmd",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["regression_prevention", "security", "command"],
        "is_replay_candidate": True,
        "problem": "Regression guard: `is_clean_command(cmd)` must reject null bytes and embedded newlines.",
        "expected_behavior": "Returns False for empty strings, `\\0`, `\\n`, or `\\r`.",
        "diagnosis": "Checking only `bool(cmd.strip())` permits newline injection.",
        "buggy_code": "def is_clean_command(cmd: str) -> bool:\n    return bool(cmd.strip())\n",
        "repaired_code": (
            "def is_clean_command(cmd: str) -> bool:\n"
            "    if not cmd.strip():\n"
            "        return False\n"
            "    return not any(ch in cmd for ch in ('\\x00', '\\n', '\\r'))\n"
        ),
        "test_code": (
            "assert is_clean_command('node -v') is True\n"
            "assert is_clean_command('node -v\\nrm -rf /') is False\n"
            "assert is_clean_command('echo hi\\x00') is False\n"
        ),
    },
    {
        "task_id": "m531_pyreg_002",
        "group_id": "b1_pyreg_split_zero_leak_guard",
        "category": "regression_prevention",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["regression_prevention", "ml_safety", "leakage"],
        "is_replay_candidate": True,
        "problem": "Regression guard: `splits_disjoint(train_ids, val_ids, test_ids)` must catch ANY pairwise overlap.",
        "expected_behavior": "Returns True iff all three ID sets are strictly pairwise disjoint.",
        "diagnosis": "Checking only `train & test` misses `train & val` and `val & test` leakage.",
        "buggy_code": (
            "def splits_disjoint(train_ids: set[str], val_ids: set[str], test_ids: set[str]) -> bool:\n"
            "    return not (train_ids & test_ids)\n"
        ),
        "repaired_code": (
            "def splits_disjoint(train_ids: set[str], val_ids: set[str], test_ids: set[str]) -> bool:\n"
            "    return not ((train_ids & val_ids) or (train_ids & test_ids) or (val_ids & test_ids))\n"
        ),
        "test_code": (
            "assert splits_disjoint({'a'}, {'b'}, {'c'}) is True\n"
            "assert splits_disjoint({'a'}, {'a'}, {'c'}) is False\n"
            "assert splits_disjoint({'a'}, {'b'}, {'b'}) is False\n"
        ),
    },
    {
        "task_id": "m531_pyreg_003",
        "group_id": "b1_pyreg_env_allowlist_filter",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["regression_prevention", "security", "env"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `filter_worker_env(env, allowed)` must strip unapproved secret env vars.",
        "expected_behavior": "Keeps only keys explicitly listed in `allowed`.",
        "diagnosis": "Returning a copy of `env` leaks secrets like `DATABASE_URL` into worker subprocesses.",
        "buggy_code": "def filter_worker_env(env: dict[str, str], allowed: set[str]) -> dict[str, str]:\n    return dict(env)\n",
        "repaired_code": (
            "def filter_worker_env(env: dict[str, str], allowed: set[str]) -> dict[str, str]:\n"
            "    return {k: v for k, v in env.items() if k in allowed}\n"
        ),
        "test_code": (
            "res = filter_worker_env({'PATH': '/bin', 'DATABASE_URL': 'redacted'}, {'PATH', 'LANG'})\n"
            "assert res == {'PATH': '/bin'}\n"
            "assert 'DATABASE_URL' not in res\n"
        ),
    },
    {
        "task_id": "m531_pyreg_004",
        "group_id": "b1_pyreg_retry_only_readonly",
        "category": "regression_prevention",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["regression_prevention", "recovery", "safety"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `allow_auto_retry(read_only, failure_class)` must only retry `TRANSIENT_READ` when `read_only` is True.",
        "expected_behavior": "Prevents automatic retries of write steps or policy/auth failures.",
        "diagnosis": "Retrying whenever `failure_class == 'TRANSIENT_READ'` ignores `read_only=False`.",
        "buggy_code": (
            "def allow_auto_retry(read_only: bool, failure_class: str) -> bool:\n"
            "    return failure_class == 'TRANSIENT_READ'\n"
        ),
        "repaired_code": (
            "def allow_auto_retry(read_only: bool, failure_class: str) -> bool:\n"
            "    return bool(read_only and failure_class == 'TRANSIENT_READ')\n"
        ),
        "test_code": (
            "assert allow_auto_retry(True, 'TRANSIENT_READ') is True\n"
            "assert allow_auto_retry(False, 'TRANSIENT_READ') is False\n"
            "assert allow_auto_retry(True, 'POLICY_REJECTED') is False\n"
        ),
    },
    {
        "task_id": "m531_pyreg_005",
        "group_id": "b1_pyreg_max_output_bytes_cap",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["regression_prevention", "streaming", "limits"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `append_capped_log(buf, chunk, max_bytes)` must never exceed `max_bytes` UTF-8 bytes.",
        "expected_behavior": "Appends `chunk` and truncates cleanly within `max_bytes` reporting `(data, truncated)`.",
        "diagnosis": "Comparing `len(buf) + len(chunk)` in characters overflows byte budgets on multibyte UTF-8.",
        "buggy_code": (
            "def append_capped_log(buf: bytes, chunk: bytes, max_bytes: int) -> tuple[bytes, bool]:\n"
            "    return (buf + chunk, False)\n"
        ),
        "repaired_code": (
            "def append_capped_log(buf: bytes, chunk: bytes, max_bytes: int) -> tuple[bytes, bool]:\n"
            "    combined = buf + chunk\n"
            "    if len(combined) <= max_bytes:\n"
            "        return (combined, False)\n"
            "    return (combined[:max_bytes], True)\n"
        ),
        "test_code": (
            "assert append_capped_log(b'ab', b'cd', 10) == (b'abcd', False)\n"
            "assert append_capped_log(b'abc', b'defg', 5) == (b'abcde', True)\n"
        ),
    },
    {
        "task_id": "m531_pyreg_006",
        "group_id": "b1_pyreg_checksum_case_norm",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite_m531",
        "tags": ["regression_prevention", "sha256", "verification"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `hashes_match(expected, actual)` must reject empty strings and compare stripped lowercase digests.",
        "expected_behavior": "Returns True iff both digests are non-empty and match case-insensitively after trimming.",
        "diagnosis": "Direct `==` fails on uppercase hex and wrongly matches two empty strings `'' == ''`.",
        "buggy_code": "def hashes_match(expected: str, actual: str) -> bool:\n    return expected == actual\n",
        "repaired_code": (
            "def hashes_match(expected: str, actual: str) -> bool:\n"
            "    e = expected.strip().lower()\n"
            "    a = actual.strip().lower()\n"
            "    return bool(e) and bool(a) and e == a\n"
        ),
        "test_code": (
            "assert hashes_match('ABCD ', 'abcd') is True\n"
            "assert hashes_match('', '') is False\n"
            "assert hashes_match('abc', 'abd') is False\n"
        ),
    },
    {
        "task_id": "m531_pyreg_007",
        "group_id": "b1_pyreg_precision_gate",
        "category": "regression_prevention",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["regression_prevention", "gpu", "training"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `resolve_train_precision(req, cuda, bf16)` must never return `'bf16'` when CUDA or bf16 is unavailable.",
        "expected_behavior": "Returns `'bf16'` only when `cuda and bf16`; otherwise returns `'blocked'` or `'fp32'` for `'auto'`.",
        "diagnosis": "Echoing `req` unchecked allows non-GPU environments to claim bf16 execution.",
        "buggy_code": (
            "def resolve_train_precision(req: str, cuda: bool, bf16: bool) -> str:\n"
            "    return req\n"
        ),
        "repaired_code": (
            "def resolve_train_precision(req: str, cuda: bool, bf16: bool) -> str:\n"
            "    r = req.strip().lower()\n"
            "    if r == 'auto':\n"
            "        return 'bf16' if (cuda and bf16) else 'fp32'\n"
            "    if r == 'bf16':\n"
            "        return 'bf16' if (cuda and bf16) else 'blocked'\n"
            "    return r\n"
        ),
        "test_code": (
            "assert resolve_train_precision('bf16', False, False) == 'blocked'\n"
            "assert resolve_train_precision('bf16', True, False) == 'blocked'\n"
            "assert resolve_train_precision('auto', False, False) == 'fp32'\n"
            "assert resolve_train_precision('bf16', True, True) == 'bf16'\n"
        ),
    },
    {
        "task_id": "m531_pyreg_008",
        "group_id": "b1_pyreg_block_syntax_only_verified",
        "category": "regression_prevention",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite_m531",
        "tags": ["regression_prevention", "dataset_quality"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `classify_candidate(syntax_ok, test_executed, test_passed)` must NEVER return `'VERIFIED'` from syntax alone.",
        "expected_behavior": "Returns `'VERIFIED'` only when syntax_ok AND test_executed AND test_passed; `'UNVERIFIED'` if test not executed; `'FAILED'` otherwise.",
        "diagnosis": "Marking syntax-valid untested or failing candidates as `'VERIFIED'` pollutes training data.",
        "buggy_code": (
            "def classify_candidate(syntax_ok: bool, test_executed: bool, test_passed: bool) -> str:\n"
            "    return 'VERIFIED' if syntax_ok else 'FAILED'\n"
        ),
        "repaired_code": (
            "def classify_candidate(syntax_ok: bool, test_executed: bool, test_passed: bool) -> str:\n"
            "    if not syntax_ok:\n"
            "        return 'FAILED'\n"
            "    if not test_executed:\n"
            "        return 'UNVERIFIED'\n"
            "    return 'VERIFIED' if test_passed else 'FAILED'\n"
        ),
        "test_code": (
            "assert classify_candidate(True, True, True) == 'VERIFIED'\n"
            "assert classify_candidate(True, False, False) == 'UNVERIFIED'\n"
            "assert classify_candidate(True, True, False) == 'FAILED'\n"
            "assert classify_candidate(False, True, True) == 'FAILED'\n"
        ),
    },
]

DELIBERATE_FAILED_BATCH1: list[dict[str, Any]] = [
    {
        "task_id": "m531_fail_001",
        "group_id": "b1_fail_off_by_one_fix",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_negative_verification_audit_m531",
        "tags": ["negative_audit", "still_broken"],
        "problem": "Fix `sum_range(n)` returning `1 + 2 + ... + n`.",
        "expected_behavior": "`sum_range(4) == 10`.",
        "buggy_code": "def sum_range(n):\n    return sum(range(n))\n",
        "repaired_code": "def sum_range(n):\n    return sum(range(n))\n",  # Still broken!
        "test_code": "assert sum_range(4) == 10\n",
    },
    {
        "task_id": "m531_fail_002",
        "group_id": "b1_fail_wrong_edge_case",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_negative_verification_audit_m531",
        "tags": ["negative_audit", "syntax_valid_test_fail"],
        "problem": "Implement `median(nums)` for odd and even lengths.",
        "expected_behavior": "`median([1, 2, 3, 4]) == 2.5`.",
        "target_code": "def median(nums):\n    s = sorted(nums)\n    return s[len(s)//2]\n",  # Fails even length!
        "test_code": "assert median([1, 2, 3]) == 2\nassert median([1, 2, 3, 4]) == 2.5\n",
    },
    {
        "task_id": "m531_fail_003",
        "group_id": "b1_fail_buggy_unexpectedly_passes",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_negative_verification_audit_m531",
        "tags": ["negative_audit", "weak_test_rejected"],
        "problem": "Weak test audit: buggy code passes the weak assertion so task must be rejected.",
        "expected_behavior": "Test suite must fail on buggy code to prove defect.",
        "buggy_code": "def add_one(x):\n    return x + 1\n",
        "repaired_code": "def add_one(x):\n    return x + 1\n",
        "test_code": "assert add_one(2) == 3\n",
    },
]

DELIBERATE_UNVERIFIED_BATCH1: list[dict[str, Any]] = [
    {
        "task_id": "m531_unver_001",
        "group_id": "b1_unver_no_harness",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "unverified_candidate_queue_m531",
        "tags": ["quarantine", "no_test_harness"],
        "problem": "Generate CUDA kernel memory pooling helper for multi-GPU DDP training.",
        "expected_behavior": "Requires GPU/CUDA runtime to execute verification.",
        "target_code": "def alloc_pool():\n    return None\n",
        "test_code": "",
    },
    {
        "task_id": "m531_unver_002",
        "group_id": "b1_unver_raw_dump",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "raw_text_dump",
        "tags": ["quarantine", "forbidden_source"],
        "problem": "Unverified raw snippet without provenance or tests.",
        "expected_behavior": "Undefined.",
        "buggy_code": "def f(): pass\n",
        "repaired_code": "def f(): return 1\n",
        "test_code": "",
    },
]
