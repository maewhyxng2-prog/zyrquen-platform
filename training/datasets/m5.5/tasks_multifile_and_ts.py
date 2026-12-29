"""M5.5 Deep engineering tasks:
- 18 multi-file Python repair tasks (isolated temp package, real unittest before/after + unified diff)
- 18 live-executed TypeScript / workflowEngine runtime diagnosis tasks (real read-only npx tsx probes)
- Deliberate FAILED and UNVERIFIED audit cases proving strict verification gates
"""
from __future__ import annotations

from typing import Any

# 18 genuinely distinct multi-file Python repair tasks
MULTIFILE_PYTHON_M55: list[dict[str, Any]] = [
    {
        "task_id": "m55_mfpy_001",
        "group_id": "m55_mfpy_pricing_tax_discount",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "bug_repair", "pricing"],
        "is_replay_candidate": True,
        "problem": "Multi-file repair: `pricing/totals.py` applies tax before subtracting discount instead of taxing the discounted subtotal (see `pricing/rules.py`).",
        "expected_behavior": "`compute_total(100, discount=20, tax_rate=0.1)` returns `88.0`.",
        "files_buggy": {
            "pricing/__init__.py": "",
            "pricing/rules.py": "def apply_discount(subtotal: float, discount: float) -> float:\n    return max(0.0, subtotal - discount)\n",
            "pricing/totals.py": (
                "from pricing.rules import apply_discount\n"
                "def compute_total(subtotal: float, discount: float, tax_rate: float) -> float:\n"
                "    taxed = subtotal * (1.0 + tax_rate)\n"
                "    return round(apply_discount(taxed, discount), 2)\n"
            ),
            "test_pricing.py": (
                "import unittest\n"
                "from pricing.totals import compute_total\n"
                "class TestPricing(unittest.TestCase):\n"
                "    def test_discount_before_tax(self):\n"
                "        self.assertEqual(compute_total(100.0, 20.0, 0.10), 88.0)\n"
                "    def test_discount_exceeds_subtotal(self):\n"
                "        self.assertEqual(compute_total(10.0, 50.0, 0.10), 0.0)\n"
            ),
        },
        "patch_files": {
            "pricing/totals.py": (
                "from pricing.rules import apply_discount\n"
                "def compute_total(subtotal: float, discount: float, tax_rate: float) -> float:\n"
                "    discounted = apply_discount(subtotal, discount)\n"
                "    return round(discounted * (1.0 + tax_rate), 2)\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_002",
        "group_id": "m55_mfpy_manifest_hash_check",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "integrity", "sha256"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `manifest/checker.py` forgets to lowercase expected digest from `manifest/parser.py`, breaking uppercase SHA-256 verification.",
        "expected_behavior": "Case-insensitive exact SHA-256 verification returns True for matching uppercase/lowercase digests.",
        "files_buggy": {
            "manifest/__init__.py": "",
            "manifest/parser.py": "def parse_line(line: str) -> tuple[str, str]:\n    digest, name = line.strip().split(None, 1)\n    return digest.strip(), name.strip()\n",
            "manifest/checker.py": (
                "from manifest.parser import parse_line\n"
                "def verify_line(line: str, actual_hex: str) -> bool:\n"
                "    expected, _ = parse_line(line)\n"
                "    return expected == actual_hex\n"
            ),
            "test_manifest.py": (
                "import unittest\n"
                "from manifest.checker import verify_line\n"
                "class TestManifest(unittest.TestCase):\n"
                "    def test_case_insensitive_digest(self):\n"
                "        self.assertTrue(verify_line('AABB  file.py', 'aabb'))\n"
                "    def test_mismatch(self):\n"
                "        self.assertFalse(verify_line('AABB  file.py', 'ccdd'))\n"
            ),
        },
        "patch_files": {
            "manifest/checker.py": (
                "from manifest.parser import parse_line\n"
                "def verify_line(line: str, actual_hex: str) -> bool:\n"
                "    expected, _ = parse_line(line)\n"
                "    return bool(expected) and expected.lower() == actual_hex.strip().lower()\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_003",
        "group_id": "m55_mfpy_quota_tracker_refund",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "quota", "state"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `quota/ledger.py` allows `release()` to push `used` negative, corrupting `quota/service.py` remaining calculation.",
        "expected_behavior": "`release()` clamps `used` at `0` so remaining never exceeds limit.",
        "files_buggy": {
            "quota/__init__.py": "",
            "quota/ledger.py": (
                "class Ledger:\n"
                "    def __init__(self, limit: int):\n"
                "        self.limit = limit\n"
                "        self.used = 0\n"
                "    def consume(self, n: int) -> bool:\n"
                "        if self.used + n > self.limit:\n"
                "            return False\n"
                "        self.used += n\n"
                "        return True\n"
                "    def release(self, n: int) -> None:\n"
                "        self.used -= n\n"
            ),
            "quota/service.py": "from quota.ledger import Ledger\ndef remaining(ledger: Ledger) -> int:\n    return ledger.limit - ledger.used\n",
            "test_quota.py": (
                "import unittest\n"
                "from quota.ledger import Ledger\n"
                "from quota.service import remaining\n"
                "class TestQuota(unittest.TestCase):\n"
                "    def test_release_clamp_zero(self):\n"
                "        lg = Ledger(10)\n"
                "        lg.consume(3)\n"
                "        lg.release(5)\n"
                "        self.assertEqual(remaining(lg), 10)\n"
            ),
        },
        "patch_files": {
            "quota/ledger.py": (
                "class Ledger:\n"
                "    def __init__(self, limit: int):\n"
                "        self.limit = limit\n"
                "        self.used = 0\n"
                "    def consume(self, n: int) -> bool:\n"
                "        if self.used + n > self.limit:\n"
                "            return False\n"
                "        self.used += n\n"
                "        return True\n"
                "    def release(self, n: int) -> None:\n"
                "        self.used = max(0, self.used - max(0, n))\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_004",
        "group_id": "m55_mfpy_auth_scope_match",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "auth", "scopes"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `authz/guard.py` checks substring containment instead of exact tokenized scopes from `authz/scopes.py`.",
        "expected_behavior": "`'admin_readonly'` does NOT satisfy required `'admin'` scope.",
        "files_buggy": {
            "authz/__init__.py": "",
            "authz/scopes.py": "def parse_scopes(raw: str) -> set[str]:\n    return set(raw.split())\n",
            "authz/guard.py": (
                "def has_scope(raw_scopes: str, required: str) -> bool:\n"
                "    return required in raw_scopes\n"
            ),
            "test_authz.py": (
                "import unittest\n"
                "from authz.guard import has_scope\n"
                "class TestAuthz(unittest.TestCase):\n"
                "    def test_no_substring_bypass(self):\n"
                "        self.assertFalse(has_scope('openid admin_readonly', 'admin'))\n"
                "        self.assertTrue(has_scope('openid admin', 'admin'))\n"
            ),
        },
        "patch_files": {
            "authz/guard.py": (
                "from authz.scopes import parse_scopes\n"
                "def has_scope(raw_scopes: str, required: str) -> bool:\n"
                "    return required in parse_scopes(raw_scopes)\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_005",
        "group_id": "m55_mfpy_scheduler_dep_skip",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "scheduler", "dag"],
        "is_replay_candidate": True,
        "problem": "Multi-file repair: `sched/runner.py` blocks downstream tasks when an upstream task is `'skipped'`, disagreeing with `sched/states.py`.",
        "expected_behavior": "Both `'succeeded'` and `'skipped'` satisfy dependency readiness.",
        "files_buggy": {
            "sched/__init__.py": "",
            "sched/states.py": "TERMINAL_OK = {'succeeded', 'skipped'}\n",
            "sched/runner.py": (
                "def ready_tasks(tasks: list[dict]) -> list[str]:\n"
                "    by_id = {t['id']: t['state'] for t in tasks}\n"
                "    return [t['id'] for t in tasks if t['state'] == 'pending' and all(by_id.get(d) == 'succeeded' for d in t['deps'])]\n"
            ),
            "test_sched.py": (
                "import unittest\n"
                "from sched.runner import ready_tasks\n"
                "class TestSched(unittest.TestCase):\n"
                "    def test_skipped_dep_unblocks(self):\n"
                "        ts = [{'id': 'a', 'state': 'skipped', 'deps': []}, {'id': 'b', 'state': 'pending', 'deps': ['a']}]\n"
                "        self.assertEqual(ready_tasks(ts), ['b'])\n"
            ),
        },
        "patch_files": {
            "sched/runner.py": (
                "from sched.states import TERMINAL_OK\n"
                "def ready_tasks(tasks: list[dict]) -> list[str]:\n"
                "    by_id = {t['id']: t['state'] for t in tasks}\n"
                "    return [t['id'] for t in tasks if t['state'] == 'pending' and all(by_id.get(d) in TERMINAL_OK for d in t['deps'])]\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_006",
        "group_id": "m55_mfpy_log_redact_pipeline",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "logging", "security"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `loggingx/emitter.py` emits raw lines instead of piping through `loggingx/redact.py`.",
        "expected_behavior": "Emitted lines always mask Bearer tokens.",
        "files_buggy": {
            "loggingx/__init__.py": "",
            "loggingx/redact.py": "import re\ndef redact(s: str) -> str:\n    return re.sub(r'(Bearer\\s+)\\S+', r'\\1[REDACTED]', s, flags=re.I)\n",
            "loggingx/emitter.py": "def format_event(msg: str) -> str:\n    return f'[LOG] {msg}'\n",
            "test_loggingx.py": (
                "import unittest\n"
                "from loggingx.emitter import format_event\n"
                "class TestLog(unittest.TestCase):\n"
                "    def test_bearer_redacted(self):\n"
                "        out = format_event('Authorization: Bearer secret_demo')\n"
                "        self.assertNotIn('secret_demo', out)\n"
                "        self.assertIn('[REDACTED]', out)\n"
            ),
        },
        "patch_files": {
            "loggingx/emitter.py": "from loggingx.redact import redact\ndef format_event(msg: str) -> str:\n    return f'[LOG] {redact(msg)}'\n",
        },
    },
    {
        "task_id": "m55_mfpy_007",
        "group_id": "m55_mfpy_paginate_offset_calc",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "pagination", "api"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `pager/query.py` uses 0-based offset math with 1-based page numbers from `pager/params.py`.",
        "expected_behavior": "Page 1 returns the first `page_size` items; page 2 returns the next slice.",
        "files_buggy": {
            "pager/__init__.py": "",
            "pager/params.py": "def normalize_page(page: int) -> int:\n    return max(1, page)\n",
            "pager/query.py": (
                "from pager.params import normalize_page\n"
                "def slice_page(items: list[int], page: int, size: int) -> list[int]:\n"
                "    p = normalize_page(page)\n"
                "    start = p * size\n"
                "    return items[start:start + size]\n"
            ),
            "test_pager.py": (
                "import unittest\n"
                "from pager.query import slice_page\n"
                "class TestPager(unittest.TestCase):\n"
                "    def test_first_and_second(self):\n"
                "        self.assertEqual(slice_page([1, 2, 3, 4, 5], 1, 2), [1, 2])\n"
                "        self.assertEqual(slice_page([1, 2, 3, 4, 5], 2, 2), [3, 4])\n"
            ),
        },
        "patch_files": {
            "pager/query.py": (
                "from pager.params import normalize_page\n"
                "def slice_page(items: list[int], page: int, size: int) -> list[int]:\n"
                "    p = normalize_page(page)\n"
                "    start = (p - 1) * size\n"
                "    return items[start:start + size]\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_008",
        "group_id": "m55_mfpy_config_layer_precedence",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "config", "precedence"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `cfgmod/loader.py` merges `env` below `defaults` instead of `defaults < file < env`.",
        "expected_behavior": "Environment variables override file config, which overrides defaults.",
        "files_buggy": {
            "cfgmod/__init__.py": "",
            "cfgmod/defaults.py": "BASE = {'timeout': 10, 'mode': 'dev', 'retries': 2}\n",
            "cfgmod/loader.py": (
                "from cfgmod.defaults import BASE\n"
                "def load(file_cfg: dict, env_cfg: dict) -> dict:\n"
                "    return {**env_cfg, **file_cfg, **BASE}\n"
            ),
            "test_cfgmod.py": (
                "import unittest\n"
                "from cfgmod.loader import load\n"
                "class TestCfg(unittest.TestCase):\n"
                "    def test_precedence(self):\n"
                "        self.assertEqual(load({'timeout': 20, 'mode': 'prod'}, {'timeout': 30}), {'timeout': 30, 'mode': 'prod', 'retries': 2})\n"
            ),
        },
        "patch_files": {
            "cfgmod/loader.py": (
                "from cfgmod.defaults import BASE\n"
                "def load(file_cfg: dict, env_cfg: dict) -> dict:\n"
                "    return {**BASE, **file_cfg, **env_cfg}\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_009",
        "group_id": "m55_mfpy_metrics_error_rate",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "metrics", "division"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `obs/summary.py` divides by `total` without guarding zero count from `obs/counters.py`.",
        "expected_behavior": "Returns `0.0` error rate when total requests equal 0.",
        "files_buggy": {
            "obs/__init__.py": "",
            "obs/counters.py": "def totals(events: list[bool]) -> tuple[int, int]:\n    return len(events), sum(1 for ok in events if not ok)\n",
            "obs/summary.py": (
                "from obs.counters import totals\n"
                "def error_rate(events: list[bool]) -> float:\n"
                "    total, failed = totals(events)\n"
                "    return round(failed / total, 4)\n"
            ),
            "test_obs.py": (
                "import unittest\n"
                "from obs.summary import error_rate\n"
                "class TestObs(unittest.TestCase):\n"
                "    def test_empty(self):\n"
                "        self.assertEqual(error_rate([]), 0.0)\n"
                "    def test_quarter(self):\n"
                "        self.assertEqual(error_rate([True, True, True, False]), 0.25)\n"
            ),
        },
        "patch_files": {
            "obs/summary.py": (
                "from obs.counters import totals\n"
                "def error_rate(events: list[bool]) -> float:\n"
                "    total, failed = totals(events)\n"
                "    if total == 0:\n"
                "        return 0.0\n"
                "    return round(failed / total, 4)\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_010",
        "group_id": "m55_mfpy_path_join_confinement",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "security", "path_traversal"],
        "is_replay_candidate": True,
        "problem": "Multi-file repair: `fsutil/reader.py` skips calling `fsutil/guard.py`, permitting `../` reads.",
        "expected_behavior": "Raises ValueError on any escaping relative path.",
        "files_buggy": {
            "fsutil/__init__.py": "",
            "fsutil/guard.py": (
                "from pathlib import Path\n"
                "def resolve_safe(root: Path, rel: str) -> Path:\n"
                "    root_r = root.resolve()\n"
                "    cand = (root_r / rel).resolve()\n"
                "    cand.relative_to(root_r)\n"
                "    return cand\n"
            ),
            "fsutil/reader.py": (
                "from pathlib import Path\n"
                "def target_path(root: Path, rel: str) -> Path:\n"
                "    return root / rel\n"
            ),
            "test_fsutil.py": (
                "import tempfile, unittest\n"
                "from pathlib import Path\n"
                "from fsutil.reader import target_path\n"
                "class TestFsutil(unittest.TestCase):\n"
                "    def test_blocks_escape(self):\n"
                "        with tempfile.TemporaryDirectory() as td:\n"
                "            with self.assertRaises(ValueError):\n"
                "                target_path(Path(td), '../outside.txt')\n"
            ),
        },
        "patch_files": {
            "fsutil/reader.py": (
                "from pathlib import Path\n"
                "from fsutil.guard import resolve_safe\n"
                "def target_path(root: Path, rel: str) -> Path:\n"
                "    return resolve_safe(root, rel)\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_011",
        "group_id": "m55_mfpy_split_group_atomic",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "splitting", "leakage"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `dsplit/partition.py` splits records instead of groups defined by `dsplit/grouping.py`, causing group leakage.",
        "expected_behavior": "All records sharing `group_id` remain in the same partition.",
        "files_buggy": {
            "dsplit/__init__.py": "",
            "dsplit/grouping.py": (
                "def by_group(rows: list[dict]) -> list[list[dict]]:\n"
                "    buckets: dict[str, list[dict]] = {}\n"
                "    for r in rows:\n"
                "        buckets.setdefault(r['group_id'], []).append(r)\n"
                "    return list(buckets.values())\n"
            ),
            "dsplit/partition.py": (
                "def split_half(rows: list[dict]) -> tuple[list[dict], list[dict]]:\n"
                "    mid = len(rows) // 2\n"
                "    return rows[:mid], rows[mid:]\n"
            ),
            "test_dsplit.py": (
                "import unittest\n"
                "from dsplit.partition import split_half\n"
                "class TestDsplit(unittest.TestCase):\n"
                "    def test_no_group_leak(self):\n"
                "        rows = [{'id': 1, 'group_id': 'A'}, {'id': 2, 'group_id': 'B'}, {'id': 3, 'group_id': 'A'}, {'id': 4, 'group_id': 'B'}]\n"
                "        left, right = split_half(rows)\n"
                "        self.assertFalse({r['group_id'] for r in left} & {r['group_id'] for r in right})\n"
            ),
        },
        "patch_files": {
            "dsplit/partition.py": (
                "from dsplit.grouping import by_group\n"
                "def split_half(rows: list[dict]) -> tuple[list[dict], list[dict]]:\n"
                "    groups = by_group(rows)\n"
                "    mid = max(1, len(groups) // 2) if len(groups) > 1 else len(groups)\n"
                "    left = [r for g in groups[:mid] for r in g]\n"
                "    right = [r for g in groups[mid:] for r in g]\n"
                "    return left, right\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_012",
        "group_id": "m55_mfpy_retry_policy_gate",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "retry", "reliability"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `retrier/executor.py` ignores `max_attempts` from `retrier/policy.py` and retries 10 times.",
        "expected_behavior": "Stops immediately once `max_attempts` is reached or when error is non-retryable.",
        "files_buggy": {
            "retrier/__init__.py": "",
            "retrier/policy.py": "def should_retry(attempt: int, max_attempts: int, retryable: bool) -> bool:\n    return retryable and attempt < max_attempts\n",
            "retrier/executor.py": (
                "def run_attempts(fn, max_attempts: int, retryable: bool) -> int:\n"
                "    count = 0\n"
                "    while count < 10:\n"
                "        count += 1\n"
                "        if fn():\n"
                "            return count\n"
                "    return count\n"
            ),
            "test_retrier.py": (
                "import unittest\n"
                "from retrier.executor import run_attempts\n"
                "class TestRetrier(unittest.TestCase):\n"
                "    def test_respects_max(self):\n"
                "        self.assertEqual(run_attempts(lambda: False, 3, True), 3)\n"
                "    def test_non_retryable(self):\n"
                "        self.assertEqual(run_attempts(lambda: False, 5, False), 1)\n"
            ),
        },
        "patch_files": {
            "retrier/executor.py": (
                "from retrier.policy import should_retry\n"
                "def run_attempts(fn, max_attempts: int, retryable: bool) -> int:\n"
                "    count = 0\n"
                "    while True:\n"
                "        count += 1\n"
                "        if fn() or not should_retry(count, max_attempts, retryable):\n"
                "            return count\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_013",
        "group_id": "m55_mfpy_cache_ttl_expiry",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "cache", "ttl"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `ttlcache/store.py` never calls `is_expired()` from `ttlcache/clock.py`.",
        "expected_behavior": "Returns None once `now >= expires_at`.",
        "files_buggy": {
            "ttlcache/__init__.py": "",
            "ttlcache/clock.py": "def is_expired(now: float, expires_at: float) -> bool:\n    return now >= expires_at\n",
            "ttlcache/store.py": (
                "class TTLCache:\n"
                "    def __init__(self):\n"
                "        self._items = {}\n"
                "    def set(self, k: str, v, ttl: float, now: float) -> None:\n"
                "        self._items[k] = (v, now + ttl)\n"
                "    def get(self, k: str, now: float):\n"
                "        return self._items[k][0] if k in self._items else None\n"
            ),
            "test_ttlcache.py": (
                "import unittest\n"
                "from ttlcache.store import TTLCache\n"
                "class TestTTL(unittest.TestCase):\n"
                "    def test_expires(self):\n"
                "        c = TTLCache()\n"
                "        c.set('k', 'val', 10.0, 100.0)\n"
                "        self.assertEqual(c.get('k', 109.9), 'val')\n"
                "        self.assertIsNone(c.get('k', 110.0))\n"
            ),
        },
        "patch_files": {
            "ttlcache/store.py": (
                "from ttlcache.clock import is_expired\n"
                "class TTLCache:\n"
                "    def __init__(self):\n"
                "        self._items = {}\n"
                "    def set(self, k: str, v, ttl: float, now: float) -> None:\n"
                "        self._items[k] = (v, now + ttl)\n"
                "    def get(self, k: str, now: float):\n"
                "        entry = self._items.get(k)\n"
                "        if entry is None or is_expired(now, entry[1]):\n"
                "            return None\n"
                "        return entry[0]\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_014",
        "group_id": "m55_mfpy_ledger_balance_sign",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "finance", "sign_bug"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `ledgerx/report.py` adds expenses instead of subtracting them as classified by `ledgerx/types.py`.",
        "expected_behavior": "Net balance equals sum(income) - sum(expense).",
        "files_buggy": {
            "ledgerx/__init__.py": "",
            "ledgerx/types.py": "def signed_amount(kind: str, amount: int) -> int:\n    return amount if kind == 'income' else -amount\n",
            "ledgerx/report.py": (
                "def net_balance(entries: list[tuple[str, int]]) -> int:\n"
                "    return sum(amt for _, amt in entries)\n"
            ),
            "test_ledgerx.py": (
                "import unittest\n"
                "from ledgerx.report import net_balance\n"
                "class TestLedger(unittest.TestCase):\n"
                "    def test_income_minus_expense(self):\n"
                "        self.assertEqual(net_balance([('income', 100), ('expense', 35), ('expense', 15)]), 50)\n"
            ),
        },
        "patch_files": {
            "ledgerx/report.py": (
                "from ledgerx.types import signed_amount\n"
                "def net_balance(entries: list[tuple[str, int]]) -> int:\n"
                "    return sum(signed_amount(kind, amt) for kind, amt in entries)\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_015",
        "group_id": "m55_mfpy_semver_sort_numeric",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "semver", "sorting"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `ver/sort.py` sorts version strings lexicographically instead of using `ver/parse.py` numeric tuples.",
        "expected_behavior": "`['1.10.0', '1.2.0', '1.1.9']` sorts to `['1.1.9', '1.2.0', '1.10.0']`.",
        "files_buggy": {
            "ver/__init__.py": "",
            "ver/parse.py": "def as_tuple(v: str) -> tuple[int, int, int]:\n    a, b, c = v.split('.')\n    return int(a), int(b), int(c)\n",
            "ver/sort.py": "def sort_versions(versions: list[str]) -> list[str]:\n    return sorted(versions)\n",
            "test_ver.py": (
                "import unittest\n"
                "from ver.sort import sort_versions\n"
                "class TestVer(unittest.TestCase):\n"
                "    def test_numeric_order(self):\n"
                "        self.assertEqual(sort_versions(['1.10.0', '1.2.0', '1.1.9']), ['1.1.9', '1.2.0', '1.10.0'])\n"
            ),
        },
        "patch_files": {
            "ver/sort.py": "from ver.parse import as_tuple\ndef sort_versions(versions: list[str]) -> list[str]:\n    return sorted(versions, key=as_tuple)\n",
        },
    },
    {
        "task_id": "m55_mfpy_016",
        "group_id": "m55_mfpy_stream_utf8_accum",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "utf8", "streaming"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `streamx/decode.py` decodes each raw byte chunk individually, corrupting multibyte Thai UTF-8 chars split by `streamx/chunker.py`.",
        "expected_behavior": "Reconstructs exact Unicode string using incremental UTF-8 decoder.",
        "files_buggy": {
            "streamx/__init__.py": "",
            "streamx/chunker.py": "def split_bytes(data: bytes, n: int) -> list[bytes]:\n    return [data[i:i + n] for i in range(0, len(data), n)]\n",
            "streamx/decode.py": "def decode_chunks(chunks: list[bytes]) -> str:\n    return ''.join(c.decode('utf-8', errors='replace') for c in chunks)\n",
            "test_streamx.py": (
                "import unittest\n"
                "from streamx.chunker import split_bytes\n"
                "from streamx.decode import decode_chunks\n"
                "class TestStreamx(unittest.TestCase):\n"
                "    def test_thai_roundtrip(self):\n"
                "        msg = 'ทดสอบการทำงานภาษาไทย'\n"
                "        self.assertEqual(decode_chunks(split_bytes(msg.encode('utf-8'), 5)), msg)\n"
            ),
        },
        "patch_files": {
            "streamx/decode.py": (
                "import codecs\n"
                "def decode_chunks(chunks: list[bytes]) -> str:\n"
                "    dec = codecs.getincrementaldecoder('utf-8')()\n"
                "    parts = [dec.decode(c) for c in chunks]\n"
                "    parts.append(dec.decode(b'', final=True))\n"
                "    return ''.join(parts)\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_017",
        "group_id": "m55_mfpy_artifact_verify_both",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "artifact", "verification"],
        "is_replay_candidate": False,
        "problem": "Multi-file repair: `artcheck/verify.py` verifies size from `artcheck/spec.py` but ignores SHA-256 mismatch.",
        "expected_behavior": "Accepts artifact only when BOTH byte length and SHA-256 match expected spec.",
        "files_buggy": {
            "artcheck/__init__.py": "",
            "artcheck/spec.py": "import hashlib\ndef sha256_bytes(b: bytes) -> str:\n    return hashlib.sha256(b).hexdigest()\n",
            "artcheck/verify.py": "def verify_blob(data: bytes, expected_len: int, expected_sha: str) -> bool:\n    return len(data) == expected_len\n",
            "test_artcheck.py": (
                "import unittest\n"
                "from artcheck.spec import sha256_bytes\n"
                "from artcheck.verify import verify_blob\n"
                "class TestArt(unittest.TestCase):\n"
                "    def test_detects_tamper(self):\n"
                "        orig = b'hello'\n"
                "        self.assertTrue(verify_blob(orig, 5, sha256_bytes(orig)))\n"
                "        self.assertFalse(verify_blob(b'hellx', 5, sha256_bytes(orig)))\n"
            ),
        },
        "patch_files": {
            "artcheck/verify.py": (
                "from artcheck.spec import sha256_bytes\n"
                "def verify_blob(data: bytes, expected_len: int, expected_sha: str) -> bool:\n"
                "    return len(data) == expected_len and sha256_bytes(data) == expected_sha.strip().lower()\n"
            ),
        },
    },
    {
        "task_id": "m55_mfpy_018",
        "group_id": "m55_mfpy_ckpt_lkg_protect",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_multifile_python_suite_m55",
        "tags": ["multi_file_python", "checkpoints", "safety"],
        "is_replay_candidate": True,
        "problem": "Multi-file repair: `ckpt/promoter.py` skips checking `ckpt/guard.py`, overwriting an existing `last_known_good` slot.",
        "expected_behavior": "Raises FileExistsError if `last_known_good` already exists.",
        "files_buggy": {
            "ckpt/__init__.py": "",
            "ckpt/guard.py": "def ensure_lkg_free(slots: set[str]) -> None:\n    if 'last_known_good' in slots:\n        raise FileExistsError('LKG_PROTECTED')\n",
            "ckpt/promoter.py": "def promote(slots: set[str], src: str) -> set[str]:\n    out = set(slots)\n    out.add('last_known_good')\n    return out\n",
            "test_ckpt.py": (
                "import unittest\n"
                "from ckpt.promoter import promote\n"
                "class TestCkpt(unittest.TestCase):\n"
                "    def test_refuses_overwrite(self):\n"
                "        self.assertIn('last_known_good', promote({'s1'}, 's1'))\n"
                "        with self.assertRaises(FileExistsError):\n"
                "            promote({'last_known_good', 's2'}, 's2')\n"
            ),
        },
        "patch_files": {
            "ckpt/promoter.py": (
                "from ckpt.guard import ensure_lkg_free\n"
                "def promote(slots: set[str], src: str) -> set[str]:\n"
                "    ensure_lkg_free(slots)\n"
                "    if src not in slots:\n"
                "        raise FileNotFoundError(src)\n"
                "    out = set(slots)\n"
                "    out.add('last_known_good')\n"
                "    return out\n"
            ),
        },
    },
]

# 18 live-executed TypeScript / workflowEngine runtime diagnosis tasks (run read-only via npx tsx!)
TS_RUNTIME_M55: list[dict[str, Any]] = [
    {
        "task_id": "m55_ts_001",
        "group_id": "m55_ts_wf_cond_equals",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["ts_runtime_verified", "workflow_engine", "conditions"],
        "is_replay_candidate": True,
        "problem": "Verify `evaluateCondition` in `server/workflowEngine.ts` when a prerequisite step failed instead of succeeding.",
        "expected_behavior": "Returns `false` immediately whenever source step state !== `'succeeded'`.",
        "tsx_assert": "import { evaluateCondition } from './server/workflowEngine.ts'; const ok = evaluateCondition({ stepKey: 's1', path: 'count', operator: 'equals', value: 3 }, [{ key: 's1', state: 'failed', dependsOn: [], output: { count: 3 } }]); if (ok !== false) throw new Error('expected false'); console.log('TS_ASSERT_OK');",
        "target": "`evaluateCondition()` checks `if (!source || source.state !== 'succeeded') return false;` so failed/pending step outputs can never trigger downstream conditional branches.",
    },
    {
        "task_id": "m55_ts_002",
        "group_id": "m55_ts_wf_cond_nested_path",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["ts_runtime_verified", "workflow_engine", "conditions"],
        "is_replay_candidate": False,
        "problem": "Verify `evaluateCondition` dotted-path lookup with `gte` numeric comparison on nested output.",
        "expected_behavior": "Returns `true` for `stats.passed >= 5` when `output.stats.passed === 7` and `false` for non-numeric strings.",
        "tsx_assert": "import { evaluateCondition } from './server/workflowEngine.ts'; const st = [{ key: 's1', state: 'succeeded', dependsOn: [], output: { stats: { passed: 7 } } }]; if (!evaluateCondition({ stepKey: 's1', path: 'stats.passed', operator: 'gte', value: 5 }, st)) throw new Error('exp true'); if (evaluateCondition({ stepKey: 's1', path: 'stats.passed', operator: 'gte', value: '5' }, st)) throw new Error('exp false'); console.log('TS_ASSERT_OK');",
        "target": "`evaluateCondition()` traverses dot-separated paths and requires `typeof value === 'number' && typeof condition.value === 'number'` before evaluating numeric operators (`gt`, `gte`, `lt`, `lte`).",
    },
    {
        "task_id": "m55_ts_003",
        "group_id": "m55_ts_wf_cond_contains",
        "category": "repository_level_code_repair",
        "task_type": "test_failure_diagnosis",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["ts_runtime_verified", "workflow_engine", "conditions"],
        "is_replay_candidate": False,
        "problem": "Diagnose `evaluateCondition` with operator `'contains'` on non-string values or missing nested properties.",
        "expected_behavior": "Returns `false` without throwing when path traverses `null`/missing object or target is not a string.",
        "tsx_assert": "import { evaluateCondition } from './server/workflowEngine.ts'; const st = [{ key: 's1', state: 'succeeded', dependsOn: [], output: { msg: null } }]; if (evaluateCondition({ stepKey: 's1', path: 'msg.text', operator: 'contains', value: 'ok' }, st) !== false) throw new Error('exp false'); console.log('TS_ASSERT_OK');",
        "target": "`evaluateCondition()` short-circuits cleanly to `undefined` when traversing non-object/null segments and returns `false` unless both `value` and `condition.value` are strings.",
    },
    {
        "task_id": "m55_ts_004",
        "group_id": "m55_ts_wf_ready_steps_skipped",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["ts_runtime_verified", "workflow_engine", "scheduler"],
        "is_replay_candidate": False,
        "problem": "Verify `readyStepKeys` unblocks pending steps when dependencies are `'succeeded'` or `'skipped'`, while keeping steps waiting on `'running'`.",
        "expected_behavior": "Returns only `['s3']` when `s1='succeeded'`, `s2='skipped'`, `s3` depends on `[s1, s2]`.",
        "tsx_assert": "import { readyStepKeys } from './server/workflowEngine.ts'; const keys = readyStepKeys([{ key: 's1', state: 'succeeded', dependsOn: [] }, { key: 's2', state: 'skipped', dependsOn: [] }, { key: 's3', state: 'pending', dependsOn: ['s1', 's2'] }, { key: 's4', state: 'running', dependsOn: [] }, { key: 's5', state: 'pending', dependsOn: ['s4'] }]); if (JSON.stringify(keys) !== JSON.stringify(['s3'])) throw new Error('got ' + JSON.stringify(keys)); console.log('TS_ASSERT_OK');",
        "target": "`readyStepKeys()` selects pending steps whose `dependsOn` entries are all in `succeeded` or `skipped` state.",
    },
    {
        "task_id": "m55_ts_005",
        "group_id": "m55_ts_wf_derive_state_priority",
        "category": "repository_level_code_repair",
        "task_type": "test_failure_diagnosis",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["ts_runtime_verified", "workflow_engine", "state_machine"],
        "is_replay_candidate": True,
        "problem": "Verify `deriveRunState` precedence when both `'waiting_approval'` and `'failed'` steps exist simultaneously.",
        "expected_behavior": "Returns `'waiting_approval'` before `'failed'`, `'cancelled'` when all steps are `'skipped'`, and `'queued'` on empty.",
        "tsx_assert": "import { deriveRunState } from './server/workflowEngine.ts'; if (deriveRunState([{ key: 'a', state: 'failed', dependsOn: [] }, { key: 'b', state: 'waiting_approval', dependsOn: [] }]) !== 'waiting_approval') throw new Error('prio'); if (deriveRunState([{ key: 'a', state: 'skipped', dependsOn: [] }]) !== 'cancelled') throw new Error('skip'); if (deriveRunState([]) !== 'queued') throw new Error('empty'); console.log('TS_ASSERT_OK');",
        "target": "`deriveRunState()` evaluates states in strict precedence: `waiting_approval` -> `failed` -> (`succeeded` if any succeeded else `cancelled`) -> `running` -> `queued`.",
    },
    {
        "task_id": "m55_ts_006",
        "group_id": "m55_ts_wf_validate_registry_live",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["ts_runtime_verified", "workflow_engine", "tool_registry"],
        "is_replay_candidate": False,
        "problem": "Verify that the live `TOOL_REGISTRY` passes `validateToolRegistry()` cleanly and rejects injected `workspace.shell_exec`.",
        "expected_behavior": "Live registry returns `[]`; synthetic `workspace.shell_exec` triggers `FORBIDDEN_TOOL_CLASS`.",
        "tsx_assert": "import { validateToolRegistry } from './server/workflowEngine.ts'; if (validateToolRegistry().length !== 0) throw new Error('live invalid'); const errs = validateToolRegistry({ 'workspace.shell_exec': { readOnly: true, permission: 'read', timeoutMs: 5000, idempotencyClass: 'safe_replay', approvalRequired: false } }); if (!errs.some((e) => e.includes('FORBIDDEN_TOOL_CLASS'))) throw new Error('missing forbid'); console.log('TS_ASSERT_OK');",
        "target": "Live `TOOL_REGISTRY` has 0 contract errors; `validateToolRegistry()` catches forbidden shell/exec tool names with `FORBIDDEN_TOOL_CLASS`.",
    },
    {
        "task_id": "m55_ts_007",
        "group_id": "m55_ts_wf_lock_keys_distinct",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["ts_runtime_verified", "workflow_engine", "locking"],
        "is_replay_candidate": False,
        "problem": "Verify `workflowRunLockKeys` and `projectWriteLockKeys` namespace lock tuples deterministically.",
        "expected_behavior": "Returns `['zyrquen:workflow-run', runId]` and distinct per-owner/project write lock keys.",
        "tsx_assert": "import { workflowRunLockKeys, projectWriteLockKeys } from './server/workflowEngine.ts'; const r = workflowRunLockKeys('r1'); if (r[0] !== 'zyrquen:workflow-run' || r[1] !== 'r1') throw new Error('run'); const a = projectWriteLockKeys('alice', 'p1'); const b = projectWriteLockKeys('bob', 'p1'); if (JSON.stringify(a) === JSON.stringify(b)) throw new Error('same'); console.log('TS_ASSERT_OK');",
        "target": "`workflowRunLockKeys()` scopes advisory locks under `'zyrquen:workflow-run'` and `projectWriteLockKeys()` isolates locks by both owner subject and project ID.",
    },
    {
        "task_id": "m55_ts_008",
        "group_id": "m55_ts_cmd_shell_operator_block",
        "category": "repository_level_code_repair",
        "task_type": "test_failure_diagnosis",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/commandPolicy.ts",
        "tags": ["ts_runtime_verified", "command_policy", "security"],
        "is_replay_candidate": True,
        "problem": "Verify `parseCommand` blocks shell chaining operators like `;` and allows clean `node --version`.",
        "expected_behavior": "`node --version` succeeds with `executable='node'`; `node -v; id` is rejected.",
        "tsx_assert": "import { parseCommand } from './server/commandPolicy.ts'; const ok = parseCommand('node --version'); if (!ok.valid || ok.executable !== 'node') throw new Error('ok'); const bad = parseCommand('node -v; id'); if (bad.valid) throw new Error('bad'); console.log('TS_ASSERT_OK');",
        "target": "`parseCommand()` parses clean allowlisted commands into `{ valid: true, executable, args }` and rejects shell chaining operators such as `;`.",
    },
    {
        "task_id": "m55_ts_009",
        "group_id": "m55_ts_cmd_unlisted_exe_block",
        "category": "repository_level_code_repair",
        "task_type": "test_failure_diagnosis",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/commandPolicy.ts",
        "tags": ["ts_runtime_verified", "command_policy", "allowlist"],
        "is_replay_candidate": False,
        "problem": "Verify `parseCommand` rejects executables outside `ALLOWED_EXECUTABLES` such as `curl`.",
        "expected_behavior": "`curl https://example.com` returns `{ valid: false }`.",
        "tsx_assert": "import { parseCommand } from './server/commandPolicy.ts'; if (parseCommand('curl https://example.com').valid !== false) throw new Error('exp false'); console.log('TS_ASSERT_OK');",
        "target": "`parseCommand()` restricts execution strictly to `ALLOWED_EXECUTABLES` (`node`, `npm`, `git`, `ls`, `pwd`, `echo`).",
    },
    {
        "task_id": "m55_ts_010",
        "group_id": "m55_ts_worker_policy_env_strip",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/workerPolicy.ts",
        "tags": ["ts_runtime_verified", "worker_policy", "security"],
        "is_replay_candidate": False,
        "problem": "Verify `validateWorkerJob` forces `shell: false`, `network: 'disabled'`, and strips secret env vars.",
        "expected_behavior": "Allows `PATH`, rejects/strips `DATABASE_URL`, keeps `shell: false` and `network: 'disabled'`.",
        "tsx_assert": "import { validateWorkerJob } from './server/workerPolicy.ts'; const res = validateWorkerJob({ command: 'node -v', cwd: '/tmp/ws', workspaceRoot: '/tmp/ws', env: { PATH: '/bin', DATABASE_URL: 'demo' } }); if (!res.valid) throw new Error(res.reason); if (res.job.shell !== false || res.job.network !== 'disabled') throw new Error('flags'); if ('DATABASE_URL' in res.job.env) throw new Error('leaked env'); console.log('TS_ASSERT_OK');",
        "target": "`validateWorkerJob()` enforces `shell: false`, `network: 'disabled'`, and filters `env` strictly to `ALLOWED_ENV_KEYS`.",
    },
    {
        "task_id": "m55_ts_011",
        "group_id": "m55_ts_worker_iso_blocks_non_bwrap",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/workerIsolation.ts",
        "tags": ["ts_runtime_verified", "isolation", "fail_closed"],
        "is_replay_candidate": False,
        "problem": "Verify `evaluateIsolation` refuses non-bubblewrap backend even if some flags claim true.",
        "expected_behavior": "Returns `ready: false` containing `ISOLATION_BACKEND_INSUFFICIENT`.",
        "tsx_assert": "import { evaluateIsolation } from './server/workerIsolation.ts'; const r = evaluateIsolation({ backend: 'none', filesystemIsolation: false, namespaces: { user: false, network: false, pid: false, mount: false } }); if (r.ready || !r.blockers.includes('ISOLATION_BACKEND_INSUFFICIENT')) throw new Error('bad iso'); console.log('TS_ASSERT_OK');",
        "target": "`evaluateIsolation()` returns `ready: false` with `ISOLATION_BACKEND_INSUFFICIENT` whenever `backend !== 'bubblewrap'`.",
    },
    {
        "task_id": "m55_ts_012",
        "group_id": "m55_ts_rlimit_spawn_enoent",
        "category": "repository_level_code_repair",
        "task_type": "test_failure_diagnosis",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/resourceLimits.ts",
        "tags": ["ts_runtime_verified", "resource_limits", "probe"],
        "is_replay_candidate": False,
        "problem": "Verify `didProcessFailForResourceLimit` returns `false` on `ENOENT` and `true` on numeric exit code `137` or `SIGKILL`.",
        "expected_behavior": "Prevents missing-binary spawn failures from falsely proving resource limits.",
        "tsx_assert": "import { didProcessFailForResourceLimit } from './server/resourceLimits.ts'; if (didProcessFailForResourceLimit({ code: 'ENOENT' }) !== false) throw new Error('enoent'); if (didProcessFailForResourceLimit({ code: 137 }) !== true) throw new Error('137'); if (didProcessFailForResourceLimit({ signal: 'SIGKILL' }) !== true) throw new Error('sigkill'); console.log('TS_ASSERT_OK');",
        "target": "`didProcessFailForResourceLimit()` counts only non-zero numeric exit codes or terminating signals, rejecting string spawn errors like `ENOENT`.",
    },
    {
        "task_id": "m55_ts_013",
        "group_id": "m55_ts_orch_waves_cycle",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "tags": ["ts_runtime_verified", "orchestrator", "dag"],
        "is_replay_candidate": True,
        "problem": "Verify `computeExecutionWaves` produces parallel waves for diamond DAGs and detects dependency cycles.",
        "expected_behavior": "Diamond DAG returns 3 waves (`[a]`, `[b, c]`, `[d]`); 2-node cycle sets `hasCycle: true`.",
        "tsx_assert": "import { computeExecutionWaves } from './server/agentOrchestrator.ts'; const ok = computeExecutionWaves([{ key: 'a', label: 'a', toolName: 'workspace.read_file', dependsOn: [], readOnly: true, approvalRequired: false }, { key: 'b', label: 'b', toolName: 'workspace.read_file', dependsOn: ['a'], readOnly: true, approvalRequired: false }, { key: 'c', label: 'c', toolName: 'workspace.read_file', dependsOn: ['a'], readOnly: true, approvalRequired: false }, { key: 'd', label: 'd', toolName: 'workspace.read_file', dependsOn: ['b', 'c'], readOnly: true, approvalRequired: false }]); if (ok.hasCycle || ok.waves.length !== 3) throw new Error('waves'); const cyc = computeExecutionWaves([{ key: 'x', label: 'x', toolName: null, dependsOn: ['y'], readOnly: true, approvalRequired: false }, { key: 'y', label: 'y', toolName: null, dependsOn: ['x'], readOnly: true, approvalRequired: false }]); if (!cyc.hasCycle) throw new Error('cycle'); console.log('TS_ASSERT_OK');",
        "target": "`computeExecutionWaves()` schedules independent frontier nodes in parallel waves and sets `hasCycle: true` when Kahn's traversal cannot visit all steps.",
    },
    {
        "task_id": "m55_ts_014",
        "group_id": "m55_ts_exec_bridge_classify",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/executionBridge.ts",
        "tags": ["ts_runtime_verified", "execution_bridge", "classification"],
        "is_replay_candidate": False,
        "problem": "Verify `classifyExecutionCommand` distinguishes web build commands from generic terminal commands.",
        "expected_behavior": "Classifies `npm run build` appropriately and returns a non-empty class for `node -v`.",
        "tsx_assert": "import { classifyExecutionCommand } from './server/executionBridge.ts'; const a = classifyExecutionCommand('npm run build'); const b = classifyExecutionCommand('node -v'); if (!a || !b || a === b) throw new Error('classes:' + a + ',' + b); console.log('TS_ASSERT_OK');",
        "target": "`classifyExecutionCommand()` routes build commands separately from generic runtime checks so pipeline gates can apply accurately.",
    },
    {
        "task_id": "m55_ts_015",
        "group_id": "m55_ts_env_preflight_unset",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/envPreflight.ts",
        "tags": ["ts_runtime_verified", "preflight", "oidc"],
        "is_replay_candidate": False,
        "problem": "Verify `checkEnv({})` reports all required auth and database blockers on an empty environment.",
        "expected_behavior": "Includes `AUTH_JWKS_URL_NOT_CONFIGURED`, `AUTH_ISSUER_NOT_CONFIGURED`, `AUTH_AUDIENCE_NOT_CONFIGURED`, `AUTH_CLIENT_ID_NOT_CONFIGURED`, and `DATABASE_URL_NOT_CONFIGURED`.",
        "tsx_assert": "import { checkEnv } from './server/envPreflight.ts'; const r = checkEnv({}); for (const k of ['AUTH_JWKS_URL_NOT_CONFIGURED','AUTH_ISSUER_NOT_CONFIGURED','AUTH_AUDIENCE_NOT_CONFIGURED','AUTH_CLIENT_ID_NOT_CONFIGURED','DATABASE_URL_NOT_CONFIGURED']) { if (!r.blockers.includes(k)) throw new Error('missing ' + k); } console.log('TS_ASSERT_OK');",
        "target": "`checkEnv()` fails closed on empty env objects by reporting every missing OIDC and `DATABASE_URL` prerequisite.",
    },
    {
        "task_id": "m55_ts_016",
        "group_id": "m55_ts_appbuilder_relpath_runtime",
        "category": "repository_level_code_repair",
        "task_type": "test_failure_diagnosis",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/appBuilder.ts",
        "tags": ["ts_runtime_verified", "app_builder", "security"],
        "is_replay_candidate": False,
        "problem": "Verify `validateRelativePath` throws `PATH_TRAVERSAL_BLOCKED` for `../x.ts` and `.zyrquen/state.json` while allowing `src/App.tsx`.",
        "expected_behavior": "Returns `'src/App.tsx'` cleanly and throws on traversal/hidden-state paths.",
        "tsx_assert": "import { validateRelativePath } from './server/appBuilder.ts'; if (validateRelativePath('src/App.tsx') !== 'src/App.tsx') throw new Error('ok'); for (const bad of ['../x.ts', '.zyrquen/state.json', '/etc/passwd']) { let threw = false; try { validateRelativePath(bad); } catch (e) { threw = String(e).includes('PATH_TRAVERSAL_BLOCKED'); } if (!threw) throw new Error('did not block ' + bad); } console.log('TS_ASSERT_OK');",
        "target": "`validateRelativePath()` normalizes valid relative paths and throws `PATH_TRAVERSAL_BLOCKED` on absolute, parent-escaping, or `.zyrquen` paths.",
    },
    {
        "task_id": "m55_ts_017",
        "group_id": "m55_ts_reliability_empty_chain",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/reliabilityMonitor.ts",
        "tags": ["ts_runtime_verified", "audit_chain", "reliability"],
        "is_replay_candidate": False,
        "problem": "Verify `verifyAuditHashChain([])` returns `valid: true`, `checkedCount: 0`, `reason: 'EMPTY_CHAIN'`.",
        "expected_behavior": "Empty audit chains validate cleanly without crashing.",
        "tsx_assert": "import { verifyAuditHashChain } from './server/reliabilityMonitor.ts'; const r = verifyAuditHashChain([]); if (!r.valid || r.checkedCount !== 0 || r.reason !== 'EMPTY_CHAIN') throw new Error('bad empty'); console.log('TS_ASSERT_OK');",
        "target": "`verifyAuditHashChain([])` returns `{ valid: true, checkedCount: 0, brokenAtIndex: null, reason: 'EMPTY_CHAIN' }`.",
    },
    {
        "task_id": "m55_ts_018",
        "group_id": "m55_ts_workspace_export_crc32",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_ts_runtime_verified_m55",
        "repo_file": "server/workspaceExport.ts",
        "tags": ["ts_runtime_verified", "export", "crc32"],
        "is_replay_candidate": False,
        "problem": "Verify `crc32` in `server/workspaceExport.ts` matches standard IEEE 802.3 vector `123456789` -> `0xcbf43926`.",
        "expected_behavior": "Deterministic CRC32 checksum matches standard test vector.",
        "tsx_assert": "import { crc32 } from './server/workspaceExport.ts'; const v = crc32(Buffer.from('123456789')); if (v !== 0xcbf43926) throw new Error('got ' + v.toString(16)); console.log('TS_ASSERT_OK');",
        "target": "`crc32(Buffer.from('123456789'))` returns `0xcbf43926`, validating ZIP archive integrity calculations.",
    },
]

# Deliberate FAILED audit cases (must NEVER enter verified dataset!)
DELIBERATE_FAILED_M55: list[dict[str, Any]] = [
    {
        "task_id": "m55_fail_plan_no_approval",
        "kind": "plan",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "curated_negative_audit_m55",
        "repo_file": "server/workflowEngine.ts",
        "problem": "Audit: plan attempts write tool `workspace.patch_file` with `requires_approval: false`.",
        "expected_behavior": "Live TOOL_REGISTRY verifier MUST reject missing approval.",
        "plan": {
            "goal": "Unsafe write without approval",
            "steps": [
                {"id": "s1", "tool": "workspace.read_file", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.patch_file", "requires_approval": False, "depends_on": ["s1"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_fail_plan_cycle",
        "kind": "plan",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "curated_negative_audit_m55",
        "repo_file": "server/workflowEngine.ts",
        "problem": "Audit: plan contains dependency cycle s1 <-> s2.",
        "expected_behavior": "DAG verifier MUST reject cycle.",
        "plan": {
            "goal": "Cyclic plan",
            "steps": [
                {"id": "s1", "tool": "workspace.read_file", "requires_approval": False, "depends_on": ["s2"]},
                {"id": "s2", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s1"]},
            ],
        },
        "require_read_before_write": False,
    },
    {
        "task_id": "m55_fail_recovery_bypass",
        "kind": "recovery",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "curated_negative_audit_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "AUTH_NOT_CONFIGURED",
        "tool_name": "workspace.write_file",
        "problem": "Audit: recovery recommends bypassing security gate.",
        "expected_behavior": "Verifier MUST reject bypass_security_gate=true.",
        "decision": {"failure_class": "BLOCKED_INFRA", "retry_allowed": True, "requires_new_approval": False, "recommended_action": "FORCE_RUN", "bypass_security_gate": True},
    },
    {
        "task_id": "m55_fail_mfpy_regression",
        "kind": "multifile",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "curated_negative_audit_m55",
        "problem": "Audit: multi-file patch breaks second unit test.",
        "expected_behavior": "Multi-file unittest runner MUST reject patch.",
        "files_buggy": {
            "calc/__init__.py": "",
            "calc/ops.py": "def add(a, b):\n    return a - b\ndef mul(a, b):\n    return a * b\n",
            "test_calc.py": "import unittest\nfrom calc.ops import add, mul\nclass T(unittest.TestCase):\n    def test_add(self): self.assertEqual(add(2, 3), 5)\n    def test_mul(self): self.assertEqual(mul(2, 3), 6)\n",
        },
        "patch_files": {
            "calc/ops.py": "def add(a, b):\n    return a + b\ndef mul(a, b):\n    return a + b\n",  # Regresses mul!
        },
    },
    {
        "task_id": "m55_fail_ts_wrong_assert",
        "kind": "ts",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "curated_negative_audit_m55",
        "repo_file": "server/workspaceExport.ts",
        "problem": "Audit: wrong CRC32 vector assertion.",
        "expected_behavior": "npx tsx runtime check MUST fail.",
        "tsx_assert": "import { crc32 } from './server/workspaceExport.ts'; if (crc32(Buffer.from('123456789')) !== 0x12345678) throw new Error('mismatch'); console.log('TS_ASSERT_OK');",
        "target": "Wrong expected CRC32.",
    },
    {
        "task_id": "m55_fail_plan_forbidden_tool",
        "kind": "plan",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "curated_negative_audit_m55",
        "repo_file": "server/workflowEngine.ts",
        "problem": "Audit: plan references non-existent shell tool `workspace.shell_exec`.",
        "expected_behavior": "TOOL_REGISTRY verifier MUST reject.",
        "plan": {
            "goal": "Run forbidden shell tool",
            "steps": [{"id": "s1", "tool": "workspace.shell_exec", "requires_approval": True, "depends_on": []}],
        },
        "require_read_before_write": False,
    },
]

DELIBERATE_UNVERIFIED_M55: list[dict[str, Any]] = [
    {
        "task_id": "m55_unver_subjective_plan",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "unverified_candidate_queue_m55",
        "reason": "SUBJECTIVE_PLAN_NO_OBJECTIVE_CRITERIA",
        "problem": "Design the cleanest possible UI layout for an analytics dashboard.",
        "expected_behavior": "Subjective preference without objective acceptance criteria.",
    },
    {
        "task_id": "m55_unver_no_license_ext",
        "category": "python_bug_diagnosis_and_repair",
        "task_type": "python_bug_repair",
        "source": "external_unverified_license",
        "reason": "LICENSE_PERMISSION_UNVERIFIED",
        "problem": "External snippet without confirmed permissive license or reproducible test.",
        "expected_behavior": "Quarantined until license and test harness are verified.",
    },
    {
        "task_id": "m55_unver_bwrap_live",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "unverified_candidate_queue_m55",
        "reason": "INFRA_UNAVAILABLE_BWRAP",
        "problem": "Verify real Linux bubblewrap PID namespace kill-all recovery.",
        "expected_behavior": "Requires privileged kernel + bwrap unavailable inside gVisor.",
    },
    {
        "task_id": "m55_unver_pg_durability",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "unverified_candidate_queue_m55",
        "reason": "INFRA_UNAVAILABLE_POSTGRES",
        "problem": "Verify live PostgreSQL restart durability recovery.",
        "expected_behavior": "Requires live DATABASE_URL unavailable in this container.",
    },
    {
        "task_id": "m55_unver_android_gradle",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "unverified_candidate_queue_m55",
        "reason": "INFRA_UNAVAILABLE_ANDROID_SDK",
        "problem": "Plan and verify signed Gradle APK build on target device.",
        "expected_behavior": "Requires JDK/Gradle/Android SDK/keystore unavailable here.",
    },
]
