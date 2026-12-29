"""Independently verifiable executable Python tasks for M5.3 dataset curation.

Every task includes executable code and a real unit-test harness that is executed
by curate_m53.py in an isolated subprocess. Repair/diagnosis/regression tasks MUST
fail on buggy_code AND pass on repaired_code before they can be marked VERIFIED.
"""
from __future__ import annotations

from typing import Any

# Category 1: Python bug diagnosis and repair (16 distinct tasks)
BUG_REPAIR_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m53_pybug_001",
        "group_id": "pybug_off_by_one_slice",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "slicing", "boundary"],
        "is_replay_candidate": True,
        "problem": "Fix `last_n(items, n)` so it returns the last `n` elements, and returns `[]` when `n <= 0`.",
        "expected_behavior": "Returns trailing n elements; returns empty list when n <= 0 or items is empty.",
        "diagnosis": "When n == 0, `items[-0:]` evaluates to `items[0:]` and returns the entire list instead of `[]`.",
        "buggy_code": (
            "def last_n(items: list[int], n: int) -> list[int]:\n"
            "    return items[-n:]\n"
        ),
        "repaired_code": (
            "def last_n(items: list[int], n: int) -> list[int]:\n"
            "    if n <= 0:\n"
            "        return []\n"
            "    return items[-n:]\n"
        ),
        "test_code": (
            "assert last_n([1, 2, 3, 4], 2) == [3, 4]\n"
            "assert last_n([1, 2, 3], 0) == []\n"
            "assert last_n([1, 2, 3], -2) == []\n"
            "assert last_n([], 3) == []\n"
            "assert last_n([1, 2], 5) == [1, 2]\n"
        ),
    },
    {
        "task_id": "m53_pybug_002",
        "group_id": "pybug_mutable_default",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "mutable_default"],
        "is_replay_candidate": True,
        "problem": "Fix `append_tag(tag, bucket=None)` so separate calls without `bucket` never share state.",
        "expected_behavior": "Each call without an explicit list creates a fresh list containing only `tag`.",
        "diagnosis": "Default argument `bucket=[]` is evaluated once at definition time and mutated across calls.",
        "buggy_code": (
            "def append_tag(tag: str, bucket: list[str] = []) -> list[str]:\n"
            "    bucket.append(tag)\n"
            "    return bucket\n"
        ),
        "repaired_code": (
            "def append_tag(tag: str, bucket: list[str] | None = None) -> list[str]:\n"
            "    target = [] if bucket is None else bucket\n"
            "    target.append(tag)\n"
            "    return target\n"
        ),
        "test_code": (
            "a = append_tag('alpha')\n"
            "b = append_tag('beta')\n"
            "assert a == ['alpha']\n"
            "assert b == ['beta']\n"
            "existing = ['x']\n"
            "assert append_tag('y', existing) == ['x', 'y']\n"
        ),
    },
    {
        "task_id": "m53_pybug_003",
        "group_id": "pybug_dict_iter_mutation",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "dict", "runtime_error"],
        "is_replay_candidate": False,
        "problem": "Fix `prune_zero_values(counts)` so it removes keys with value 0 in-place without RuntimeError.",
        "expected_behavior": "Mutates `counts` to remove all keys whose value is 0 and returns `counts`.",
        "diagnosis": "Deleting keys directly while iterating `counts.items()` raises RuntimeError: dictionary changed size.",
        "buggy_code": (
            "def prune_zero_values(counts: dict[str, int]) -> dict[str, int]:\n"
            "    for k, v in counts.items():\n"
            "        if v == 0:\n"
            "            del counts[k]\n"
            "    return counts\n"
        ),
        "repaired_code": (
            "def prune_zero_values(counts: dict[str, int]) -> dict[str, int]:\n"
            "    for k in [key for key, val in counts.items() if val == 0]:\n"
            "        del counts[k]\n"
            "    return counts\n"
        ),
        "test_code": (
            "data = {'a': 1, 'b': 0, 'c': 3, 'd': 0}\n"
            "res = prune_zero_values(data)\n"
            "assert res is data\n"
            "assert res == {'a': 1, 'c': 3}\n"
            "assert prune_zero_values({}) == {}\n"
        ),
    },
    {
        "task_id": "m53_pybug_004",
        "group_id": "pybug_float_tolerance",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "floating_point"],
        "is_replay_candidate": False,
        "problem": "Fix `amounts_equal(a, b, tol=1e-9)` so floating-point sums like `0.1 + 0.2` match `0.3`.",
        "expected_behavior": "Returns True when values are within absolute tolerance `tol`.",
        "diagnosis": "Exact `==` fails under IEEE 754 binary floating-point representation error.",
        "buggy_code": (
            "def amounts_equal(a: float, b: float, tol: float = 1e-9) -> bool:\n"
            "    return a == b\n"
        ),
        "repaired_code": (
            "import math\n"
            "def amounts_equal(a: float, b: float, tol: float = 1e-9) -> bool:\n"
            "    return math.isclose(a, b, rel_tol=0.0, abs_tol=tol)\n"
        ),
        "test_code": (
            "assert amounts_equal(0.1 + 0.2, 0.3) is True\n"
            "assert amounts_equal(1.0, 1.001, tol=1e-4) is False\n"
            "assert amounts_equal(0.0, 1e-10) is True\n"
        ),
    },
    {
        "task_id": "m53_pybug_005",
        "group_id": "pybug_shallow_copy_matrix",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "aliasing", "lists"],
        "is_replay_candidate": True,
        "problem": "Fix `make_grid(rows, cols, fill=0)` so modifying one cell does not mutate other rows.",
        "expected_behavior": "Creates independent row lists of length `cols` filled with `fill`.",
        "diagnosis": "`[[fill] * cols] * rows` repeats references to the same inner list object.",
        "buggy_code": (
            "def make_grid(rows: int, cols: int, fill: int = 0) -> list[list[int]]:\n"
            "    return [[fill] * cols] * rows\n"
        ),
        "repaired_code": (
            "def make_grid(rows: int, cols: int, fill: int = 0) -> list[list[int]]:\n"
            "    return [[fill for _ in range(cols)] for _ in range(rows)]\n"
        ),
        "test_code": (
            "g = make_grid(3, 2, 0)\n"
            "g[0][1] = 9\n"
            "assert g == [[0, 9], [0, 0], [0, 0]]\n"
            "assert make_grid(0, 3) == []\n"
        ),
    },
    {
        "task_id": "m53_pybug_006",
        "group_id": "pybug_interval_merge_touch",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "intervals", "sorting"],
        "is_replay_candidate": False,
        "problem": "Fix `merge_intervals(pairs)` so touching and overlapping intervals merge properly.",
        "expected_behavior": "Merges intervals `[a, b]` and `[c, d]` when `c <= b`, preserving sorted order.",
        "diagnosis": "Strict `<` misses touching intervals and overwriting `end = b` shrinks intervals when nested.",
        "buggy_code": (
            "def merge_intervals(pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:\n"
            "    if not pairs:\n"
            "        return []\n"
            "    ordered = sorted(pairs)\n"
            "    out = [ordered[0]]\n"
            "    for start, end in ordered[1:]:\n"
            "        if start < out[-1][1]:\n"
            "            out[-1] = (out[-1][0], end)\n"
            "        else:\n"
            "            out.append((start, end))\n"
            "    return out\n"
        ),
        "repaired_code": (
            "def merge_intervals(pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:\n"
            "    if not pairs:\n"
            "        return []\n"
            "    ordered = sorted(pairs)\n"
            "    out = [ordered[0]]\n"
            "    for start, end in ordered[1:]:\n"
            "        if start <= out[-1][1]:\n"
            "            out[-1] = (out[-1][0], max(out[-1][1], end))\n"
            "        else:\n"
            "            out.append((start, end))\n"
            "    return out\n"
        ),
        "test_code": (
            "assert merge_intervals([(1, 5), (2, 3)]) == [(1, 5)]\n"
            "assert merge_intervals([(1, 2), (2, 4), (6, 8)]) == [(1, 4), (6, 8)]\n"
            "assert merge_intervals([]) == []\n"
        ),
    },
    {
        "task_id": "m53_pybug_007",
        "group_id": "pybug_binary_search_right",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "binary_search"],
        "is_replay_candidate": False,
        "problem": "Fix `find_index(nums, target)` to handle single-element lists and missing targets without infinite loops.",
        "expected_behavior": "Returns index of `target` in sorted `nums`, or -1 if absent.",
        "diagnosis": "Loop condition `lo < hi` skips inspecting the final element when `lo == hi`.",
        "buggy_code": (
            "def find_index(nums: list[int], target: int) -> int:\n"
            "    lo, hi = 0, len(nums) - 1\n"
            "    while lo < hi:\n"
            "        mid = (lo + hi) // 2\n"
            "        if nums[mid] == target:\n"
            "            return mid\n"
            "        if nums[mid] < target:\n"
            "            lo = mid + 1\n"
            "        else:\n"
            "            hi = mid - 1\n"
            "    return -1\n"
        ),
        "repaired_code": (
            "def find_index(nums: list[int], target: int) -> int:\n"
            "    lo, hi = 0, len(nums) - 1\n"
            "    while lo <= hi:\n"
            "        mid = (lo + hi) // 2\n"
            "        if nums[mid] == target:\n"
            "            return mid\n"
            "        if nums[mid] < target:\n"
            "            lo = mid + 1\n"
            "        else:\n"
            "            hi = mid - 1\n"
            "    return -1\n"
        ),
        "test_code": (
            "assert find_index([7], 7) == 0\n"
            "assert find_index([1, 3, 5, 7], 7) == 3\n"
            "assert find_index([1, 3, 5, 7], 2) == -1\n"
            "assert find_index([], 1) == -1\n"
        ),
    },
    {
        "task_id": "m53_pybug_008",
        "group_id": "pybug_path_prefix_bypass",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "security", "path_traversal"],
        "is_replay_candidate": True,
        "problem": "Fix `is_under_root(root, candidate)` so sibling prefix paths like `/tmp/app_evil` are rejected.",
        "expected_behavior": "Returns True only when resolved candidate equals root or is strictly inside root directory.",
        "diagnosis": "String `startswith()` treats `/tmp/app_evil` as inside `/tmp/app`.",
        "buggy_code": (
            "from pathlib import Path\n"
            "def is_under_root(root: str, candidate: str) -> bool:\n"
            "    return str(Path(candidate).resolve()).startswith(str(Path(root).resolve()))\n"
        ),
        "repaired_code": (
            "from pathlib import Path\n"
            "def is_under_root(root: str, candidate: str) -> bool:\n"
            "    root_p = Path(root).resolve()\n"
            "    cand_p = Path(candidate).resolve()\n"
            "    try:\n"
            "        cand_p.relative_to(root_p)\n"
            "        return True\n"
            "    except ValueError:\n"
            "        return False\n"
        ),
        "test_code": (
            "assert is_under_root('/tmp/app', '/tmp/app/src/a.py') is True\n"
            "assert is_under_root('/tmp/app', '/tmp/app') is True\n"
            "assert is_under_root('/tmp/app', '/tmp/app_evil/x.py') is False\n"
            "assert is_under_root('/tmp/app', '/tmp/app/../etc/passwd') is False\n"
        ),
    },
    {
        "task_id": "m53_pybug_009",
        "group_id": "pybug_retry_backoff_cap",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "backoff", "reliability"],
        "is_replay_candidate": False,
        "problem": "Fix `backoff_seconds(attempt, base=0.5, cap=10.0)` so attempt 0 returns `base` and never exceeds `cap`.",
        "expected_behavior": "Computes exponential backoff capped at `cap`; negative attempts clamp to 0.",
        "diagnosis": "Missing `min(..., cap)` and negative attempt exponent returns fractions below `base`.",
        "buggy_code": (
            "def backoff_seconds(attempt: int, base: float = 0.5, cap: float = 10.0) -> float:\n"
            "    return base * (2 ** attempt)\n"
        ),
        "repaired_code": (
            "def backoff_seconds(attempt: int, base: float = 0.5, cap: float = 10.0) -> float:\n"
            "    clamped = max(0, attempt)\n"
            "    return min(cap, base * (2 ** clamped))\n"
        ),
        "test_code": (
            "assert backoff_seconds(0) == 0.5\n"
            "assert backoff_seconds(2) == 2.0\n"
            "assert backoff_seconds(10, base=0.5, cap=10.0) == 10.0\n"
            "assert backoff_seconds(-3, base=0.5, cap=10.0) == 0.5\n"
        ),
    },
    {
        "task_id": "m53_pybug_010",
        "group_id": "pybug_json_nan_strict",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "json", "validation"],
        "is_replay_candidate": False,
        "problem": "Fix `dump_strict_json(payload)` so NaN or Infinity floats raise ValueError instead of invalid JSON.",
        "expected_behavior": "Serializes valid JSON objects and rejects NaN/Infinity per RFC 8259.",
        "diagnosis": "Python `json.dumps` defaults to `allow_nan=True`, emitting non-standard JSON tokens.",
        "buggy_code": (
            "import json\n"
            "def dump_strict_json(payload: dict) -> str:\n"
            "    return json.dumps(payload, sort_keys=True)\n"
        ),
        "repaired_code": (
            "import json\n"
            "def dump_strict_json(payload: dict) -> str:\n"
            "    return json.dumps(payload, sort_keys=True, allow_nan=False)\n"
        ),
        "test_code": (
            "assert dump_strict_json({'a': 1}) == '{\"a\": 1}'\n"
            "try:\n"
            "    dump_strict_json({'x': float('nan')})\n"
            "    raise AssertionError('expected ValueError')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
    {
        "task_id": "m53_pybug_011",
        "group_id": "pybug_lru_access_refresh",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "cache", "data_structures"],
        "is_replay_candidate": False,
        "problem": "Fix `TinyLRU.get` so reading a key marks it most-recently-used and prevents premature eviction.",
        "expected_behavior": "Accessing an existing key moves it to the end of OrderedDict before returning value.",
        "diagnosis": "`get()` returns the value without calling `move_to_end(key)`.",
        "buggy_code": (
            "from collections import OrderedDict\n"
            "class TinyLRU:\n"
            "    def __init__(self, cap: int):\n"
            "        self.cap = cap\n"
            "        self.data: OrderedDict[str, int] = OrderedDict()\n"
            "    def get(self, key: str):\n"
            "        return self.data.get(key)\n"
            "    def put(self, key: str, val: int) -> None:\n"
            "        if key in self.data:\n"
            "            self.data.move_to_end(key)\n"
            "        self.data[key] = val\n"
            "        if len(self.data) > self.cap:\n"
            "            self.data.popitem(last=False)\n"
        ),
        "repaired_code": (
            "from collections import OrderedDict\n"
            "class TinyLRU:\n"
            "    def __init__(self, cap: int):\n"
            "        self.cap = cap\n"
            "        self.data: OrderedDict[str, int] = OrderedDict()\n"
            "    def get(self, key: str):\n"
            "        if key not in self.data:\n"
            "            return None\n"
            "        self.data.move_to_end(key)\n"
            "        return self.data[key]\n"
            "    def put(self, key: str, val: int) -> None:\n"
            "        if key in self.data:\n"
            "            self.data.move_to_end(key)\n"
            "        self.data[key] = val\n"
            "        if len(self.data) > self.cap:\n"
            "            self.data.popitem(last=False)\n"
        ),
        "test_code": (
            "c = TinyLRU(2)\n"
            "c.put('a', 1); c.put('b', 2)\n"
            "assert c.get('a') == 1\n"
            "c.put('c', 3)\n"
            "assert c.get('b') is None\n"
            "assert c.get('a') == 1\n"
            "assert c.get('c') == 3\n"
        ),
    },
    {
        "task_id": "m53_pybug_012",
        "group_id": "pybug_regex_fullmatch",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "regex", "validation"],
        "is_replay_candidate": False,
        "problem": "Fix `is_hex_sha256(value)` so trailing garbage or newline characters are rejected.",
        "expected_behavior": "Returns True only for an exact 64-character hexadecimal string.",
        "diagnosis": "`re.match(r'^[0-9a-f]{64}$', s)` allows a trailing `\\n` before `$`.",
        "buggy_code": (
            "import re\n"
            "def is_hex_sha256(value: str) -> bool:\n"
            "    return bool(re.match(r'^[0-9a-fA-F]{64}$', value))\n"
        ),
        "repaired_code": (
            "import re\n"
            "def is_hex_sha256(value: str) -> bool:\n"
            "    return bool(re.fullmatch(r'[0-9a-fA-F]{64}', value))\n"
        ),
        "test_code": (
            "valid = 'a' * 64\n"
            "assert is_hex_sha256(valid) is True\n"
            "assert is_hex_sha256(valid + '\\n') is False\n"
            "assert is_hex_sha256(valid + 'z') is False\n"
            "assert is_hex_sha256('abc') is False\n"
        ),
    },
    {
        "task_id": "m53_pybug_013",
        "group_id": "pybug_bool_not_int",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "typing", "validation"],
        "is_replay_candidate": False,
        "problem": "Fix `require_positive_int(x)` so booleans like `True` are rejected instead of accepted as `1`.",
        "expected_behavior": "Returns True only for real `int` values strictly greater than 0, excluding `bool`.",
        "diagnosis": "In Python, `bool` is a subclass of `int`, so `isinstance(True, int)` evaluates to True.",
        "buggy_code": (
            "def require_positive_int(x: object) -> bool:\n"
            "    return isinstance(x, int) and x > 0\n"
        ),
        "repaired_code": (
            "def require_positive_int(x: object) -> bool:\n"
            "    return type(x) is int and x > 0\n"
        ),
        "test_code": (
            "assert require_positive_int(5) is True\n"
            "assert require_positive_int(0) is False\n"
            "assert require_positive_int(-1) is False\n"
            "assert require_positive_int(True) is False\n"
            "assert require_positive_int(False) is False\n"
        ),
    },
    {
        "task_id": "m53_pybug_014",
        "group_id": "pybug_percent_zero_denom",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "arithmetic", "edge_case"],
        "is_replay_candidate": False,
        "problem": "Fix `safe_percentage(part, total)` so `total == 0` returns `0.0` instead of ZeroDivisionError.",
        "expected_behavior": "Returns `(part / total) * 100` rounded to 2 decimals, or `0.0` when `total == 0`.",
        "diagnosis": "Missing zero-denominator guard triggers ZeroDivisionError on empty populations.",
        "buggy_code": (
            "def safe_percentage(part: int, total: int) -> float:\n"
            "    return round((part / total) * 100.0, 2)\n"
        ),
        "repaired_code": (
            "def safe_percentage(part: int, total: int) -> float:\n"
            "    if total == 0:\n"
            "        return 0.0\n"
            "    return round((part / total) * 100.0, 2)\n"
        ),
        "test_code": (
            "assert safe_percentage(1, 4) == 25.0\n"
            "assert safe_percentage(0, 0) == 0.0\n"
            "assert safe_percentage(2, 3) == 66.67\n"
        ),
    },
    {
        "task_id": "m53_pybug_015",
        "group_id": "pybug_csv_quote_escape",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "csv", "serialization"],
        "is_replay_candidate": False,
        "problem": "Fix `format_csv_row(fields)` so commas and double quotes inside fields round-trip safely.",
        "expected_behavior": "Produces valid RFC 4180 CSV line parseable back to original field values.",
        "diagnosis": "Naive `','.join(fields)` corrupts columns containing commas, quotes, or newlines.",
        "buggy_code": (
            "def format_csv_row(fields: list[str]) -> str:\n"
            "    return ','.join(fields)\n"
        ),
        "repaired_code": (
            "import csv, io\n"
            "def format_csv_row(fields: list[str]) -> str:\n"
            "    buf = io.StringIO()\n"
            "    csv.writer(buf, lineterminator='').writerow(fields)\n"
            "    return buf.getvalue()\n"
        ),
        "test_code": (
            "import csv, io\n"
            "row = ['a,b', 'say \"hi\"', 'plain']\n"
            "encoded = format_csv_row(row)\n"
            "parsed = next(csv.reader(io.StringIO(encoded)))\n"
            "assert parsed == row\n"
        ),
    },
    {
        "task_id": "m53_pybug_016",
        "group_id": "pybug_cycle_dfs_three_color",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["bug_repair", "graphs", "dag"],
        "is_replay_candidate": True,
        "problem": "Fix `has_cycle(graph)` so diamond DAGs are NOT falsely flagged as cyclic.",
        "expected_behavior": "Returns True iff directed graph contains a back-edge cycle.",
        "diagnosis": "Using a single `visited` set confuses shared DAG nodes with active recursion-stack cycles.",
        "buggy_code": (
            "def has_cycle(graph: dict[str, list[str]]) -> bool:\n"
            "    visited: set[str] = set()\n"
            "    def dfs(node: str) -> bool:\n"
            "        if node in visited:\n"
            "            return True\n"
            "        visited.add(node)\n"
            "        for nxt in graph.get(node, []):\n"
            "            if dfs(nxt):\n"
            "                return True\n"
            "        return False\n"
            "    return any(dfs(n) for n in graph)\n"
        ),
        "repaired_code": (
            "def has_cycle(graph: dict[str, list[str]]) -> bool:\n"
            "    state: dict[str, int] = {}\n"
            "    def dfs(node: str) -> bool:\n"
            "        s = state.get(node, 0)\n"
            "        if s == 1:\n"
            "            return True\n"
            "        if s == 2:\n"
            "            return False\n"
            "        state[node] = 1\n"
            "        for nxt in graph.get(node, []):\n"
            "            if dfs(nxt):\n"
            "                return True\n"
            "        state[node] = 2\n"
            "        return False\n"
            "    return any(dfs(n) for n in graph)\n"
        ),
        "test_code": (
            "diamond = {'a': ['b', 'c'], 'b': ['d'], 'c': ['d'], 'd': []}\n"
            "assert has_cycle(diamond) is False\n"
            "cyclic = {'a': ['b'], 'b': ['c'], 'c': ['a']}\n"
            "assert has_cycle(cyclic) is True\n"
            "assert has_cycle({}) is False\n"
        ),
    },
]

# Category 2: Python function implementation (14 distinct tasks)
CODE_GEN_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m53_pygen_001",
        "group_id": "pygen_semver_compare",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "semver", "parsing"],
        "is_replay_candidate": True,
        "problem": "Implement `compare_semver(a, b)` returning -1, 0, or 1 for `MAJOR.MINOR.PATCH` strings.",
        "expected_behavior": "Compares numeric tuples `(major, minor, patch)`; raises ValueError on invalid format.",
        "target_code": (
            "def compare_semver(a: str, b: str) -> int:\n"
            "    def parse(v: str) -> tuple[int, int, int]:\n"
            "        parts = v.strip().split('.')\n"
            "        if len(parts) != 3 or not all(p.isdigit() for p in parts):\n"
            "            raise ValueError(f'invalid semver: {v}')\n"
            "        return (int(parts[0]), int(parts[1]), int(parts[2]))\n"
            "    pa, pb = parse(a), parse(b)\n"
            "    return -1 if pa < pb else (1 if pa > pb else 0)\n"
        ),
        "test_code": (
            "assert compare_semver('1.2.10', '1.2.3') == 1\n"
            "assert compare_semver('2.0.0', '2.0.0') == 0\n"
            "assert compare_semver('0.9.9', '1.0.0') == -1\n"
            "try:\n"
            "    compare_semver('1.2', '1.2.0')\n"
            "    raise AssertionError('expected ValueError')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
    {
        "task_id": "m53_pygen_002",
        "group_id": "pygen_rle_codec",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "strings", "codec"],
        "is_replay_candidate": False,
        "problem": "Implement `rle_encode(items)` returning `(item, count)` runs for consecutive identical strings.",
        "expected_behavior": "Preserves order, groups adjacent duplicates, returns `[]` on empty input.",
        "target_code": (
            "def rle_encode(items: list[str]) -> list[tuple[str, int]]:\n"
            "    if not items:\n"
            "        return []\n"
            "    out: list[tuple[str, int]] = []\n"
            "    cur, count = items[0], 1\n"
            "    for val in items[1:]:\n"
            "        if val == cur:\n"
            "            count += 1\n"
            "        else:\n"
            "            out.append((cur, count))\n"
            "            cur, count = val, 1\n"
            "    out.append((cur, count))\n"
            "    return out\n"
        ),
        "test_code": (
            "assert rle_encode(['a', 'a', 'b', 'a']) == [('a', 2), ('b', 1), ('a', 1)]\n"
            "assert rle_encode([]) == []\n"
            "assert rle_encode(['x']) == [('x', 1)]\n"
        ),
    },
    {
        "task_id": "m53_pygen_003",
        "group_id": "pygen_topo_waves",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "graphs", "topological_sort"],
        "is_replay_candidate": True,
        "problem": "Implement `topo_sort(deps)` mapping node -> list of prerequisites, returning sorted order or raising ValueError on cycles.",
        "expected_behavior": "Deterministic Kahn's algorithm ordering lexicographically within each frontier; raises on cycle.",
        "target_code": (
            "def topo_sort(deps: dict[str, list[str]]) -> list[str]:\n"
            "    nodes = set(deps.keys())\n"
            "    for reqs in deps.values():\n"
            "        nodes.update(reqs)\n"
            "    indeg = {n: len(set(deps.get(n, []))) for n in nodes}\n"
            "    rev: dict[str, list[str]] = {n: [] for n in nodes}\n"
            "    for n, reqs in deps.items():\n"
            "        for r in set(reqs):\n"
            "            rev[r].append(n)\n"
            "    ready = sorted(n for n, d in indeg.items() if d == 0)\n"
            "    order: list[str] = []\n"
            "    while ready:\n"
            "        cur = ready.pop(0)\n"
            "        order.append(cur)\n"
            "        for nxt in rev[cur]:\n"
            "            indeg[nxt] -= 1\n"
            "            if indeg[nxt] == 0:\n"
            "                ready.append(nxt)\n"
            "        ready.sort()\n"
            "    if len(order) != len(nodes):\n"
            "        raise ValueError('cycle detected')\n"
            "    return order\n"
        ),
        "test_code": (
            "assert topo_sort({'build': ['lint'], 'test': ['build'], 'lint': []}) == ['lint', 'build', 'test']\n"
            "try:\n"
            "    topo_sort({'a': ['b'], 'b': ['a']})\n"
            "    raise AssertionError('expected cycle error')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
    {
        "task_id": "m53_pygen_004",
        "group_id": "pygen_safe_nested_get",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "dicts", "defensive"],
        "is_replay_candidate": False,
        "problem": "Implement `nested_get(obj, path, default=None)` to read dotted keys safely across dicts.",
        "expected_behavior": "Traverses dicts along dot-separated path; returns `default` when any segment is missing or non-dict.",
        "target_code": (
            "def nested_get(obj: object, path: str, default=None):\n"
            "    if not path:\n"
            "        return default\n"
            "    cur = obj\n"
            "    for key in path.split('.'):\n"
            "        if not isinstance(cur, dict) or key not in cur:\n"
            "            return default\n"
            "        cur = cur[key]\n"
            "    return cur\n"
        ),
        "test_code": (
            "data = {'a': {'b': {'c': 0}}}\n"
            "assert nested_get(data, 'a.b.c', 99) == 0\n"
            "assert nested_get(data, 'a.x.c', 99) == 99\n"
            "assert nested_get(data, 'a.b.c.d', None) is None\n"
            "assert nested_get(data, '', 'fallback') == 'fallback'\n"
        ),
    },
    {
        "task_id": "m53_pygen_005",
        "group_id": "pygen_balanced_brackets",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "stack", "parsing"],
        "is_replay_candidate": False,
        "problem": "Implement `brackets_balanced(text)` checking `()[]{}` nesting while ignoring other chars.",
        "expected_behavior": "Returns True iff all brackets open and close in strict LIFO order.",
        "target_code": (
            "def brackets_balanced(text: str) -> bool:\n"
            "    pairs = {')': '(', ']': '[', '}': '{'}\n"
            "    opens = set(pairs.values())\n"
            "    stack: list[str] = []\n"
            "    for ch in text:\n"
            "        if ch in opens:\n"
            "            stack.append(ch)\n"
            "        elif ch in pairs:\n"
            "            if not stack or stack.pop() != pairs[ch]:\n"
            "                return False\n"
            "    return not stack\n"
        ),
        "test_code": (
            "assert brackets_balanced('fn([a, {b: 1}])') is True\n"
            "assert brackets_balanced('([)]') is False\n"
            "assert brackets_balanced('(((') is False\n"
            "assert brackets_balanced('') is True\n"
        ),
    },
    {
        "task_id": "m53_pygen_006",
        "group_id": "pygen_stable_unique",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "lists", "dedup"],
        "is_replay_candidate": False,
        "problem": "Implement `stable_unique(items)` removing duplicates while keeping first-seen order.",
        "expected_behavior": "Works for unhashable dicts/lists via JSON key fallback or direct hash.",
        "target_code": (
            "import json\n"
            "def stable_unique(items: list):\n"
            "    seen: set[str] = set()\n"
            "    out = []\n"
            "    for item in items:\n"
            "        key = json.dumps(item, sort_keys=True, separators=(',', ':'))\n"
            "        if key not in seen:\n"
            "            seen.add(key)\n"
            "            out.append(item)\n"
            "    return out\n"
        ),
        "test_code": (
            "assert stable_unique([3, 1, 3, 2, 1]) == [3, 1, 2]\n"
            "assert stable_unique([{'a': 1}, {'a': 1}, {'b': 2}]) == [{'a': 1}, {'b': 2}]\n"
            "assert stable_unique([]) == []\n"
        ),
    },
    {
        "task_id": "m53_pygen_007",
        "group_id": "pygen_sliding_avg",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "windows", "math"],
        "is_replay_candidate": False,
        "problem": "Implement `moving_average(values, window)` returning window means; raise ValueError if window <= 0.",
        "expected_behavior": "Returns `[]` if `len(values) < window`; computes exact running sums in O(n).",
        "target_code": (
            "def moving_average(values: list[float], window: int) -> list[float]:\n"
            "    if window <= 0:\n"
            "        raise ValueError('window must be positive')\n"
            "    if len(values) < window:\n"
            "        return []\n"
            "    running = sum(values[:window])\n"
            "    out = [running / window]\n"
            "    for i in range(window, len(values)):\n"
            "        running += values[i] - values[i - window]\n"
            "        out.append(running / window)\n"
            "    return out\n"
        ),
        "test_code": (
            "assert moving_average([1, 2, 3, 4], 2) == [1.5, 2.5, 3.5]\n"
            "assert moving_average([1, 2], 5) == []\n"
            "try:\n"
            "    moving_average([1, 2], 0)\n"
            "    raise AssertionError('expected ValueError')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
    {
        "task_id": "m53_pygen_008",
        "group_id": "pygen_utf8_chunks",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "utf8", "streaming"],
        "is_replay_candidate": True,
        "problem": "Implement `chunk_utf8_safe(text, max_bytes)` splitting text into chunks never exceeding `max_bytes` UTF-8 bytes or breaking multibyte characters.",
        "expected_behavior": "Joining chunks reproduces exact original text including Thai/emoji characters.",
        "target_code": (
            "def chunk_utf8_safe(text: str, max_bytes: int) -> list[str]:\n"
            "    if max_bytes < 4:\n"
            "        raise ValueError('max_bytes must be >= 4')\n"
            "    chunks: list[str] = []\n"
            "    cur: list[str] = []\n"
            "    cur_size = 0\n"
            "    for ch in text:\n"
            "        size = len(ch.encode('utf-8'))\n"
            "        if cur and cur_size + size > max_bytes:\n"
            "            chunks.append(''.join(cur))\n"
            "            cur = [ch]\n"
            "            cur_size = size\n"
            "        else:\n"
            "            cur.append(ch)\n"
            "            cur_size += size\n"
            "    if cur:\n"
            "        chunks.append(''.join(cur))\n"
            "    return chunks\n"
        ),
        "test_code": (
            "sample = 'ทดสอบการทำงาน ok 🚀'\n"
            "parts = chunk_utf8_safe(sample, 8)\n"
            "assert ''.join(parts) == sample\n"
            "assert all(len(p.encode('utf-8')) <= 8 for p in parts)\n"
            "assert chunk_utf8_safe('', 8) == []\n"
        ),
    },
    {
        "task_id": "m53_pygen_009",
        "group_id": "pygen_token_bucket",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "rate_limit", "state"],
        "is_replay_candidate": False,
        "problem": "Implement `TokenBucket(capacity, refill_per_sec)` with deterministic `allow(cost, now_sec)`.",
        "expected_behavior": "Refills linearly up to capacity, deducts cost only when enough tokens exist.",
        "target_code": (
            "class TokenBucket:\n"
            "    def __init__(self, capacity: float, refill_per_sec: float):\n"
            "        self.capacity = capacity\n"
            "        self.refill_per_sec = refill_per_sec\n"
            "        self.tokens = capacity\n"
            "        self.last_ts: float | None = None\n"
            "    def allow(self, cost: float, now_sec: float) -> bool:\n"
            "        if self.last_ts is not None:\n"
            "            elapsed = max(0.0, now_sec - self.last_ts)\n"
            "            self.tokens = min(self.capacity, self.tokens + elapsed * self.refill_per_sec)\n"
            "        self.last_ts = now_sec\n"
            "        if self.tokens >= cost:\n"
            "            self.tokens -= cost\n"
            "            return True\n"
            "        return False\n"
        ),
        "test_code": (
            "tb = TokenBucket(4.0, 2.0)\n"
            "assert tb.allow(3.0, 0.0) is True\n"
            "assert tb.allow(2.0, 0.0) is False\n"
            "assert tb.allow(2.0, 0.5) is True\n"
            "assert tb.allow(4.0, 10.0) is True\n"
        ),
    },
    {
        "task_id": "m53_pygen_010",
        "group_id": "pygen_line_diff_counts",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "diff", "metrics"],
        "is_replay_candidate": False,
        "problem": "Implement `count_diff_lines(unified_diff)` returning `{'added': int, 'removed': int}` excluding `+++`/`---` headers.",
        "expected_behavior": "Counts only content additions and removals in unified diff text.",
        "target_code": (
            "def count_diff_lines(unified_diff: str) -> dict[str, int]:\n"
            "    added = 0\n"
            "    removed = 0\n"
            "    for line in unified_diff.splitlines():\n"
            "        if line.startswith('+') and not line.startswith('+++'):\n"
            "            added += 1\n"
            "        elif line.startswith('-') and not line.startswith('---'):\n"
            "            removed += 1\n"
            "    return {'added': added, 'removed': removed}\n"
        ),
        "test_code": (
            "diff = '--- a.py\\n+++ b.py\\n@@ -1 +1,2 @@\\n-old\\n+new1\\n+new2\\n same\\n'\n"
            "assert count_diff_lines(diff) == {'added': 2, 'removed': 1}\n"
            "assert count_diff_lines('') == {'added': 0, 'removed': 0}\n"
        ),
    },
    {
        "task_id": "m53_pygen_011",
        "group_id": "pygen_redact_secrets_kv",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "security", "redaction"],
        "is_replay_candidate": True,
        "problem": "Implement `redact_kv(line)` replacing values of keys containing token/secret/password/key with `[REDACTED]`.",
        "expected_behavior": "Case-insensitively masks sensitive key=value pairs while leaving non-sensitive pairs intact.",
        "target_code": (
            "import re\n"
            "_PAT = re.compile(r'((?:password|secret|token|api_key)\\s*=\\s*)([^\\s,;]+)', re.IGNORECASE)\n"
            "def redact_kv(line: str) -> str:\n"
            "    return _PAT.sub(r'\\1[REDACTED]', line)\n"
        ),
        "test_code": (
            "s = redact_kv('user=alice api_key=DEMO123 host=localhost')\n"
            "assert 'DEMO123' not in s\n"
            "assert 'api_key=[REDACTED]' in s\n"
            "assert 'user=alice' in s\n"
            "assert redact_kv('mode=dev') == 'mode=dev'\n"
        ),
    },
    {
        "task_id": "m53_pygen_012",
        "group_id": "pygen_parse_byte_size",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "units", "parsing"],
        "is_replay_candidate": False,
        "problem": "Implement `parse_bytes(spec)` converting `B`, `KB`, `MB`, `GB` (1024-based) strings into integer bytes.",
        "expected_behavior": "Handles case-insensitive whitespace and rejects negative or unknown units.",
        "target_code": (
            "import re\n"
            "def parse_bytes(spec: str) -> int:\n"
            "    m = re.fullmatch(r'\\s*(\\d+(?:\\.\\d+)?)\\s*(b|kb|mb|gb)?\\s*', spec, re.IGNORECASE)\n"
            "    if not m:\n"
            "        raise ValueError(f'invalid size: {spec}')\n"
            "    mult = {'b': 1, 'kb': 1024, 'mb': 1024**2, 'gb': 1024**3}[(m.group(2) or 'b').lower()]\n"
            "    return int(float(m.group(1)) * mult)\n"
        ),
        "test_code": (
            "assert parse_bytes('2 MB') == 2097152\n"
            "assert parse_bytes('512b') == 512\n"
            "assert parse_bytes('1.5KB') == 1536\n"
            "try:\n"
            "    parse_bytes('-5MB')\n"
            "    raise AssertionError('expected ValueError')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
    {
        "task_id": "m53_pygen_013",
        "group_id": "pygen_clamp_range",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "validation", "bounds"],
        "is_replay_candidate": False,
        "problem": "Implement `clamp(value, low, high)` raising ValueError when `low > high`.",
        "expected_behavior": "Bounds numeric `value` into inclusive `[low, high]` interval.",
        "target_code": (
            "def clamp(value: float, low: float, high: float) -> float:\n"
            "    if low > high:\n"
            "        raise ValueError('low must be <= high')\n"
            "    return max(low, min(high, value))\n"
        ),
        "test_code": (
            "assert clamp(5, 0, 10) == 5\n"
            "assert clamp(-3, 0, 10) == 0\n"
            "assert clamp(99, 0, 10) == 10\n"
            "try:\n"
            "    clamp(1, 5, 2)\n"
            "    raise AssertionError('expected ValueError')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
    {
        "task_id": "m53_pygen_014",
        "group_id": "pygen_hash_chain_verify",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_python_executable_suite",
        "tags": ["code_gen", "sha256", "audit"],
        "is_replay_candidate": True,
        "problem": "Implement `verify_chain(entries, genesis)` verifying SHA-256 `(prev_hash:payload)` links.",
        "expected_behavior": "Returns `(True, len(entries))` if intact, else `(False, broken_index)`.",
        "target_code": (
            "import hashlib\n"
            "def verify_chain(entries: list[dict[str, str]], genesis: str) -> tuple[bool, int]:\n"
            "    expected_prev = genesis\n"
            "    for idx, ev in enumerate(entries):\n"
            "        if ev.get('prev') != expected_prev:\n"
            "            return (False, idx)\n"
            "        digest = hashlib.sha256(f\"{ev['prev']}:{ev['payload']}\".encode('utf-8')).hexdigest()\n"
            "        if ev.get('hash') != digest:\n"
            "            return (False, idx)\n"
            "        expected_prev = digest\n"
            "    return (True, len(entries))\n"
        ),
        "test_code": (
            "import hashlib\n"
            "g = '0' * 64\n"
            "h1 = hashlib.sha256(f'{g}:evt1'.encode()).hexdigest()\n"
            "h2 = hashlib.sha256(f'{h1}:evt2'.encode()).hexdigest()\n"
            "chain = [{'prev': g, 'payload': 'evt1', 'hash': h1}, {'prev': h1, 'payload': 'evt2', 'hash': h2}]\n"
            "assert verify_chain(chain, g) == (True, 2)\n"
            "tampered = [chain[0], {'prev': h1, 'payload': 'evtX', 'hash': h2}]\n"
            "assert verify_chain(tampered, g) == (False, 1)\n"
        ),
    },
]

# Category 4: Unit-test failure diagnosis (10 distinct tasks; real tracebacks injected live by curate_m53.py)
TEST_DIAGNOSIS_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m53_pydiag_001",
        "group_id": "pydiag_keyerror_lookup",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["test_diagnosis", "keyerror"],
        "is_replay_candidate": False,
        "problem": "Diagnose the unit-test failure in `get_timeout(cfg)` and return a safe repair defaulting to 30.",
        "expected_behavior": "Returns positive int timeout from `cfg['timeout']`, or 30 when missing/None.",
        "diagnosis": "Direct subscript `cfg['timeout']` raises KeyError when optional key is absent.",
        "buggy_code": (
            "def get_timeout(cfg: dict) -> int:\n"
            "    return cfg['timeout']\n"
        ),
        "repaired_code": (
            "def get_timeout(cfg: dict) -> int:\n"
            "    val = cfg.get('timeout')\n"
            "    return 30 if val is None else int(val)\n"
        ),
        "test_code": (
            "assert get_timeout({'timeout': 60}) == 60\n"
            "assert get_timeout({}) == 30\n"
            "assert get_timeout({'timeout': None}) == 30\n"
        ),
    },
    {
        "task_id": "m53_pydiag_002",
        "group_id": "pydiag_none_strip",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["test_diagnosis", "attribute_error"],
        "is_replay_candidate": False,
        "problem": "Diagnose the failure in `clean_name(raw)` when `raw` is None.",
        "expected_behavior": "Strips whitespace and lowercases strings; returns `''` for None.",
        "diagnosis": "Calling `.strip()` on None raises AttributeError.",
        "buggy_code": (
            "def clean_name(raw: str | None) -> str:\n"
            "    return raw.strip().lower()\n"
        ),
        "repaired_code": (
            "def clean_name(raw: str | None) -> str:\n"
            "    return '' if raw is None else raw.strip().lower()\n"
        ),
        "test_code": (
            "assert clean_name('  Alice ') == 'alice'\n"
            "assert clean_name(None) == ''\n"
        ),
    },
    {
        "task_id": "m53_pydiag_003",
        "group_id": "pydiag_sort_case_insensitive",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["test_diagnosis", "sorting"],
        "is_replay_candidate": False,
        "problem": "Diagnose why `sort_labels(['beta', 'Alpha', 'gamma'])` fails alphabetical order expectation.",
        "expected_behavior": "Sorts case-insensitively while preserving original casing.",
        "diagnosis": "ASCII lexicographic sort places uppercase `'Alpha'` correctly here, wait `'beta'` vs `'Alpha'` fails when `'alpha'` vs `'Beta'` appears; use `key=str.lower`.",
        "buggy_code": (
            "def sort_labels(labels: list[str]) -> list[str]:\n"
            "    return sorted(labels)\n"
        ),
        "repaired_code": (
            "def sort_labels(labels: list[str]) -> list[str]:\n"
            "    return sorted(labels, key=str.lower)\n"
        ),
        "test_code": (
            "assert sort_labels(['alpha', 'Beta', 'charlie']) == ['alpha', 'Beta', 'charlie']\n"
            "assert sort_labels(['z', 'A', 'm']) == ['A', 'm', 'z']\n"
        ),
    },
    {
        "task_id": "m53_pydiag_004",
        "group_id": "pydiag_int_div_ceil",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["test_diagnosis", "pagination"],
        "is_replay_candidate": False,
        "problem": "Diagnose why `page_count(total_items, page_size)` undercounts partial last pages.",
        "expected_behavior": "Returns ceiling division `ceil(total_items / page_size)`, or 0 if `total_items == 0`.",
        "diagnosis": "Floor division `//` drops remainder items on incomplete final page.",
        "buggy_code": (
            "def page_count(total_items: int, page_size: int) -> int:\n"
            "    return total_items // page_size\n"
        ),
        "repaired_code": (
            "def page_count(total_items: int, page_size: int) -> int:\n"
            "    if page_size <= 0:\n"
            "        raise ValueError('page_size must be positive')\n"
            "    if total_items <= 0:\n"
            "        return 0\n"
            "    return (total_items + page_size - 1) // page_size\n"
        ),
        "test_code": (
            "assert page_count(10, 3) == 4\n"
            "assert page_count(9, 3) == 3\n"
            "assert page_count(0, 5) == 0\n"
        ),
    },
    {
        "task_id": "m53_pydiag_005",
        "group_id": "pydiag_join_non_str",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["test_diagnosis", "type_error"],
        "is_replay_candidate": False,
        "problem": "Diagnose TypeError in `join_ids(ids)` when list contains integers.",
        "expected_behavior": "Converts each element to string and joins with commas.",
        "diagnosis": "`','.join(ids)` requires every item to be `str`.",
        "buggy_code": (
            "def join_ids(ids: list) -> str:\n"
            "    return ','.join(ids)\n"
        ),
        "repaired_code": (
            "def join_ids(ids: list) -> str:\n"
            "    return ','.join(str(x) for x in ids)\n"
        ),
        "test_code": (
            "assert join_ids([1, 2, 3]) == '1,2,3'\n"
            "assert join_ids(['a', 2]) == 'a,2'\n"
            "assert join_ids([]) == ''\n"
        ),
    },
    {
        "task_id": "m53_pydiag_006",
        "group_id": "pydiag_max_empty_list",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["test_diagnosis", "value_error"],
        "is_replay_candidate": False,
        "problem": "Diagnose ValueError in `highest_score(scores)` when `scores` is empty.",
        "expected_behavior": "Returns maximum score or `None` when list is empty.",
        "diagnosis": "Built-in `max([])` raises ValueError without a default.",
        "buggy_code": (
            "def highest_score(scores: list[int]):\n"
            "    return max(scores)\n"
        ),
        "repaired_code": (
            "def highest_score(scores: list[int]):\n"
            "    return max(scores, default=None)\n"
        ),
        "test_code": (
            "assert highest_score([4, 9, 2]) == 9\n"
            "assert highest_score([]) is None\n"
        ),
    },
    {
        "task_id": "m53_pydiag_007",
        "group_id": "pydiag_set_json_encode",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["test_diagnosis", "json", "type_error"],
        "is_replay_candidate": False,
        "problem": "Diagnose TypeError in `encode_tags(tags)` when `tags` is a Python `set`.",
        "expected_behavior": "Serializes unique tags deterministically as a sorted JSON array.",
        "diagnosis": "`json.dumps` cannot serialize `set` objects directly.",
        "buggy_code": (
            "import json\n"
            "def encode_tags(tags: set[str]) -> str:\n"
            "    return json.dumps(tags)\n"
        ),
        "repaired_code": (
            "import json\n"
            "def encode_tags(tags: set[str]) -> str:\n"
            "    return json.dumps(sorted(tags))\n"
        ),
        "test_code": (
            "assert encode_tags({'b', 'a'}) == '[\"a\", \"b\"]'\n"
            "assert encode_tags(set()) == '[]'\n"
        ),
    },
    {
        "task_id": "m53_pydiag_008",
        "group_id": "pydiag_generator_exhaust",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["test_diagnosis", "iterators"],
        "is_replay_candidate": True,
        "problem": "Diagnose why `min_max_pair(nums)` fails when passed a generator expression.",
        "expected_behavior": "Returns `(min, max)` in a single materialization/pass; raises ValueError if empty.",
        "diagnosis": "`min(nums)` exhausts the generator before `max(nums)` runs.",
        "buggy_code": (
            "def min_max_pair(nums):\n"
            "    return (min(nums), max(nums))\n"
        ),
        "repaired_code": (
            "def min_max_pair(nums):\n"
            "    items = list(nums)\n"
            "    if not items:\n"
            "        raise ValueError('empty sequence')\n"
            "    return (min(items), max(items))\n"
        ),
        "test_code": (
            "assert min_max_pair(x for x in [3, 1, 5]) == (1, 5)\n"
            "assert min_max_pair([7]) == (7, 7)\n"
        ),
    },
    {
        "task_id": "m53_pydiag_009",
        "group_id": "pydiag_url_rstrip_slash",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["test_diagnosis", "strings"],
        "is_replay_candidate": False,
        "problem": "Diagnose why `strip_py_suffix('appy.py')` corrupts the filename stem.",
        "expected_behavior": "Removes only exact trailing `.py` suffix once.",
        "diagnosis": "`rstrip('.py')` strips any trailing char in `{'.', 'p', 'y'}`, not the literal suffix.",
        "buggy_code": (
            "def strip_py_suffix(name: str) -> str:\n"
            "    return name.rstrip('.py')\n"
        ),
        "repaired_code": (
            "def strip_py_suffix(name: str) -> str:\n"
            "    return name.removesuffix('.py')\n"
        ),
        "test_code": (
            "assert strip_py_suffix('appy.py') == 'appy'\n"
            "assert strip_py_suffix('copy.py') == 'copy'\n"
            "assert strip_py_suffix('main.ts') == 'main.ts'\n"
        ),
    },
    {
        "task_id": "m53_pydiag_010",
        "group_id": "pydiag_deepcopy_config",
        "category": "unit_test_failure_diagnosis",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["test_diagnosis", "copy", "mutation"],
        "is_replay_candidate": False,
        "problem": "Diagnose why `with_flag(base_cfg, flag)` unexpectedly mutates caller's nested `flags` list.",
        "expected_behavior": "Returns a new config dict containing `flag` without modifying `base_cfg`.",
        "diagnosis": "Shallow `dict.copy()` shares the nested `flags` list reference.",
        "buggy_code": (
            "def with_flag(base_cfg: dict, flag: str) -> dict:\n"
            "    out = base_cfg.copy()\n"
            "    out.setdefault('flags', []).append(flag)\n"
            "    return out\n"
        ),
        "repaired_code": (
            "import copy\n"
            "def with_flag(base_cfg: dict, flag: str) -> dict:\n"
            "    out = copy.deepcopy(base_cfg)\n"
            "    out.setdefault('flags', []).append(flag)\n"
            "    return out\n"
        ),
        "test_code": (
            "orig = {'flags': ['a']}\n"
            "updated = with_flag(orig, 'b')\n"
            "assert orig == {'flags': ['a']}\n"
            "assert updated == {'flags': ['a', 'b']}\n"
        ),
    },
]

# Category 5: Regression prevention (8 distinct tasks; tagged 'regression_prevention', mapped to M5.2 task_type)
REGRESSION_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m53_pyreg_001",
        "group_id": "pyreg_unicode_length_hash",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["regression_prevention", "utf8", "hashing"],
        "is_replay_candidate": True,
        "problem": "Regression guard: `content_byte_len(text)` passes ASCII checks but undercounts Thai/emoji UTF-8 bytes.",
        "expected_behavior": "Returns UTF-8 encoded byte length matching disk size.",
        "diagnosis": "`len(text)` counts Unicode code points instead of UTF-8 bytes.",
        "buggy_code": (
            "def content_byte_len(text: str) -> int:\n"
            "    return len(text)\n"
        ),
        "repaired_code": (
            "def content_byte_len(text: str) -> int:\n"
            "    return len(text.encode('utf-8'))\n"
        ),
        "test_code": (
            "assert content_byte_len('abc') == 3\n"
            "assert content_byte_len('กข') == 6\n"
            "assert content_byte_len('🚀') == 4\n"
        ),
    },
    {
        "task_id": "m53_pyreg_002",
        "group_id": "pyreg_dedup_case_norm",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["regression_prevention", "normalization", "email"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `normalize_owner(email)` must strip spaces and lowercase so duplicate owner namespaces cannot split.",
        "expected_behavior": "Trims outer whitespace and lowercases email/subject identifier.",
        "diagnosis": "Skipping `.strip().lower()` allows `'User@X.com '` to create a separate namespace.",
        "buggy_code": (
            "def normalize_owner(owner: str) -> str:\n"
            "    return owner\n"
        ),
        "repaired_code": (
            "def normalize_owner(owner: str) -> str:\n"
            "    return owner.strip().lower()\n"
        ),
        "test_code": (
            "assert normalize_owner('alice@example.com') == 'alice@example.com'\n"
            "assert normalize_owner('  Alice@Example.COM ') == 'alice@example.com'\n"
        ),
    },
    {
        "task_id": "m53_pyreg_003",
        "group_id": "pyreg_manifest_path_escape",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["regression_prevention", "security", "manifest"],
        "is_replay_candidate": True,
        "problem": "Regression guard: `is_safe_manifest_entry(rel_path)` must reject `../` escapes and absolute paths.",
        "expected_behavior": "Accepts clean relative paths and rejects absolute, empty, or parent-traversing paths.",
        "diagnosis": "Checking only `'..' in rel_path` fails on absolute paths like `/etc/passwd` and false-positives on `a..b.txt`.",
        "buggy_code": (
            "def is_safe_manifest_entry(rel_path: str) -> bool:\n"
            "    return '..' not in rel_path\n"
        ),
        "repaired_code": (
            "from pathlib import PurePosixPath\n"
            "def is_safe_manifest_entry(rel_path: str) -> bool:\n"
            "    if not rel_path or '\\x00' in rel_path:\n"
            "        return False\n"
            "    p = PurePosixPath(rel_path)\n"
            "    return (not p.is_absolute()) and ('..' not in p.parts)\n"
        ),
        "test_code": (
            "assert is_safe_manifest_entry('src/app.py') is True\n"
            "assert is_safe_manifest_entry('notes/v1..v2.txt') is True\n"
            "assert is_safe_manifest_entry('../secret.txt') is False\n"
            "assert is_safe_manifest_entry('/etc/passwd') is False\n"
        ),
    },
    {
        "task_id": "m53_pyreg_004",
        "group_id": "pyreg_status_whitelist",
        "category": "regression_prevention",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["regression_prevention", "validation", "status"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `validate_status(status)` must reject unknown statuses like `'FAKE_OK'` or lowercase `'pass'`.",
        "expected_behavior": "Accepts only exact canonical statuses PASS/FAILED/BLOCKED/UNVERIFIED/NOT RUN/PREPARED.",
        "diagnosis": "Substring match or truthiness check accepts invented status strings.",
        "buggy_code": (
            "def validate_status(status: str) -> bool:\n"
            "    return 'PASS' in status or bool(status)\n"
        ),
        "repaired_code": (
            "ALLOWED = {'PASS', 'FAILED', 'BLOCKED', 'UNVERIFIED', 'NOT RUN', 'PREPARED'}\n"
            "def validate_status(status: str) -> bool:\n"
            "    return status in ALLOWED\n"
        ),
        "test_code": (
            "assert validate_status('PASS') is True\n"
            "assert validate_status('BLOCKED') is True\n"
            "assert validate_status('FAKE_OK') is False\n"
            "assert validate_status('pass') is False\n"
        ),
    },
    {
        "task_id": "m53_pyreg_005",
        "group_id": "pyreg_loss_only_guard",
        "category": "regression_prevention",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["regression_prevention", "evaluation", "ml_safety"],
        "is_replay_candidate": True,
        "problem": "Regression guard: `accept_model_update(loss_improved, eval_improved, regressed)` must never approve based on loss alone.",
        "expected_behavior": "Returns True only when `eval_improved` is True and `regressed` is False.",
        "diagnosis": "Accepting when `loss_improved or eval_improved` allows regressed models to pass.",
        "buggy_code": (
            "def accept_model_update(loss_improved: bool, eval_improved: bool, regressed: bool) -> bool:\n"
            "    return loss_improved or eval_improved\n"
        ),
        "repaired_code": (
            "def accept_model_update(loss_improved: bool, eval_improved: bool, regressed: bool) -> bool:\n"
            "    return bool(eval_improved and not regressed)\n"
        ),
        "test_code": (
            "assert accept_model_update(True, True, False) is True\n"
            "assert accept_model_update(True, False, False) is False\n"
            "assert accept_model_update(True, True, True) is False\n"
        ),
    },
    {
        "task_id": "m53_pyreg_006",
        "group_id": "pyreg_lkg_immutable",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["regression_prevention", "checkpoints", "safety"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `can_write_checkpoint(existing_slots, target_slot, is_lkg)` must refuse overwriting an existing `last_known_good` slot.",
        "expected_behavior": "Blocks overwrite only when `is_lkg` and `target_slot` already exists.",
        "diagnosis": "Always returning True risks overwriting the rollback checkpoint with a broken candidate.",
        "buggy_code": (
            "def can_write_checkpoint(existing_slots: set[str], target_slot: str, is_lkg: bool) -> bool:\n"
            "    return bool(target_slot)\n"
        ),
        "repaired_code": (
            "def can_write_checkpoint(existing_slots: set[str], target_slot: str, is_lkg: bool) -> bool:\n"
            "    if not target_slot:\n"
            "        return False\n"
            "    if is_lkg and target_slot in existing_slots:\n"
            "        return False\n"
            "    return True\n"
        ),
        "test_code": (
            "assert can_write_checkpoint({'step_1'}, 'step_2', False) is True\n"
            "assert can_write_checkpoint({'step_1'}, 'last_known_good', True) is False if 'last_known_good' in {'step_1'} else True\n"
            "assert can_write_checkpoint({'last_known_good'}, 'last_known_good', True) is False\n"
        ),
    },
    {
        "task_id": "m53_pyreg_007",
        "group_id": "pyreg_arch_compat_check",
        "category": "regression_prevention",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_executable_suite",
        "tags": ["regression_prevention", "compatibility", "checkpoints"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `configs_compatible(ckpt_family, ckpt_layers, target_family, target_layers)` must reject 85M vs 1B family or layer mismatch.",
        "expected_behavior": "Returns True iff both compatibility family and layer count match exactly.",
        "diagnosis": "Checking only `ckpt_family` ignores architecture layer-count mismatch.",
        "buggy_code": (
            "def configs_compatible(ckpt_family: str, ckpt_layers: int, target_family: str, target_layers: int) -> bool:\n"
            "    return ckpt_family == target_family\n"
        ),
        "repaired_code": (
            "def configs_compatible(ckpt_family: str, ckpt_layers: int, target_family: str, target_layers: int) -> bool:\n"
            "    return (ckpt_family == target_family) and (ckpt_layers == target_layers)\n"
        ),
        "test_code": (
            "assert configs_compatible('zyrquen-native-v1', 12, 'zyrquen-native-v1', 12) is True\n"
            "assert configs_compatible('zyrquen-native-v1', 12, 'zyrquen-native-v2', 24) is False\n"
            "assert configs_compatible('zyrquen-native-v1', 12, 'zyrquen-native-v1', 24) is False\n"
        ),
    },
    {
        "task_id": "m53_pyreg_008",
        "group_id": "pyreg_timeout_clamp_positive",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_executable_suite",
        "tags": ["regression_prevention", "worker", "limits"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `normalize_timeout_ms(requested, min_ms=1000, max_ms=120000)` must enforce bounds and reject non-positive values via clamping.",
        "expected_behavior": "Clamps integer timeout into `[min_ms, max_ms]`, defaulting None to 30000.",
        "diagnosis": "Passing `0` or `99999999` bypasses worker timeout limits.",
        "buggy_code": (
            "def normalize_timeout_ms(requested: int | None, min_ms: int = 1000, max_ms: int = 120000) -> int:\n"
            "    return 30000 if requested is None else requested\n"
        ),
        "repaired_code": (
            "def normalize_timeout_ms(requested: int | None, min_ms: int = 1000, max_ms: int = 120000) -> int:\n"
            "    raw = 30000 if requested is None else requested\n"
            "    return max(min_ms, min(max_ms, raw))\n"
        ),
        "test_code": (
            "assert normalize_timeout_ms(None) == 30000\n"
            "assert normalize_timeout_ms(0) == 1000\n"
            "assert normalize_timeout_ms(9999999) == 120000\n"
            "assert normalize_timeout_ms(15000) == 15000\n"
        ),
    },
]

# Deliberate negative / quarantine audit fixtures (must NEVER enter VERIFIED dataset!)
DELIBERATE_FAILED_PYTHON: list[dict[str, Any]] = [
    {
        "task_id": "m53_fail_001",
        "group_id": "fail_syntax_valid_wrong_logic",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_negative_verification_audit",
        "tags": ["negative_audit", "syntax_only_not_verified"],
        "problem": "Implement `double_sum(nums)` returning twice the sum of `nums`.",
        "expected_behavior": "Returns `2 * sum(nums)`.",
        "buggy_code": "def double_sum(nums):\n    return 0\n",
        "repaired_code": "def double_sum(nums):\n    return sum(nums) + 1\n",  # Syntactically valid, WRONG logic!
        "test_code": "assert double_sum([1, 2, 3]) == 12\n",
    },
    {
        "task_id": "m53_fail_002",
        "group_id": "fail_zero_div_unfixed",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "curated_negative_verification_audit",
        "tags": ["negative_audit", "failing_unit_test"],
        "problem": "Implement `mean(vals)` returning 0.0 for empty list.",
        "expected_behavior": "Returns arithmetic mean or 0.0 when empty.",
        "target_code": "def mean(vals):\n    return sum(vals) / len(vals)\n",  # Syntax valid, FAILS empty case!
        "test_code": "assert mean([2, 4]) == 3.0\nassert mean([]) == 0.0\n",
    },
    {
        "task_id": "m53_fail_003",
        "group_id": "fail_syntax_error_patch",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_negative_verification_audit",
        "tags": ["negative_audit", "syntax_error"],
        "problem": "Fix `is_even(n)`.",
        "expected_behavior": "Returns True if n is even.",
        "buggy_code": "def is_even(n):\n    return n % 2 == 1\n",
        "repaired_code": "def is_even(n):\n    return n % 2 == 0)\n",  # SyntaxError!
        "test_code": "assert is_even(2) is True\nassert is_even(3) is False\n",
    },
    {
        "task_id": "m53_fail_004",
        "group_id": "fail_regression_unfixed",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_negative_verification_audit",
        "tags": ["negative_audit", "regression_missed"],
        "problem": "Regression: fix `safe_abs_diff(a, b)` for negative numbers.",
        "expected_behavior": "Returns non-negative distance `abs(a - b)`.",
        "buggy_code": "def safe_abs_diff(a, b):\n    return a - b\n",
        "repaired_code": "def safe_abs_diff(a, b):\n    return a - b\n",  # Does not fix bug!
        "test_code": "assert safe_abs_diff(5, 2) == 3\nassert safe_abs_diff(2, 5) == 3\n",
    },
]

DELIBERATE_UNVERIFIED_PYTHON: list[dict[str, Any]] = [
    {
        "task_id": "m53_unver_001",
        "group_id": "unver_missing_test_harness",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "unverified_candidate_queue",
        "tags": ["quarantine", "no_test_harness"],
        "problem": "Write a helper to query an external payment webhook and reconcile settlements.",
        "expected_behavior": "Unknown — no test harness or mock specification supplied.",
        "target_code": "def reconcile():\n    return True\n",
        "test_code": "",  # Missing verification harness!
    },
    {
        "task_id": "m53_unver_002",
        "group_id": "unver_model_output_source",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "unverified_model_output",
        "tags": ["quarantine", "forbidden_source"],
        "problem": "Repair cache invalidation race across distributed Redis nodes.",
        "expected_behavior": "No reproducible integration test available in this container.",
        "buggy_code": "def invalidate(k):\n    pass\n",
        "repaired_code": "def invalidate(k):\n    return True\n",
        "test_code": "",
    },
    {
        "task_id": "m53_unver_003",
        "group_id": "unver_raw_chunk",
        "category": "python_function_implementation",
        "task_type": "python_code_gen",
        "source": "random_repo_chunk",
        "tags": ["quarantine", "forbidden_source"],
        "problem": "Raw copied fragment with no expected behavior.",
        "expected_behavior": "Undefined.",
        "target_code": "x = 42\n",
        "test_code": "",
    },
]
