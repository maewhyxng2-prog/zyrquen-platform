"""M5.6 — 35 multi-file Python repair tasks verified in isolated temp directories.

Each mini-package contains >= 3 files (domain module(s) + orchestrator/service + test_pkg.py).
Verifier runs `python3 -I -B -m unittest discover` before patching (must fail) and after
applying patch_files (must pass), recording real difflib.unified_diff output.
"""
from __future__ import annotations

from typing import Any


def _mf(
    tid: str,
    gid: str,
    problem: str,
    expected: str,
    files_buggy: dict[str, str],
    patch_files: dict[str, str],
    replay: bool = False,
) -> dict[str, Any]:
    return {
        "task_id": tid,
        "group_id": gid,
        "task_type": "repo_analysis_repair",
        "category": "multifile_python_repair",
        "source": "zyrquen_multifile_python_verified_m56",
        "problem": problem,
        "expected_behavior": expected,
        "files_buggy": files_buggy,
        "patch_files": patch_files,
        "tags": ["m56", "multifile", "python", "unittest"],
        "is_replay_candidate": replay,
    }


MULTIFILE_PYTHON_M56: list[dict[str, Any]] = [
    _mf(
        "m56_mf_001", "mf_retry_backoff",
        "Fix the multi-file retry policy where exponential backoff ignores max_delay capping.",
        "compute_delay caps delays at max_delay and run_with_retry accumulates capped waits.",
        {
            "backoff.py": "def compute_delay(attempt: int, base: float, max_delay: float) -> float:\n    return base * (2 ** attempt)\n",
            "runner.py": "from backoff import compute_delay\n\ndef plan_delays(attempts: int, base: float, max_delay: float) -> list[float]:\n    return [compute_delay(i, base, max_delay) for i in range(attempts)]\n",
            "test_pkg.py": "import unittest\nfrom runner import plan_delays\n\nclass T(unittest.TestCase):\n    def test_cap(self):\n        self.assertEqual(plan_delays(4, 1.0, 5.0), [1.0, 2.0, 4.0, 5.0])\n",
        },
        {"backoff.py": "def compute_delay(attempt: int, base: float, max_delay: float) -> float:\n    return min(max_delay, base * (2 ** attempt))\n"},
        replay=True,
    ),
    _mf(
        "m56_mf_002", "mf_path_join_guard",
        "Fix path sanitization across guard.py and loader.py so parent directory traversal is blocked.",
        "resolve_safe raises ValueError on '..' escape or absolute paths.",
        {
            "guard.py": "import os\n\ndef resolve_safe(root: str, rel: str) -> str:\n    return os.path.normpath(os.path.join(root, rel))\n",
            "loader.py": "from guard import resolve_safe\n\ndef safe_target(root: str, rel: str) -> str:\n    return resolve_safe(root, rel)\n",
            "test_pkg.py": "import unittest\nfrom loader import safe_target\n\nclass T(unittest.TestCase):\n    def test_blocks_escape(self):\n        with self.assertRaises(ValueError):\n            safe_target('/srv/ws', '../etc/passwd')\n    def test_allows_nested(self):\n        self.assertEqual(safe_target('/srv/ws', 'a/b.txt'), '/srv/ws/a/b.txt')\n",
        },
        {"guard.py": "import os\n\ndef resolve_safe(root: str, rel: str) -> str:\n    if os.path.isabs(rel):\n        raise ValueError('ABSOLUTE_PATH_BLOCKED')\n    base = os.path.realpath(root)\n    target = os.path.realpath(os.path.join(base, rel))\n    if target != base and not target.startswith(base + os.sep):\n        raise ValueError('PATH_TRAVERSAL_BLOCKED')\n    return target\n"},
    ),
    _mf(
        "m56_mf_003", "mf_token_bucket",
        "Fix token bucket refill math so tokens never exceed capacity.",
        "refill clamps tokens to capacity and consume succeeds only when enough tokens exist.",
        {
            "bucket.py": "class Bucket:\n    def __init__(self, capacity: float, rate: float):\n        self.capacity = capacity\n        self.rate = rate\n        self.tokens = capacity\n    def refill(self, elapsed: float) -> None:\n        self.tokens += elapsed * self.rate\n",
            "limiter.py": "from bucket import Bucket\n\ndef allow(b: Bucket, elapsed: float, cost: float) -> bool:\n    b.refill(elapsed)\n    if b.tokens >= cost:\n        b.tokens -= cost\n        return True\n    return False\n",
            "test_pkg.py": "import unittest\nfrom bucket import Bucket\nfrom limiter import allow\n\nclass T(unittest.TestCase):\n    def test_clamped(self):\n        b = Bucket(5.0, 2.0)\n        b.refill(10.0)\n        self.assertEqual(b.tokens, 5.0)\n        self.assertFalse(allow(b, 0.0, 6.0))\n",
        },
        {"bucket.py": "class Bucket:\n    def __init__(self, capacity: float, rate: float):\n        self.capacity = capacity\n        self.rate = rate\n        self.tokens = capacity\n    def refill(self, elapsed: float) -> None:\n        self.tokens = min(self.capacity, self.tokens + max(0.0, elapsed) * self.rate)\n"},
    ),
    _mf(
        "m56_mf_004", "mf_secret_scrubber",
        "Fix multi-file log scrubber where header values with Bearer tokens stay unmasked.",
        "scrub_record masks password, token, and Bearer values recursively.",
        {
            "patterns.py": "SECRET_KEYS = {'password', 'token', 'secret'}\n",
            "scrubber.py": "from patterns import SECRET_KEYS\n\ndef scrub_record(rec: dict) -> dict:\n    out = {}\n    for k, v in rec.items():\n        if k.lower() in SECRET_KEYS:\n            out[k] = '[REDACTED]'\n        else:\n            out[k] = v\n    return out\n",
            "test_pkg.py": "import unittest\nfrom scrubber import scrub_record\n\nclass T(unittest.TestCase):\n    def test_nested_and_bearer(self):\n        r = scrub_record({'auth': 'Bearer abc123', 'nested': {'password': 'pw'}, 'ok': 'hi'})\n        self.assertEqual(r['auth'], 'Bearer [REDACTED]')\n        self.assertEqual(r['nested']['password'], '[REDACTED]')\n        self.assertEqual(r['ok'], 'hi')\n",
        },
        {"scrubber.py": "import re\nfrom patterns import SECRET_KEYS\n\nBEARER_RE = re.compile(r'(Bearer\\s+)[^\\s]+', re.I)\n\ndef scrub_record(rec: dict) -> dict:\n    out = {}\n    for k, v in rec.items():\n        if k.lower() in SECRET_KEYS:\n            out[k] = '[REDACTED]'\n        elif isinstance(v, dict):\n            out[k] = scrub_record(v)\n        elif isinstance(v, str):\n            out[k] = BEARER_RE.sub(r'\\1[REDACTED]', v)\n        else:\n            out[k] = v\n    return out\n"},
        replay=True,
    ),
    _mf(
        "m56_mf_005", "mf_dag_topo",
        "Fix DAG scheduler so cyclic dependency graphs raise ValueError instead of returning partial order.",
        "topo_sort returns valid order for DAGs and raises ValueError on cycles.",
        {
            "graph.py": "def indegrees(nodes: list[str], deps: dict[str, list[str]]) -> dict[str, int]:\n    return {n: len(deps.get(n, [])) for n in nodes}\n",
            "scheduler.py": "from graph import indegrees\n\ndef topo_sort(nodes: list[str], deps: dict[str, list[str]]) -> list[str]:\n    indeg = indegrees(nodes, deps)\n    q = sorted([n for n in nodes if indeg[n] == 0])\n    order = []\n    while q:\n        cur = q.pop(0)\n        order.append(cur)\n        for n in nodes:\n            if cur in deps.get(n, []):\n                indeg[n] -= 1\n                if indeg[n] == 0:\n                    q.append(n)\n        q.sort()\n    return order\n",
            "test_pkg.py": "import unittest\nfrom scheduler import topo_sort\n\nclass T(unittest.TestCase):\n    def test_cycle(self):\n        with self.assertRaises(ValueError):\n            topo_sort(['a', 'b'], {'a': ['b'], 'b': ['a']})\n    def test_dag(self):\n        self.assertEqual(topo_sort(['a', 'b'], {'b': ['a']}), ['a', 'b'])\n",
        },
        {"scheduler.py": "from graph import indegrees\n\ndef topo_sort(nodes: list[str], deps: dict[str, list[str]]) -> list[str]:\n    indeg = indegrees(nodes, deps)\n    q = sorted([n for n in nodes if indeg[n] == 0])\n    order = []\n    while q:\n        cur = q.pop(0)\n        order.append(cur)\n        for n in nodes:\n            if cur in deps.get(n, []):\n                indeg[n] -= 1\n                if indeg[n] == 0:\n                    q.append(n)\n        q.sort()\n    if len(order) != len(nodes):\n        raise ValueError('CYCLE_DETECTED')\n    return order\n"},
    ),
    _mf(
        "m56_mf_006", "mf_hash_chain_py",
        "Fix hash chain verifier that skips validating the genesis previous_hash.",
        "verify_chain returns False when index 0 does not reference 64 zeros.",
        {
            "hasher.py": "import hashlib\nGENESIS = '0' * 64\ndef digest(prev: str, payload: str) -> str:\n    return hashlib.sha256(f'{prev}:{payload}'.encode()).hexdigest()\n",
            "verifier.py": "from hasher import digest\n\ndef verify_chain(events: list[dict]) -> bool:\n    if not events:\n        return True\n    prev = events[0]['prev']\n    for ev in events:\n        if ev['prev'] != prev:\n            return False\n        if ev['hash'] != digest(ev['prev'], ev['payload']):\n            return False\n        prev = ev['hash']\n    return True\n",
            "test_pkg.py": "import unittest\nfrom hasher import GENESIS, digest\nfrom verifier import verify_chain\n\nclass T(unittest.TestCase):\n    def test_bad_genesis(self):\n        self.assertFalse(verify_chain([{'prev': 'bad', 'payload': 'x', 'hash': digest('bad', 'x')}]))\n    def test_good(self):\n        self.assertTrue(verify_chain([{'prev': GENESIS, 'payload': 'x', 'hash': digest(GENESIS, 'x')}]))\n",
        },
        {"verifier.py": "from hasher import GENESIS, digest\n\ndef verify_chain(events: list[dict]) -> bool:\n    prev = GENESIS\n    for ev in events:\n        if ev['prev'] != prev:\n            return False\n        if ev['hash'] != digest(ev['prev'], ev['payload']):\n            return False\n        prev = ev['hash']\n    return True\n"},
    ),
    _mf(
        "m56_mf_007", "mf_split_leak_guard",
        "Fix dataset split validator that fails to detect case-insensitive duplicate IDs across splits.",
        "find_overlaps normalizes task IDs with strip().lower() before checking intersection.",
        {
            "normalize.py": "def norm_id(raw: str) -> str:\n    return raw\n",
            "audit.py": "from normalize import norm_id\n\ndef find_overlaps(a: list[str], b: list[str]) -> list[str]:\n    return sorted({norm_id(x) for x in a} & {norm_id(x) for x in b})\n",
            "test_pkg.py": "import unittest\nfrom audit import find_overlaps\n\nclass T(unittest.TestCase):\n    def test_case_insensitive(self):\n        self.assertEqual(find_overlaps(['Task_1 '], ['task_1']), ['task_1'])\n",
        },
        {"normalize.py": "def norm_id(raw: str) -> str:\n    return raw.strip().lower()\n"},
    ),
    _mf(
        "m56_mf_008", "mf_quota_tracker",
        "Fix workspace quota tracker that forgets to release reserved bytes on failure.",
        "Quota.reserve_and_commit releases reserved bytes when the operation raises.",
        {
            "quota.py": "class Quota:\n    def __init__(self, limit: int):\n        self.limit = limit\n        self.used = 0\n    def reserve(self, size: int) -> None:\n        if self.used + size > self.limit:\n            raise ValueError('QUOTA_EXCEEDED')\n        self.used += size\n    def release(self, size: int) -> None:\n        self.used = max(0, self.used - size)\n",
            "service.py": "from quota import Quota\n\ndef run_with_quota(q: Quota, size: int, fn):\n    q.reserve(size)\n    return fn()\n",
            "test_pkg.py": "import unittest\nfrom quota import Quota\nfrom service import run_with_quota\n\nclass T(unittest.TestCase):\n    def test_release_on_error(self):\n        q = Quota(10)\n        def boom():\n            raise RuntimeError('fail')\n        with self.assertRaises(RuntimeError):\n            run_with_quota(q, 8, boom)\n        self.assertEqual(q.used, 0)\n",
        },
        {"service.py": "from quota import Quota\n\ndef run_with_quota(q: Quota, size: int, fn):\n    q.reserve(size)\n    try:\n        return fn()\n    except Exception:\n        q.release(size)\n        raise\n"},
        replay=True,
    ),
    _mf(
        "m56_mf_009", "mf_sem_version_cmp",
        "Fix semantic version comparator sorting strings lexicographically instead of numerically.",
        "latest_version returns '1.10.0' over '1.2.0'.",
        {
            "semver.py": "def parse_ver(v: str) -> tuple:\n    return tuple(v.split('.'))\n",
            "picker.py": "from semver import parse_ver\n\ndef latest_version(versions: list[str]) -> str:\n    return max(versions, key=parse_ver)\n",
            "test_pkg.py": "import unittest\nfrom picker import latest_version\n\nclass T(unittest.TestCase):\n    def test_numeric(self):\n        self.assertEqual(latest_version(['1.2.0', '1.10.0', '1.9.5']), '1.10.0')\n",
        },
        {"semver.py": "def parse_ver(v: str) -> tuple[int, ...]:\n    return tuple(int(p) for p in v.split('.'))\n"},
    ),
    _mf(
        "m56_mf_010", "mf_lru_evict",
        "Fix LRU cache wrapper that forgets to mark reads as recently used.",
        "Accessing a key promotes it so the truly least-recently-used key gets evicted.",
        {
            "store.py": "from collections import OrderedDict\n\nclass LRU:\n    def __init__(self, cap: int):\n        self.cap = cap\n        self.data = OrderedDict()\n    def get(self, k: str):\n        return self.data.get(k)\n    def put(self, k: str, v):\n        if k in self.data:\n            self.data.move_to_end(k)\n        self.data[k] = v\n        if len(self.data) > self.cap:\n            self.data.popitem(last=False)\n",
            "cache_api.py": "from store import LRU\n\ndef simulate() -> list[str]:\n    c = LRU(2)\n    c.put('a', 1)\n    c.put('b', 2)\n    c.get('a')\n    c.put('c', 3)\n    return list(c.data.keys())\n",
            "test_pkg.py": "import unittest\nfrom cache_api import simulate\n\nclass T(unittest.TestCase):\n    def test_evicts_b(self):\n        self.assertEqual(simulate(), ['a', 'c'])\n",
        },
        {"store.py": "from collections import OrderedDict\n\nclass LRU:\n    def __init__(self, cap: int):\n        self.cap = cap\n        self.data = OrderedDict()\n    def get(self, k: str):\n        if k not in self.data:\n            return None\n        self.data.move_to_end(k)\n        return self.data[k]\n    def put(self, k: str, v):\n        if k in self.data:\n            self.data.move_to_end(k)\n        self.data[k] = v\n        if len(self.data) > self.cap:\n            self.data.popitem(last=False)\n"},
    ),
    _mf(
        "m56_mf_011", "mf_idempotent_ledger",
        "Fix execution ledger that processes duplicate idempotency keys twice.",
        "execute_once returns cached result on duplicate key without re-invoking handler.",
        {
            "ledger.py": "class Ledger:\n    def __init__(self):\n        self.seen = {}\n    def has(self, key: str) -> bool:\n        return key in self.seen\n    def record(self, key: str, val):\n        self.seen[key] = val\n",
            "dispatcher.py": "from ledger import Ledger\n\ndef execute_once(ledger: Ledger, key: str, fn):\n    val = fn()\n    ledger.record(key, val)\n    return val\n",
            "test_pkg.py": "import unittest\nfrom ledger import Ledger\nfrom dispatcher import execute_once\n\nclass T(unittest.TestCase):\n    def test_once(self):\n        l = Ledger()\n        calls = {'n': 0}\n        def work():\n            calls['n'] += 1\n            return 'ok'\n        execute_once(l, 'k1', work)\n        res = execute_once(l, 'k1', work)\n        self.assertEqual(calls['n'], 1)\n        self.assertEqual(res, 'ok')\n",
        },
        {"dispatcher.py": "from ledger import Ledger\n\ndef execute_once(ledger: Ledger, key: str, fn):\n    if ledger.has(key):\n        return ledger.seen[key]\n    val = fn()\n    ledger.record(key, val)\n    return val\n"},
    ),
    _mf(
        "m56_mf_012", "mf_utf8_chunk_join",
        "Fix streaming decoder that decodes each byte chunk independently and corrupts Thai UTF-8.",
        "decode_chunks uses incremental UTF-8 decoder so multi-byte characters round-trip intact.",
        {
            "codec.py": "def decode_chunks(chunks: list[bytes]) -> str:\n    return ''.join(c.decode('utf-8', errors='replace') for c in chunks)\n",
            "stream.py": "from codec import decode_chunks\n\ndef roundtrip(text: str, size: int) -> str:\n    raw = text.encode('utf-8')\n    return decode_chunks([raw[i:i+size] for i in range(0, len(raw), size)])\n",
            "test_pkg.py": "import unittest\nfrom stream import roundtrip\n\nclass T(unittest.TestCase):\n    def test_thai(self):\n        s = 'ตรวจสอบระบบสำเร็จ'\n        self.assertEqual(roundtrip(s, 4), s)\n",
        },
        {"codec.py": "import codecs\n\ndef decode_chunks(chunks: list[bytes]) -> str:\n    dec = codecs.getincrementaldecoder('utf-8')()\n    return ''.join(dec.decode(c) for c in chunks) + dec.decode(b'', final=True)\n"},
        replay=True,
    ),
    _mf(
        "m56_mf_013", "mf_env_merge_allowlist",
        "Fix env builder that copies disallowed keys into worker subprocess environment.",
        "build_env retains only keys explicitly present in ALLOWED.",
        {
            "policy.py": "ALLOWED = {'PATH', 'LANG', 'TERM'}\n",
            "envbuild.py": "from policy import ALLOWED\n\ndef build_env(raw: dict[str, str]) -> dict[str, str]:\n    return dict(raw)\n",
            "test_pkg.py": "import unittest\nfrom envbuild import build_env\n\nclass T(unittest.TestCase):\n    def test_filters(self):\n        out = build_env({'PATH': '/bin', 'DB_PASS': 'x', 'LANG': 'C'})\n        self.assertEqual(out, {'PATH': '/bin', 'LANG': 'C'})\n",
        },
        {"envbuild.py": "from policy import ALLOWED\n\ndef build_env(raw: dict[str, str]) -> dict[str, str]:\n    return {k: v for k, v in raw.items() if k in ALLOWED}\n"},
    ),
    _mf(
        "m56_mf_014", "mf_approval_gate_py",
        "Fix approval validator that accepts an approval issued for a different command SHA-256.",
        "is_valid_approval requires exact command_sha256, workspace_id, and status='APPROVED'.",
        {
            "models.py": "def norm_hex(s: str) -> str:\n    return (s or '').strip().lower()\n",
            "gate.py": "from models import norm_hex\n\ndef is_valid_approval(rec: dict, ws: str, sha: str) -> bool:\n    return rec.get('status') == 'APPROVED' and rec.get('workspace_id') == ws\n",
            "test_pkg.py": "import unittest\nfrom gate import is_valid_approval\n\nclass T(unittest.TestCase):\n    def test_sha_bound(self):\n        rec = {'status': 'APPROVED', 'workspace_id': 'w1', 'command_sha256': 'aaa'}\n        self.assertFalse(is_valid_approval(rec, 'w1', 'bbb'))\n        self.assertTrue(is_valid_approval(rec, 'w1', 'AAA'))\n",
        },
        {"gate.py": "from models import norm_hex\n\ndef is_valid_approval(rec: dict, ws: str, sha: str) -> bool:\n    return rec.get('status') == 'APPROVED' and rec.get('workspace_id') == ws and norm_hex(rec.get('command_sha256', '')) == norm_hex(sha)\n"},
    ),
    _mf(
        "m56_mf_015", "mf_pagination_bounds",
        "Fix paginator returning overlapping items between page 1 and page 2.",
        "get_page uses 1-based offset (page - 1) * page_size.",
        {
            "mathutil.py": "def offset(page: int, size: int) -> int:\n    return max(0, page * size - size + 1 if page > 1 else 0)\n",
            "pager.py": "from mathutil import offset\n\ndef get_page(items: list, page: int, size: int) -> list:\n    start = offset(page, size)\n    return items[start:start + size]\n",
            "test_pkg.py": "import unittest\nfrom pager import get_page\n\nclass T(unittest.TestCase):\n    def test_no_gap_or_overlap(self):\n        data = [1, 2, 3, 4, 5, 6]\n        self.assertEqual(get_page(data, 1, 2), [1, 2])\n        self.assertEqual(get_page(data, 2, 2), [3, 4])\n        self.assertEqual(get_page(data, 3, 2), [5, 6])\n",
        },
        {"mathutil.py": "def offset(page: int, size: int) -> int:\n    return max(0, (max(1, page) - 1) * max(1, size))\n"},
    ),
    _mf(
        "m56_mf_016", "mf_config_merge_deep",
        "Fix config loader that shallow-overwrites nested dictionaries instead of deep-merging.",
        "load_effective preserves sibling keys inside nested config sections.",
        {
            "merge.py": "def deep_merge(base: dict, over: dict) -> dict:\n    out = dict(base)\n    out.update(over)\n    return out\n",
            "cfg.py": "from merge import deep_merge\n\ndef load_effective(defaults: dict, user: dict) -> dict:\n    return deep_merge(defaults, user)\n",
            "test_pkg.py": "import unittest\nfrom cfg import load_effective\n\nclass T(unittest.TestCase):\n    def test_nested(self):\n        d = {'limits': {'cpu': 10, 'ram': 256}}\n        u = {'limits': {'ram': 512}}\n        self.assertEqual(load_effective(d, u), {'limits': {'cpu': 10, 'ram': 512}})\n",
        },
        {"merge.py": "def deep_merge(base: dict, over: dict) -> dict:\n    out = dict(base)\n    for k, v in over.items():\n        if isinstance(v, dict) and isinstance(out.get(k), dict):\n            out[k] = deep_merge(out[k], v)\n        else:\n            out[k] = v\n    return out\n"},
    ),
    _mf(
        "m56_mf_017", "mf_json_canonical",
        "Fix digest helper so dict key order never changes the computed SHA-256.",
        "canonical_sha256 sorts dictionary keys recursively.",
        {
            "canon.py": "import json\ndef dumps(obj) -> str:\n    return json.dumps(obj, separators=(',', ':'))\n",
            "sign.py": "import hashlib\nfrom canon import dumps\n\ndef canonical_sha256(obj) -> str:\n    return hashlib.sha256(dumps(obj).encode('utf-8')).hexdigest()\n",
            "test_pkg.py": "import unittest\nfrom sign import canonical_sha256\n\nclass T(unittest.TestCase):\n    def test_order_independent(self):\n        self.assertEqual(canonical_sha256({'a': 1, 'b': 2}), canonical_sha256({'b': 2, 'a': 1}))\n",
        },
        {"canon.py": "import json\ndef dumps(obj) -> str:\n    return json.dumps(obj, sort_keys=True, separators=(',', ':'))\n"},
    ),
    _mf(
        "m56_mf_018", "mf_dedup_preserve_order",
        "Fix deduplicator that destroys input order by converting to a set.",
        "dedup_items keeps the first occurrence order.",
        {
            "norm.py": "def key_of(x: str) -> str:\n    return x.strip().lower()\n",
            "dedup.py": "from norm import key_of\n\ndef dedup_items(items: list[str]) -> list[str]:\n    seen = {}\n    for x in items:\n        seen[key_of(x)] = x\n    return sorted(seen.values())\n",
            "test_pkg.py": "import unittest\nfrom dedup import dedup_items\n\nclass T(unittest.TestCase):\n    def test_order(self):\n        self.assertEqual(dedup_items(['Z', 'a', 'z', 'B', 'A']), ['Z', 'a', 'B'])\n",
        },
        {"dedup.py": "from norm import key_of\n\ndef dedup_items(items: list[str]) -> list[str]:\n    seen = set()\n    out = []\n    for x in items:\n        k = key_of(x)\n        if k not in seen:\n            seen.add(k)\n            out.append(x)\n    return out\n"},
    ),
    _mf(
        "m56_mf_019", "mf_rate_window",
        "Fix sliding-window rate limiter that forgets to prune expired timestamps.",
        "allow_event drops timestamps older than or equal to now - window.",
        {
            "window.py": "def prune(ts: list[float], now: float, window: float) -> list[float]:\n    return list(ts)\n",
            "rate.py": "from window import prune\n\ndef allow_event(ts: list[float], now: float, window: float, limit: int) -> tuple[bool, list[float]]:\n    cur = prune(ts, now, window)\n    if len(cur) >= limit:\n        return False, cur\n    cur.append(now)\n    return True, cur\n",
            "test_pkg.py": "import unittest\nfrom rate import allow_event\n\nclass T(unittest.TestCase):\n    def test_expires(self):\n        ok, ts = allow_event([1.0, 2.0], 15.0, 10.0, 2)\n        self.assertTrue(ok)\n        self.assertEqual(ts, [15.0])\n",
        },
        {"window.py": "def prune(ts: list[float], now: float, window: float) -> list[float]:\n    cutoff = now - window\n    return [t for t in ts if t > cutoff]\n"},
    ),
    _mf(
        "m56_mf_020", "mf_interval_merge",
        "Fix interval merger that skips touching intervals [1, 3] and [3, 5].",
        "merge_intervals merges overlapping and adjacent intervals.",
        {
            "overlap.py": "def overlaps(a: tuple[int, int], b: tuple[int, int]) -> bool:\n    return b[0] < a[1]\n",
            "merger.py": "from overlap import overlaps\n\ndef merge_intervals(ivs: list[tuple[int, int]]) -> list[tuple[int, int]]:\n    if not ivs:\n        return []\n    s = sorted(ivs)\n    out = [s[0]]\n    for cur in s[1:]:\n        if overlaps(out[-1], cur):\n            out[-1] = (out[-1][0], max(out[-1][1], cur[1]))\n        else:\n            out.append(cur)\n    return out\n",
            "test_pkg.py": "import unittest\nfrom merger import merge_intervals\n\nclass T(unittest.TestCase):\n    def test_touching(self):\n        self.assertEqual(merge_intervals([(1, 3), (3, 5), (8, 9)]), [(1, 5), (8, 9)])\n",
        },
        {"overlap.py": "def overlaps(a: tuple[int, int], b: tuple[int, int]) -> bool:\n    return b[0] <= a[1]\n"},
        replay=True,
    ),
    _mf(
        "m56_mf_021", "mf_circuit_breaker",
        "Fix circuit breaker staying open even after cooldown elapsed.",
        "allow_request transitions from OPEN to HALF_OPEN once now >= opened_at + cooldown.",
        {
            "state.py": "class Breaker:\n    def __init__(self, threshold: int, cooldown: float):\n        self.threshold = threshold\n        self.cooldown = cooldown\n        self.failures = 0\n        self.opened_at = None\n",
            "cb.py": "from state import Breaker\n\ndef allow_request(b: Breaker, now: float) -> bool:\n    if b.opened_at is None:\n        return True\n    return False\n",
            "test_pkg.py": "import unittest\nfrom state import Breaker\nfrom cb import allow_request\n\nclass T(unittest.TestCase):\n    def test_cooldown(self):\n        b = Breaker(2, 5.0)\n        b.opened_at = 10.0\n        self.assertFalse(allow_request(b, 14.0))\n        self.assertTrue(allow_request(b, 15.0))\n",
        },
        {"cb.py": "from state import Breaker\n\ndef allow_request(b: Breaker, now: float) -> bool:\n    if b.opened_at is None:\n        return True\n    return now >= b.opened_at + b.cooldown\n"},
    ),
    _mf(
        "m56_mf_022", "mf_manifest_check",
        "Fix manifest verifier that ignores missing files on disk.",
        "verify_manifest reports MISSING_FILE when an entry is absent from the actual digest map.",
        {
            "diff.py": "def missing_keys(expected: dict, actual: dict) -> list[str]:\n    return []\n",
            "manifest.py": "from diff import missing_keys\n\ndef verify_manifest(expected: dict[str, str], actual: dict[str, str]) -> list[str]:\n    errs = [f'MISSING:{k}' for k in missing_keys(expected, actual)]\n    for k, v in expected.items():\n        if k in actual and actual[k] != v:\n            errs.append(f'MISMATCH:{k}')\n    return sorted(errs)\n",
            "test_pkg.py": "import unittest\nfrom manifest import verify_manifest\n\nclass T(unittest.TestCase):\n    def test_missing(self):\n        self.assertEqual(verify_manifest({'a': '1', 'b': '2'}, {'a': '1'}), ['MISSING:b'])\n",
        },
        {"diff.py": "def missing_keys(expected: dict, actual: dict) -> list[str]:\n    return sorted(k for k in expected if k not in actual)\n"},
    ),
    _mf(
        "m56_mf_023", "mf_role_rbac",
        "Fix RBAC helper granting write access to readonly viewers.",
        "can_perform returns False for viewer role on write/delete actions.",
        {
            "perms.py": "MATRIX = {'admin': {'read', 'write', 'delete'}, 'editor': {'read', 'write'}, 'viewer': {'read'}}\n",
            "authz.py": "from perms import MATRIX\n\ndef can_perform(role: str, action: str) -> bool:\n    return role in MATRIX\n",
            "test_pkg.py": "import unittest\nfrom authz import can_perform\n\nclass T(unittest.TestCase):\n    def test_viewer(self):\n        self.assertTrue(can_perform('viewer', 'read'))\n        self.assertFalse(can_perform('viewer', 'write'))\n        self.assertFalse(can_perform('unknown', 'read'))\n",
        },
        {"authz.py": "from perms import MATRIX\n\ndef can_perform(role: str, action: str) -> bool:\n    return action in MATRIX.get(role, set())\n"},
    ),
    _mf(
        "m56_mf_024", "mf_safe_div_stats",
        "Fix summary stats service crashing on empty sample list.",
        "summarize returns {'count': 0, 'mean': 0.0, 'max': None} when samples is empty.",
        {
            "calc.py": "def mean(xs: list[float]) -> float:\n    return sum(xs) / len(xs)\n",
            "stats.py": "from calc import mean\n\ndef summarize(xs: list[float]) -> dict:\n    if not xs:\n        return {'count': 0, 'mean': 0.0, 'max': None}\n    return {'count': len(xs), 'mean': mean(xs), 'max': max(xs)}\n",
            "test_pkg.py": "import unittest\nfrom calc import mean\nfrom stats import summarize\n\nclass T(unittest.TestCase):\n    def test_empty(self):\n        self.assertEqual(mean([]), 0.0)\n        self.assertEqual(summarize([]), {'count': 0, 'mean': 0.0, 'max': None})\n",
        },
        {"calc.py": "def mean(xs: list[float]) -> float:\n    return sum(xs) / len(xs) if xs else 0.0\n"},
    ),
    _mf(
        "m56_mf_025", "mf_slug_sanitize",
        "Fix slugifier producing leading/trailing hyphens and consecutive dashes.",
        "make_project_id outputs clean lowercase kebab-case without edge hyphens.",
        {
            "slug.py": "import re\ndef slugify(text: str) -> str:\n    return re.sub(r'[^a-z0-9]+', '-', text.lower())\n",
            "projects.py": "from slug import slugify\n\ndef make_project_id(name: str) -> str:\n    return slugify(name)\n",
            "test_pkg.py": "import unittest\nfrom projects import make_project_id\n\nclass T(unittest.TestCase):\n    def test_clean(self):\n        self.assertEqual(make_project_id('  My -- App!  '), 'my-app')\n",
        },
        {"slug.py": "import re\ndef slugify(text: str) -> str:\n    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')\n"},
    ),
    _mf(
        "m56_mf_026", "mf_csv_quote_escape",
        "Fix CSV serializer that fails to quote fields containing commas.",
        "format_row quotes fields containing commas or quotes properly using csv module.",
        {
            "fmt.py": "def join_fields(fields: list[str]) -> str:\n    return ','.join(fields)\n",
            "export.py": "from fmt import join_fields\n\ndef format_row(fields: list[str]) -> str:\n    return join_fields(fields)\n",
            "test_pkg.py": "import unittest\nfrom export import format_row\n\nclass T(unittest.TestCase):\n    def test_commas(self):\n        self.assertEqual(format_row(['a,b', 'c']), '\"a,b\",c')\n",
        },
        {"fmt.py": "import csv, io\ndef join_fields(fields: list[str]) -> str:\n    buf = io.StringIO()\n    csv.writer(buf, lineterminator='').writerow(fields)\n    return buf.getvalue()\n"},
    ),
    _mf(
        "m56_mf_027", "mf_budget_guard",
        "Fix cost tracker comparing strictly greater instead of >= against hard budget cap.",
        "can_spend returns False when spent + cost exceeds limit, True when equal.",
        {
            "rules.py": "def within_cap(spent: int, cost: int, cap: int) -> bool:\n    return spent + cost < cap\n",
            "billing.py": "from rules import within_cap\n\ndef can_spend(spent: int, cost: int, cap: int) -> bool:\n    return cost >= 0 and within_cap(spent, cost, cap)\n",
            "test_pkg.py": "import unittest\nfrom billing import can_spend\n\nclass T(unittest.TestCase):\n    def test_exact_cap(self):\n        self.assertTrue(can_spend(70, 30, 100))\n        self.assertFalse(can_spend(70, 31, 100))\n",
        },
        {"rules.py": "def within_cap(spent: int, cost: int, cap: int) -> bool:\n    return spent + cost <= cap\n"},
    ),
    _mf(
        "m56_mf_028", "mf_ttl_cache",
        "Fix TTL cache treating expired entries as hits because comparison is reversed.",
        "get_live returns None when now >= expires_at.",
        {
            "expiry.py": "def is_expired(expires_at: float, now: float) -> bool:\n    return now < expires_at\n",
            "ttl.py": "from expiry import is_expired\n\ndef get_live(entry: tuple[str, float], now: float):\n    val, exp = entry\n    return None if is_expired(exp, now) else val\n",
            "test_pkg.py": "import unittest\nfrom ttl import get_live\n\nclass T(unittest.TestCase):\n    def test_ttl(self):\n        self.assertEqual(get_live(('v', 10.0), 5.0), 'v')\n        self.assertIsNone(get_live(('v', 10.0), 10.0))\n",
        },
        {"expiry.py": "def is_expired(expires_at: float, now: float) -> bool:\n    return now >= expires_at\n"},
        replay=True,
    ),
    _mf(
        "m56_mf_029", "mf_dep_missing_check",
        "Fix workflow validator ignoring dependsOn references to nonexistent step keys.",
        "validate_deps reports UNKNOWN_DEP:<key> for dangling references.",
        {
            "keys.py": "def known_keys(steps: list[dict]) -> set[str]:\n    return {s['key'] for s in steps}\n",
            "check.py": "from keys import known_keys\n\ndef validate_deps(steps: list[dict]) -> list[str]:\n    return []\n",
            "test_pkg.py": "import unittest\nfrom check import validate_deps\n\nclass T(unittest.TestCase):\n    def test_dangling(self):\n        errs = validate_deps([{'key': 'a', 'deps': ['ghost']}])\n        self.assertEqual(errs, ['a:UNKNOWN_DEP:ghost'])\n",
        },
        {"check.py": "from keys import known_keys\n\ndef validate_deps(steps: list[dict]) -> list[str]:\n    valid = known_keys(steps)\n    errs = []\n    for s in steps:\n        for d in s.get('deps', []):\n            if d not in valid:\n                errs.append(f\"{s['key']}:UNKNOWN_DEP:{d}\")\n    return sorted(errs)\n"},
    ),
    _mf(
        "m56_mf_030", "mf_log_level_filter",
        "Fix logger filter comparing level names alphabetically instead of severity rank.",
        "filter_logs with min_level='WARN' keeps WARN and ERROR, drops INFO and DEBUG.",
        {
            "levels.py": "RANK = {'DEBUG': 10, 'INFO': 20, 'WARN': 30, 'ERROR': 40}\n",
            "logfilter.py": "from levels import RANK\n\ndef filter_logs(entries: list[dict], min_level: str) -> list[dict]:\n    return [e for e in entries if e['level'] >= min_level]\n",
            "test_pkg.py": "import unittest\nfrom logfilter import filter_logs\n\nclass T(unittest.TestCase):\n    def test_rank(self):\n        rows = [{'level': 'DEBUG'}, {'level': 'INFO'}, {'level': 'WARN'}, {'level': 'ERROR'}]\n        self.assertEqual([r['level'] for r in filter_logs(rows, 'WARN')], ['WARN', 'ERROR'])\n",
        },
        {"logfilter.py": "from levels import RANK\n\ndef filter_logs(entries: list[dict], min_level: str) -> list[dict]:\n    threshold = RANK[min_level]\n    return [e for e in entries if RANK.get(e['level'], 0) >= threshold]\n"},
    ),
    _mf(
        "m56_mf_031", "mf_batch_chunker",
        "Fix batch chunker dropping trailing partial chunk.",
        "chunk_list yields all items including the final shorter batch.",
        {
            "slicer.py": "def chunk_list(items: list, size: int) -> list[list]:\n    full = (len(items) // size) * size\n    return [items[i:i + size] for i in range(0, full, size)]\n",
            "batcher.py": "from slicer import chunk_list\n\ndef make_batches(items: list, size: int) -> list[list]:\n    return chunk_list(items, size)\n",
            "test_pkg.py": "import unittest\nfrom batcher import make_batches\n\nclass T(unittest.TestCase):\n    def test_remainder(self):\n        self.assertEqual(make_batches([1, 2, 3, 4, 5], 2), [[1, 2], [3, 4], [5]])\n",
        },
        {"slicer.py": "def chunk_list(items: list, size: int) -> list[list]:\n    return [items[i:i + size] for i in range(0, len(items), max(1, size))]\n"},
    ),
    _mf(
        "m56_mf_032", "mf_tenant_prefix",
        "Fix storage key builder permitting cross-tenant prefix collision ('u1' vs 'u10').",
        "is_owned_key checks separator boundary '<tenant>/' after the tenant ID.",
        {
            "keys.py": "def tenant_prefix(tenant: str) -> str:\n    return f'{tenant}'\n",
            "access.py": "from keys import tenant_prefix\n\ndef is_owned_key(tenant: str, key: str) -> bool:\n    return key.startswith(tenant_prefix(tenant))\n",
            "test_pkg.py": "import unittest\nfrom access import is_owned_key\n\nclass T(unittest.TestCase):\n    def test_boundary(self):\n        self.assertTrue(is_owned_key('u1', 'u1/file.txt'))\n        self.assertFalse(is_owned_key('u1', 'u10/file.txt'))\n",
        },
        {"keys.py": "def tenant_prefix(tenant: str) -> str:\n    return f'{tenant}/'\n"},
    ),
    _mf(
        "m56_mf_033", "mf_weighted_avg",
        "Fix evaluation score aggregator returning unweighted mean instead of weighted mean.",
        "weighted_score multiplies each score by its weight and divides by total weight.",
        {
            "weights.py": "def total_weight(pairs: list[tuple[float, float]]) -> float:\n    return sum(w for _, w in pairs)\n",
            "scorer.py": "from weights import total_weight\n\ndef weighted_score(pairs: list[tuple[float, float]]) -> float:\n    if not pairs:\n        return 0.0\n    return sum(s for s, _ in pairs) / len(pairs)\n",
            "test_pkg.py": "import unittest\nfrom scorer import weighted_score\n\nclass T(unittest.TestCase):\n    def test_weighted(self):\n        self.assertAlmostEqual(weighted_score([(1.0, 3.0), (0.0, 1.0)]), 0.75)\n",
        },
        {"scorer.py": "from weights import total_weight\n\ndef weighted_score(pairs: list[tuple[float, float]]) -> float:\n    tw = total_weight(pairs)\n    if tw <= 0:\n        return 0.0\n    return sum(s * w for s, w in pairs) / tw\n"},
    ),
    _mf(
        "m56_mf_034", "mf_exit_summary",
        "Fix test runner aggregator treating non-zero exit codes as warnings instead of failures.",
        "overall_status returns 'FAILED' whenever any suite exit_code != 0.",
        {
            "status.py": "def is_ok(code: int) -> bool:\n    return code == 0\n",
            "summary.py": "from status import is_ok\n\ndef overall_status(codes: list[int]) -> str:\n    return 'PASS' if any(is_ok(c) for c in codes) else 'FAILED'\n",
            "test_pkg.py": "import unittest\nfrom summary import overall_status\n\nclass T(unittest.TestCase):\n    def test_all_must_pass(self):\n        self.assertEqual(overall_status([0, 1, 0]), 'FAILED')\n        self.assertEqual(overall_status([0, 0]), 'PASS')\n",
        },
        {"summary.py": "from status import is_ok\n\ndef overall_status(codes: list[int]) -> str:\n    return 'PASS' if codes and all(is_ok(c) for c in codes) else 'FAILED'\n"},
    ),
    _mf(
        "m56_mf_035", "mf_safe_zip_name",
        "Fix archive member validator allowing Windows backslashes and leading slashes.",
        "is_safe_member rejects empty strings, NUL, backslashes, leading '/', and '..' segments.",
        {
            "rules.py": "def has_parent_ref(name: str) -> bool:\n    return '..' in name.split('/')\n",
            "archive.py": "from rules import has_parent_ref\n\ndef is_safe_member(name: str) -> bool:\n    return bool(name) and not has_parent_ref(name)\n",
            "test_pkg.py": "import unittest\nfrom archive import is_safe_member\n\nclass T(unittest.TestCase):\n    def test_zip_slip(self):\n        self.assertFalse(is_safe_member('../evil.txt'))\n        self.assertFalse(is_safe_member('/etc/passwd'))\n        self.assertFalse(is_safe_member('a\\\\..\\\\b'))\n        self.assertTrue(is_safe_member('src/app.py'))\n",
        },
        {"archive.py": "from rules import has_parent_ref\n\ndef is_safe_member(name: str) -> bool:\n    if not name or '\\0' in name or '\\\\' in name or name.startswith('/'):\n        return False\n    return not has_parent_ref(name)\n"},
    ),
]
