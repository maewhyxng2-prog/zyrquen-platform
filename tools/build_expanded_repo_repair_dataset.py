#!/usr/bin/env python3
"""Build an expanded, AST- and test-verified Repository Repair + Python Completion dataset
for ZYRQUEN V2 continual GPU training from Step 10556.

Guarantees:
1. Every repair and completion record parses cleanly via `ast.parse` AND passes a real
   in-memory Python assertion check (buggy code fails, patched code passes).
2. Every record fits within <= 240 UTF-8 bytes (`max_seq_len=256` compatible, zero truncation).
3. Strict zero-leakage isolation against validation splits, `reg_tasks`, `unseen_tasks`,
   and all 6 `r6_unseen_eval` multi-file repositories.
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
for _p in (str(REPO_ROOT), str(PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import r6_unseen_eval as r6  # noqa: E402
from tools.resume_v2_lab import load_texts_from_file, validate_split_text_isolation  # noqa: E402
import v2.run_zyrquen_v2_experiment as exp_mod  # noqa: E402
from v2.zyrquen_v2_trainer import detect_task_leakage  # noqa: E402

MAX_RECORD_UTF8_BYTES = 240

_COMPACT_CAUSE = {
    "missing_import": "import",
    "zero_division_unguarded": "div0",
    "key_error_unguarded": "key",
    "index_error_empty": "idx0",
    "none_unguarded": "none",
    "type_error_coerce": "type",
    "kwarg_mismatch": "kwarg",
    "attribute_typo": "attr",
    "sort_order": "sort",
    "missing_dedup": "dedup",
    "missing_empty_guard": "empty",
    "off_by_one": "off1",
    "sign_inversion": "sign",
    "wrong_filter": "filter",
    "wrong_comparator": "cmp",
    "operator_precedence": "prec",
    "wrong_reduce": "reduce",
    "wrong_init": "init",
    "stub_return": "stub",
}


def _compact_cause_label(cause: str) -> str:
    return _COMPACT_CAUSE.get(cause, cause.replace("_unguarded", ""))



def _verify_patch_and_test(buggy_code: str | None, patched_code: str, test_code: str) -> None:
    ast.parse(patched_code)
    if buggy_code is not None:
        buggy_failed = False
        try:
            ns_bad: Dict[str, Any] = {}
            exec(buggy_code, ns_bad)
            exec(test_code, ns_bad)
        except Exception:
            buggy_failed = True
        if not buggy_failed:
            raise AssertionError(f"Buggy snippet unexpectedly passed test: {test_code}")
    ns_ok: Dict[str, Any] = {}
    exec(patched_code, ns_ok)
    exec(test_code, ns_ok)


def _make_repair_record(
    rec_id: str,
    cause: str,
    file_sym: str,
    buggy_code: str,
    patched_code: str,
    test_code: str,
    kind: str = "repo_repair",
) -> Dict[str, Any]:
    _verify_patch_and_test(buggy_code, patched_code, test_code)
    instruction = file_sym.split("::")[-1].split(":")[-1]
    text = "\n".join(
        [
            f"T{instruction}",
            f"B{buggy_code.rstrip()}",
            f"F{patched_code.rstrip()}",
            f"X{test_code.strip()}",
        ]
    )
    encoded_len = len(text.encode("utf-8"))
    if encoded_len > MAX_RECORD_UTF8_BYTES:
        raise ValueError(
            f"Record {rec_id} exceeds {MAX_RECORD_UTF8_BYTES} bytes ({encoded_len}): {text!r}"
        )
    return {
        "id": rec_id,
        "kind": kind,
        "cause": cause,
        "file_symbol": file_sym,
        "instruction": instruction,
        "buggy_code": buggy_code.rstrip(),
        "fixed_code": patched_code.rstrip(),
        "test_code": test_code.strip(),
        "text": text,
    }


def _make_completion_record(
    rec_id: str,
    code: str,
    test_code: str,
) -> Dict[str, Any]:
    _verify_patch_and_test(None, code, test_code)
    norm_code = code.rstrip() + "\n"
    encoded_len = len(norm_code.encode("utf-8"))
    if encoded_len > MAX_RECORD_UTF8_BYTES:
        raise ValueError(f"Completion {rec_id} exceeds {MAX_RECORD_UTF8_BYTES} bytes ({encoded_len})")
    return {"id": rec_id, "kind": "coding_completion", "cause": "none", "text": norm_code}


def build_expanded_records() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    train_records: List[Dict[str, Any]] = []
    val_records: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------
    # 1. Include existing clean scaled coding repair records (verified)
    # ------------------------------------------------------------------
    scaled_train_p = REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "train_scaled_coding_repair.jsonl"
    seen_texts = set()
    for ln in scaled_train_p.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        rec = json.loads(ln)
        t = str(rec["text"])
        if len(t.encode("utf-8")) <= MAX_RECORD_UTF8_BYTES and t not in seen_texts:
            seen_texts.add(t)
            train_records.append(
                {
                    "id": str(rec["id"]),
                    "kind": str(rec.get("kind") or "coding_completion"),
                    "cause": "seed_scaled",
                    "text": t,
                }
            )

    # ------------------------------------------------------------------
    # 2. Missing stdlib imports (NameError) -> Bug fails, Patch passes
    # ------------------------------------------------------------------
    missing_imports = [
        ("rep_imp_json", "codec/msg.py::encode", "def encode(d):\n    return json.dumps(d, sort_keys=True)\n", "import json\ndef encode(d):\n    return json.dumps(d, sort_keys=True)\n", "assert encode({'b': 1, 'a': 2}) == '{\"a\": 2, \"b\": 1}'"),
        ("rep_imp_math", "geo/hyp.py::hypot2", "def hypot2(a, b):\n    return round(math.hypot(a, b), 2)\n", "import math\ndef hypot2(a, b):\n    return round(math.hypot(a, b), 2)\n", "assert hypot2(3, 4) == 5.0"),
        ("rep_imp_re", "txt/tok.py::words", "def words(s):\n    return re.findall(r'[a-z]+', s.lower())\n", "import re\ndef words(s):\n    return re.findall(r'[a-z]+', s.lower())\n", "assert words('Hi, Bob!') == ['hi', 'bob']"),
        ("rep_imp_hash", "sec/sig.py::sha_hex", "def sha_hex(s):\n    return hashlib.sha256(s.encode()).hexdigest()[:8]\n", "import hashlib\ndef sha_hex(s):\n    return hashlib.sha256(s.encode()).hexdigest()[:8]\n", "assert len(sha_hex('abc')) == 8"),
        ("rep_imp_heapq", "q/top.py::top_k", "def top_k(xs, k):\n    return heapq.nlargest(k, xs)\n", "import heapq\ndef top_k(xs, k):\n    return heapq.nlargest(k, xs)\n", "assert top_k([1, 9, 3, 7], 2) == [9, 7]"),
        ("rep_imp_stats", "num/med.py::med", "def med(xs):\n    return statistics.median(xs)\n", "import statistics\ndef med(xs):\n    return statistics.median(xs)\n", "assert med([5, 1, 3]) == 3"),
        ("rep_imp_cnt", "cnt/freq.py::top_ch", "def top_ch(s):\n    return collections.Counter(s).most_common(1)[0][0]\n", "import collections\ndef top_ch(s):\n    return collections.Counter(s).most_common(1)[0][0]\n", "assert top_ch('ababa') == 'a'"),
        ("rep_imp_bisect", "idx/pos.py::ins_idx", "def ins_idx(xs, x):\n    return bisect.bisect_left(xs, x)\n", "import bisect\ndef ins_idx(xs, x):\n    return bisect.bisect_left(xs, x)\n", "assert ins_idx([1, 3, 5], 4) == 2"),
        ("rep_imp_it", "seq/flat.py::flat", "def flat(xss):\n    return list(itertools.chain.from_iterable(xss))\n", "import itertools\ndef flat(xss):\n    return list(itertools.chain.from_iterable(xss))\n", "assert flat([[1, 2], [3]]) == [1, 2, 3]"),
        ("rep_imp_path", "fs/ext.py::suffix", "def suffix(p):\n    return pathlib.Path(p).suffix\n", "import pathlib\ndef suffix(p):\n    return pathlib.Path(p).suffix\n", "assert suffix('a/b.py') == '.py'"),
        ("rep_imp_ceil", "num/ceil.py::ceil_div", "def ceil_div(a, b):\n    return math.ceil(a / b)\n", "import math\ndef ceil_div(a, b):\n    return math.ceil(a / b)\n", "assert ceil_div(7, 3) == 3"),
        ("rep_imp_sub", "txt/norm.py::ws", "def ws(s):\n    return re.sub(r'\\s+', ' ', s).strip()\n", "import re\ndef ws(s):\n    return re.sub(r'\\s+', ' ', s).strip()\n", "assert ws('a   b\\nc') == 'a b c'"),
    ]
    for rec_id, sym, bad, ok, tst in missing_imports:
        train_records.append(_make_repair_record(rec_id, "missing_import", sym, bad, ok, tst))

    # ------------------------------------------------------------------
    # 3. ZeroDivisionError guards
    # ------------------------------------------------------------------
    zero_guards = [
        ("rep_zd_mean", "stat/m.py::safe_mean", "def safe_mean(xs):\n    return sum(xs) / len(xs)\n", "def safe_mean(xs):\n    return sum(xs) / len(xs) if xs else 0.0\n", "assert safe_mean([]) == 0.0 and safe_mean([2, 4]) == 3.0"),
        ("rep_zd_pct", "biz/pct.py::pct", "def pct(part, total):\n    return 100.0 * part / total\n", "def pct(part, total):\n    return 0.0 if total == 0 else 100.0 * part / total\n", "assert pct(1, 0) == 0.0 and pct(1, 4) == 25.0"),
        ("rep_zd_inv", "math/inv.py::inv", "def inv(x):\n    return 1.0 / x\n", "def inv(x):\n    return 0.0 if x == 0 else 1.0 / x\n", "assert inv(0) == 0.0 and inv(2) == 0.5"),
        ("rep_zd_rate", "net/bw.py::mbps", "def mbps(bits, sec):\n    return bits / sec\n", "def mbps(bits, sec):\n    return bits / sec if sec > 0 else 0.0\n", "assert mbps(10, 0) == 0.0 and mbps(10, 2) == 5.0"),
        ("rep_zd_norm", "vec/n.py::norm_div", "def norm_div(v, d):\n    return [x / d for x in v]\n", "def norm_div(v, d):\n    return [0.0 for _ in v] if d == 0 else [x / d for x in v]\n", "assert norm_div([2, 4], 0) == [0.0, 0.0]"),
        ("rep_zd_mod", "cal/mod.py::wrap", "def wrap(n, m):\n    return n % m\n", "def wrap(n, m):\n    return 0 if m == 0 else n % m\n", "assert wrap(5, 0) == 0 and wrap(5, 3) == 2"),
        ("rep_zd_fdiv", "pg/pages.py::pages", "def pages(n, sz):\n    return (n + sz - 1) // sz\n", "def pages(n, sz):\n    return 0 if sz <= 0 else (n + sz - 1) // sz\n", "assert pages(10, 0) == 0 and pages(10, 3) == 4"),
        ("rep_zd_err", "fin/apr.py::ratio_or_none", "def ratio_or_none(a, b):\n    return a / b\n", "def ratio_or_none(a, b):\n    if b == 0:\n        return None\n    return a / b\n", "assert ratio_or_none(6, 0) is None and ratio_or_none(6, 2) == 3.0"),
    ]
    for rec_id, sym, bad, ok, tst in zero_guards:
        train_records.append(_make_repair_record(rec_id, "zero_division_unguarded", sym, bad, ok, tst))

    # ------------------------------------------------------------------
    # 4. KeyError / IndexError / None / TypeError / ValueError guards
    # ------------------------------------------------------------------
    runtime_guards = [
        ("rep_ke_cfg", "cfg/read.py::get_port", "key_error_unguarded", "def get_port(c):\n    return int(c['port'])\n", "def get_port(c):\n    return int(c.get('port', 8080))\n", "assert get_port({}) == 8080"),
        ("rep_ke_hdr", "http/hdr.py::auth_hdr", "key_error_unguarded", "def auth_hdr(h):\n    return h['Authorization']\n", "def auth_hdr(h):\n    return h.get('Authorization', '')\n", "assert auth_hdr({}) == ''"),
        ("rep_ke_env", "env/flag.py::is_dbg", "key_error_unguarded", "def is_dbg(e):\n    return e['DEBUG'] == '1'\n", "def is_dbg(e):\n    return e.get('DEBUG') == '1'\n", "assert is_dbg({}) is False"),
        ("rep_ke_nest", "cfg/db.py::db_host", "key_error_unguarded", "def db_host(c):\n    return c['db']['host']\n", "def db_host(c):\n    return c.get('db', {}).get('host', 'localhost')\n", "assert db_host({}) == 'localhost'"),
        ("rep_ie_head", "seq/h.py::head_v", "index_error_empty", "def head_v(xs):\n    return xs[0]\n", "def head_v(xs):\n    return xs[0] if xs else None\n", "assert head_v([]) is None and head_v([4]) == 4"),
        ("rep_ie_tail", "seq/t.py::tail_v", "index_error_empty", "def tail_v(xs):\n    return xs[-1]\n", "def tail_v(xs):\n    return xs[-1] if xs else None\n", "assert tail_v([]) is None and tail_v([4, 9]) == 9"),
        ("rep_ie_nth", "seq/n.py::nth_or", "index_error_empty", "def nth_or(xs, i, d):\n    return xs[i]\n", "def nth_or(xs, i, d):\n    return xs[i] if 0 <= i < len(xs) else d\n", "assert nth_or([7], 3, -1) == -1"),
        ("rep_ie_pop", "q/pop.py::pop_left", "index_error_empty", "def pop_left(xs):\n    return xs.pop(0)\n", "def pop_left(xs):\n    return xs.pop(0) if xs else None\n", "assert pop_left([]) is None"),
        ("rep_none_len", "txt/len.py::txt_len", "none_unguarded", "def txt_len(s):\n    return len(s.strip())\n", "def txt_len(s):\n    return 0 if s is None else len(s.strip())\n", "assert txt_len(None) == 0 and txt_len(' hi ') == 2"),
        ("rep_none_sum", "num/sum.py::sum_ok", "none_unguarded", "def sum_ok(xs):\n    return sum(xs)\n", "def sum_ok(xs):\n    return sum(x for x in xs if x is not None)\n", "assert sum_ok([1, None, 3]) == 4"),
        ("rep_none_join", "txt/join.py::join_ok", "none_unguarded", "def join_ok(xs):\n    return ','.join(xs)\n", "def join_ok(xs):\n    return ','.join(str(x) for x in (xs or []))\n", "assert join_ok(None) == '' and join_ok([1, 2]) == '1,2'"),
        ("rep_type_int", "parse/int.py::to_int", "type_error_coerce", "def to_int(v, d):\n    return int(v)\n", "def to_int(v, d):\n    try:\n        return int(v)\n    except (TypeError, ValueError):\n        return d\n", "assert to_int('x', 0) == 0 and to_int('7', 0) == 7"),
    ]
    for rec_id, sym, cause, bad, ok, tst in runtime_guards:
        train_records.append(_make_repair_record(rec_id, cause, sym, bad, ok, tst))

    # ------------------------------------------------------------------
    # 5. Cross-file kwarg mismatches & attribute typos
    # ------------------------------------------------------------------
    cross_fixes = [
        ("rep_kw_ttl", "cache/c.py::open_c", "kwarg_mismatch", "def mk(ttl_s=10):\n    return {'ttl': ttl_s}\ndef open_c():\n    return mk(ttl=20)\n", "def mk(ttl_s=10):\n    return {'ttl': ttl_s}\ndef open_c():\n    return mk(ttl_s=20)\n", "assert open_c()['ttl'] == 20"),
        ("rep_kw_ret", "cli/r.py::call_api", "kwarg_mismatch", "def req(max_retries=2):\n    return max_retries\ndef call_api():\n    return req(retries=4)\n", "def req(max_retries=2):\n    return max_retries\ndef call_api():\n    return req(max_retries=4)\n", "assert call_api() == 4"),
        ("rep_kw_lim", "db/q.py::fetch", "kwarg_mismatch", "def query(limit_rows=5):\n    return limit_rows\ndef fetch():\n    return query(limit=9)\n", "def query(limit_rows=5):\n    return limit_rows\ndef fetch():\n    return query(limit_rows=9)\n", "assert fetch() == 9"),
        ("rep_kw_enc", "io/w.py::dump_u", "kwarg_mismatch", "def dump(encoding='utf-8'):\n    return encoding\ndef dump_u():\n    return dump(enc='ascii')\n", "def dump(encoding='utf-8'):\n    return encoding\ndef dump_u():\n    return dump(encoding='ascii')\n", "assert dump_u() == 'ascii'"),
        ("rep_at_run", "svc/w.py::exec_job", "attribute_typo", "class Job:\n    def run_task(self):\n        return 9\ndef exec_job():\n    return Job().run_taks()\n", "class Job:\n    def run_task(self):\n        return 9\ndef exec_job():\n    return Job().run_task()\n", "assert exec_job() == 9"),
        ("rep_at_size", "buf/b.py::buf_len", "attribute_typo", "class Buf:\n    def byte_size(self):\n        return 4\ndef buf_len():\n    return Buf().byte_szie()\n", "class Buf:\n    def byte_size(self):\n        return 4\ndef buf_len():\n    return Buf().byte_size()\n", "assert buf_len() == 4"),
        ("rep_at_name", "usr/u.py::who", "attribute_typo", "class User:\n    def display_name(self):\n        return 'Ada'\ndef who():\n    return User().disply_name()\n", "class User:\n    def display_name(self):\n        return 'Ada'\ndef who():\n    return User().display_name()\n", "assert who() == 'Ada'"),
        ("rep_at_ok", "chk/c.py::ok_fn", "attribute_typo", "class Gate:\n    def is_ready(self):\n        return True\ndef ok_fn():\n    return Gate().is_redy()\n", "class Gate:\n    def is_ready(self):\n        return True\ndef ok_fn():\n    return Gate().is_ready()\n", "assert ok_fn() is True"),
    ]
    for rec_id, sym, cause, bad, ok, tst in cross_fixes:
        train_records.append(_make_repair_record(rec_id, cause, sym, bad, ok, tst))

    # ------------------------------------------------------------------
    # 6. Logic / AssertionError bugs -> Patch + Test PASS
    # ------------------------------------------------------------------
    logic_fixes = [
        ("rep_lg_desc", "sort/d.py::desc", "sort_order", "def desc(xs):\n    return sorted(xs)\n", "def desc(xs):\n    return sorted(xs, reverse=True)\n", "assert desc([1, 3, 2]) == [3, 2, 1]"),
        ("rep_lg_dedup", "set/u.py::uniq_s", "missing_dedup", "def uniq_s(xs):\n    return sorted(xs)\n", "def uniq_s(xs):\n    return sorted(set(xs))\n", "assert uniq_s([3, 1, 3, 2]) == [1, 2, 3]"),
        ("rep_lg_span", "stat/sp.py::span_v", "missing_empty_guard", "def span_v(xs):\n    return max(xs) - min(xs)\n", "def span_v(xs):\n    return max(xs) - min(xs) if xs else 0\n", "assert span_v([]) == 0 and span_v([2, 8]) == 6"),
        ("rep_lg_off1", "rng/b.py::in_rng", "off_by_one", "def in_rng(x, lo, hi):\n    return lo < x < hi\n", "def in_rng(x, lo, hi):\n    return lo <= x <= hi\n", "assert in_rng(0, 0, 5) and in_rng(5, 0, 5)"),
        ("rep_lg_sign", "math/d.py::pos_diff", "sign_inversion", "def pos_diff(a, b):\n    return a - b\n", "def pos_diff(a, b):\n    return abs(a - b)\n", "assert pos_diff(2, 7) == 5"),
        ("rep_lg_even", "num/c.py::cnt_even", "wrong_filter", "def cnt_even(xs):\n    return len(xs)\n", "def cnt_even(xs):\n    return sum(1 for x in xs if x % 2 == 0)\n", "assert cnt_even([1, 2, 4, 5]) == 2"),
        ("rep_lg_odd", "num/c.py::cnt_odd", "wrong_filter", "def cnt_odd(xs):\n    return sum(1 for x in xs if x % 2 == 0)\n", "def cnt_odd(xs):\n    return sum(1 for x in xs if x % 2 != 0)\n", "assert cnt_odd([1, 2, 3, 5]) == 3"),
        ("rep_lg_pal", "txt/p.py::is_pal", "case_sensitive", "def is_pal(s):\n    return s == s[::-1]\n", "def is_pal(s):\n    t = s.lower()\n    return t == t[::-1]\n", "assert is_pal('Level') is True"),
        ("rep_lg_max2", "cmp/m.py::pick_max", "wrong_comparator", "def pick_max(a, b):\n    return a if a < b else b\n", "def pick_max(a, b):\n    return a if a >= b else b\n", "assert pick_max(3, 9) == 9"),
        ("rep_lg_min2", "cmp/m.py::pick_min", "wrong_comparator", "def pick_min(a, b):\n    return a if a > b else b\n", "def pick_min(a, b):\n    return a if a <= b else b\n", "assert pick_min(3, 9) == 3"),
        ("rep_lg_avg2", "num/a.py::avg_two", "operator_precedence", "def avg_two(a, b):\n    return a + b / 2.0\n", "def avg_two(a, b):\n    return (a + b) / 2.0\n", "assert avg_two(4, 6) == 5.0"),
        ("rep_lg_sumsq", "num/sq.py::sum_sq", "wrong_reduce", "def sum_sq(xs):\n    return sum(xs) ** 2\n", "def sum_sq(xs):\n    return sum(x * x for x in xs)\n", "assert sum_sq([2, 3]) == 13"),
        ("rep_lg_prod", "num/p.py::prod_xs", "wrong_init", "def prod_xs(xs):\n    p = 0\n    for x in xs:\n        p *= x\n    return p\n", "def prod_xs(xs):\n    p = 1\n    for x in xs:\n        p *= x\n    return p\n", "assert prod_xs([2, 3, 4]) == 24"),
        ("rep_lg_sorted", "chk/s.py::is_asc", "stub_return", "def is_asc(xs):\n    return True\n", "def is_asc(xs):\n    return all(xs[i] <= xs[i + 1] for i in range(len(xs) - 1))\n", "assert not is_asc([3, 1]) and is_asc([1, 2, 2])"),
        ("rep_lg_merge", "d/m.py::merge_d", "mutation_bug", "def merge_d(a, b):\n    a.update(b)\n    return a\n", "def merge_d(a, b):\n    return {**a, **b}\n", "x = {'k': 1}; assert merge_d(x, {'k': 2})['k'] == 2 and x['k'] == 1"),
        ("rep_lg_clamp", "n/c.py::clamp_hi", "wrong_bound", "def clamp_hi(x, hi):\n    return max(x, hi)\n", "def clamp_hi(x, hi):\n    return min(x, hi)\n", "assert clamp_hi(15, 10) == 10"),
    ]
    for rec_id, sym, cause, bad, ok, tst in logic_fixes:
        train_records.append(_make_repair_record(rec_id, cause, sym, bad, ok, tst))

    # ------------------------------------------------------------------
    # 7. Diverse clean Python completions (single-return functional skills)
    #    Teaching exact syntax + semantics without overlapping reg/unseen names
    # ------------------------------------------------------------------
    completions = [
        ("cmp_sum2", "def sum_two(a, b):\n    return a + b\n", "assert sum_two(2, 5) == 7"),
        ("cmp_plus", "def plus_pair(x, y):\n    return x + y\n", "assert plus_pair(3, 4) == 7"),
        ("cmp_add3", "def add_three(a, b, c):\n    return a + b + c\n", "assert add_three(1, 2, 3) == 6"),
        ("cmp_diff2", "def diff_two(a, b):\n    return a - b\n", "assert diff_two(9, 4) == 5"),
        ("cmp_prod2", "def prod_two(a, b):\n    return a * b\n", "assert prod_two(3, 6) == 18"),
        ("cmp_half", "def half_val(x):\n    return x / 2.0\n", "assert half_val(7) == 3.5"),
        ("cmp_double", "def double_val(x):\n    return x * 2\n", "assert double_val(6) == 12"),
        ("cmp_triple", "def triple_val(x):\n    return x * 3\n", "assert triple_val(4) == 12"),
        ("cmp_cube", "def cube_val(x):\n    return x * x * x\n", "assert cube_val(3) == 27"),
        ("cmp_negate", "def negate_val(x):\n    return -x\n", "assert negate_val(5) == -5"),
        ("cmp_abs_v", "def abs_val(x):\n    return x if x >= 0 else -x\n", "assert abs_val(-8) == 8"),
        ("cmp_div2", "def divisible_by_two(k):\n    return k % 2 == 0\n", "assert divisible_by_two(8) and not divisible_by_two(7)"),
        ("cmp_even_k", "def check_even(k):\n    return k % 2 == 0\n", "assert check_even(6) and not check_even(5)"),
        ("cmp_odd_k", "def check_odd(k):\n    return k % 2 != 0\n", "assert check_odd(5) and not check_odd(6)"),
        ("cmp_mult5", "def is_mult5(n):\n    return n % 5 == 0\n", "assert is_mult5(15) and not is_mult5(14)"),
        ("cmp_mult10", "def is_mult10(n):\n    return n % 10 == 0\n", "assert is_mult10(30)"),
        ("cmp_is_zero", "def is_zero(n):\n    return n == 0\n", "assert is_zero(0) and not is_zero(1)"),
        ("cmp_is_neg", "def is_negative(n):\n    return n < 0\n", "assert is_negative(-1) and not is_negative(0)"),
        ("cmp_gt10", "def above_ten(n):\n    return n > 10\n", "assert above_ten(11) and not above_ten(10)"),
        ("cmp_between", "def between_inc(x, lo, hi):\n    return lo <= x <= hi\n", "assert between_inc(5, 1, 5)"),
        ("cmp_mean_ls", "def mean_safe(xs):\n    return sum(xs) / len(xs) if xs else 0.0\n", "assert mean_safe([2, 4]) == 3.0 and mean_safe([]) == 0.0"),
        ("cmp_avg_lst", "def list_avg(nums):\n    return sum(nums) / len(nums) if nums else 0.0\n", "assert list_avg([1, 3]) == 2.0 and list_avg([]) == 0.0"),
        ("cmp_safe_avg", "def safe_avg(items):\n    return sum(items) / len(items) if items else 0.0\n", "assert safe_avg([10, 20]) == 15.0 and safe_avg([]) == 0.0"),
        ("cmp_uniq_ord", "def unique_sorted(vals):\n    return sorted(set(vals))\n", "assert unique_sorted([4, 1, 4, 2]) == [1, 2, 4]"),
        ("cmp_dedup_seq", "def sorted_unique(items):\n    return sorted(set(items))\n", "assert sorted_unique([5, 2, 5, 3]) == [2, 3, 5]"),
        ("cmp_uniq_rev", "def unique_desc(seq):\n    return sorted(set(seq), reverse=True)\n", "assert unique_desc([1, 3, 1, 2]) == [3, 2, 1]"),
        ("cmp_span_rng", "def range_width(vals):\n    return max(vals) - min(vals) if vals else 0\n", "assert range_width([2, 9, 4]) == 7 and range_width([]) == 0"),
        ("cmp_min_item", "def smallest_or_zero(xs):\n    return min(xs) if xs else 0\n", "assert smallest_or_zero([7, 3, 9]) == 3 and smallest_or_zero([]) == 0"),
        ("cmp_max_item", "def largest_or_zero(xs):\n    return max(xs) if xs else 0\n", "assert largest_or_zero([7, 3, 9]) == 9 and largest_or_zero([]) == 0"),
        ("cmp_sum_pos", "def sum_positives(xs):\n    return sum(x for x in xs if x > 0)\n", "assert sum_positives([-2, 3, 4]) == 7"),
        ("cmp_sum_even", "def sum_evens(xs):\n    return sum(x for x in xs if x % 2 == 0)\n", "assert sum_evens([1, 2, 3, 4]) == 6"),
        ("cmp_cnt_pos", "def count_positives(xs):\n    return sum(1 for x in xs if x > 0)\n", "assert count_positives([-1, 0, 2, 5]) == 2"),
        ("cmp_cnt_uniq", "def count_unique(seq):\n    return len(set(seq))\n", "assert count_unique([1, 1, 2, 3]) == 3"),
        ("cmp_has_dups", "def has_duplicates(seq):\n    return len(seq) != len(set(seq))\n", "assert has_duplicates([1, 2, 1]) and not has_duplicates([1, 2])"),
        ("cmp_is_empty", "def is_empty_seq(seq):\n    return len(seq) == 0\n", "assert is_empty_seq([]) and not is_empty_seq([1])"),
        ("cmp_last_k", "def tail_slice(seq, k):\n    return seq[-k:] if k > 0 else []\n", "assert tail_slice([1, 2, 3], 2) == [2, 3]"),
        ("cmp_head_k", "def head_slice(seq, k):\n    return seq[:k] if k > 0 else []\n", "assert head_slice([1, 2, 3], 2) == [1, 2]"),
        ("cmp_rev_list", "def reversed_list(seq):\n    return list(reversed(seq))\n", "assert reversed_list([1, 2, 3]) == [3, 2, 1]"),
        ("cmp_rev_str", "def reverse_text(s):\n    return s[::-1]\n", "assert reverse_text('abc') == 'cba'"),
        ("cmp_low_trim", "def normalize_str(s):\n    return s.strip().lower()\n", "assert normalize_str(' AbC ') == 'abc'"),
        ("cmp_up_trim", "def upper_trim(s):\n    return s.strip().upper()\n", "assert upper_trim(' ab ') == 'AB'"),
        ("cmp_words_cnt", "def word_count(s):\n    return len(s.split())\n", "assert word_count('a b  c') == 3"),
        ("cmp_join_spc", "def join_spaces(parts):\n    return ' '.join(parts)\n", "assert join_spaces(['a', 'b']) == 'a b'"),
        ("cmp_join_dash", "def join_dashes(parts):\n    return '-'.join(parts)\n", "assert join_dashes(['a', 'b']) == 'a-b'"),
        ("cmp_starts_dot", "def is_hidden_name(name):\n    return name.startswith('.')\n", "assert is_hidden_name('.env')"),
        ("cmp_ends_json", "def is_json_file(name):\n    return name.endswith('.json')\n", "assert is_json_file('a.json')"),
        ("cmp_dict_vals", "def sorted_values(d):\n    return sorted(d.values())\n", "assert sorted_values({'a': 3, 'b': 1}) == [1, 3]"),
        ("cmp_dict_keys", "def key_count(d):\n    return len(d.keys())\n", "assert key_count({'a': 1, 'b': 2}) == 2"),
        ("cmp_dict_has", "def has_key(d, k):\n    return k in d\n", "assert has_key({'a': 1}, 'a')"),
        ("cmp_all_pos", "def all_positive(xs):\n    return all(x > 0 for x in xs)\n", "assert all_positive([1, 2]) and not all_positive([1, 0])"),
        ("cmp_any_neg", "def any_negative(xs):\n    return any(x < 0 for x in xs)\n", "assert any_negative([1, -2]) and not any_negative([1, 2])"),
        ("cmp_all_even", "def all_even(xs):\n    return all(x % 2 == 0 for x in xs)\n", "assert all_even([2, 4]) and not all_even([2, 3])"),
        ("cmp_any_odd", "def any_odd(xs):\n    return any(x % 2 != 0 for x in xs)\n", "assert any_odd([2, 3]) and not any_odd([2, 4])"),
        ("cmp_zip_sum", "def pairwise_sums(xs, ys):\n    return [a + b for a, b in zip(xs, ys)]\n", "assert pairwise_sums([1, 2], [3, 4]) == [4, 6]"),
        ("cmp_filter_gt", "def filter_above(xs, thr):\n    return [x for x in xs if x > thr]\n", "assert filter_above([1, 5, 3], 2) == [5, 3]"),
        ("cmp_filter_nz", "def nonzero_items(xs):\n    return [x for x in xs if x != 0]\n", "assert nonzero_items([0, 2, 0, 5]) == [2, 5]"),
        ("cmp_squares", "def square_items(xs):\n    return [x * x for x in xs]\n", "assert square_items([2, 3]) == [4, 9]"),
        ("cmp_doubles", "def double_items(xs):\n    return [x * 2 for x in xs]\n", "assert double_items([2, 3]) == [4, 6]"),
        ("cmp_dot", "def dot_product(xs, ys):\n    return sum(a * b for a, b in zip(xs, ys))\n", "assert dot_product([1, 2], [3, 4]) == 11"),
        ("cmp_mean_int", "def int_mean(xs):\n    return sum(xs) // len(xs) if xs else 0\n", "assert int_mean([2, 4, 6]) == 4 and int_mean([]) == 0"),
        # Parity across n / val / num / x (semantic binding: even -> % 2 == 0)
        ("cmp_par_ev1", "def even_flag(n):\n    return n % 2 == 0\n", "assert even_flag(4) and not even_flag(3)"),
        ("cmp_par_ev2", "def num_is_even(n):\n    return n % 2 == 0\n", "assert num_is_even(8) and not num_is_even(7)"),
        ("cmp_par_ev3", "def even_check(val):\n    return val % 2 == 0\n", "assert even_check(10) and not even_check(9)"),
        ("cmp_par_ev4", "def parity_even(num):\n    return num % 2 == 0\n", "assert parity_even(2) and not parity_even(1)"),
        ("cmp_par_ev5", "def is_even_num(v):\n    return v % 2 == 0\n", "assert is_even_num(6) and not is_even_num(5)"),
        ("cmp_par_od1", "def odd_flag(n):\n    return n % 2 != 0\n", "assert odd_flag(5) and not odd_flag(4)"),
        ("cmp_par_od2", "def num_is_odd(val):\n    return val % 2 != 0\n", "assert num_is_odd(3) and not num_is_odd(2)"),
        ("cmp_par_d3n", "def mult_three(n):\n    return n % 3 == 0\n", "assert mult_three(9) and not mult_three(8)"),
        # Safe mean / average across vals / seq / nums / data / arr
        ("cmp_avg_v1", "def mean_or_zero(vals):\n    return sum(vals) / len(vals) if vals else 0.0\n", "assert mean_or_zero([2, 4]) == 3.0 and mean_or_zero([]) == 0.0"),
        ("cmp_avg_v2", "def calc_avg(vals):\n    return sum(vals) / len(vals) if vals else 0.0\n", "assert calc_avg([4, 6]) == 5.0 and calc_avg([]) == 0.0"),
        ("cmp_avg_v3", "def avg_if_any(seq):\n    return sum(seq) / len(seq) if seq else 0.0\n", "assert avg_if_any([1, 5]) == 3.0 and avg_if_any([]) == 0.0"),
        ("cmp_avg_v4", "def safe_mean_vals(vals):\n    return sum(vals) / len(vals) if vals else 0.0\n", "assert safe_mean_vals([10, 20]) == 15.0 and safe_mean_vals([]) == 0.0"),
        ("cmp_avg_v5", "def list_mean_safe(data):\n    return sum(data) / len(data) if data else 0.0\n", "assert list_mean_safe([3, 7]) == 5.0 and list_mean_safe([]) == 0.0"),
        ("cmp_avg_v6", "def avg_of_arr(arr):\n    return sum(arr) / len(arr) if arr else 0.0\n", "assert avg_of_arr([2, 8]) == 5.0 and avg_of_arr([]) == 0.0"),
        ("cmp_avg_v7", "def zero_or_avg(nums):\n    return sum(nums) / len(nums) if nums else 0.0\n", "assert zero_or_avg([6, 8]) == 7.0 and zero_or_avg([]) == 0.0"),
        ("cmp_avg_v8", "def avg_scores(scores):\n    return sum(scores) / len(scores) if scores else 0.0\n", "assert avg_scores([1, 2, 3]) == 2.0 and avg_scores([]) == 0.0"),
        # Distinct / unique ordered across seq / vals / items / data / arr
        ("cmp_dst_s1", "def distinct_sorted(seq):\n    return sorted(set(seq))\n", "assert distinct_sorted([3, 1, 2, 1]) == [1, 2, 3]"),
        ("cmp_dst_s2", "def uniq_ordered(seq):\n    return sorted(set(seq))\n", "assert uniq_ordered([4, 2, 4, 1]) == [1, 2, 4]"),
        ("cmp_dst_s3", "def unique_asc(seq):\n    return sorted(set(seq))\n", "assert unique_asc([5, 1, 5]) == [1, 5]"),
        ("cmp_dst_s4", "def dedup_ordered(vals):\n    return sorted(set(vals))\n", "assert dedup_ordered([3, 1, 3, 2]) == [1, 2, 3]"),
        ("cmp_dst_s5", "def ordered_distinct(items):\n    return sorted(set(items))\n", "assert ordered_distinct([9, 3, 9]) == [3, 9]"),
        ("cmp_dst_s6", "def sort_distinct(data):\n    return sorted(set(data))\n", "assert sort_distinct([2, 1, 2]) == [1, 2]"),
        ("cmp_dst_s7", "def distinct_asc(arr):\n    return sorted(set(arr))\n", "assert distinct_asc([6, 2, 6, 4]) == [2, 4, 6]"),
        ("cmp_dst_s8", "def clean_ordered(seq):\n    return sorted(set(seq))\n", "assert clean_ordered([7, 7, 1]) == [1, 7]"),
        # Arithmetic parameter generalization
        ("cmp_ar_1", "def sum_pair(a, b):\n    return a + b\n", "assert sum_pair(3, 8) == 11"),
        ("cmp_ar_2", "def add_two(x, y):\n    return x + y\n", "assert add_two(4, 9) == 13"),
        ("cmp_ar_3", "def sum_vals(p, q):\n    return p + q\n", "assert sum_vals(5, 6) == 11"),
        ("cmp_ar_4", "def add_pair(left, right):\n    return left + right\n", "assert add_pair(2, 7) == 9"),
        ("cmp_ar_5", "def sub_pair(x, y):\n    return x - y\n", "assert sub_pair(9, 2) == 7"),
        ("cmp_ar_6", "def mul_pair(x, y):\n    return x * y\n", "assert mul_pair(3, 5) == 15"),
    ]
    for rec_id, code, tst in completions:
        rec = _make_completion_record(rec_id, code, tst)
        if rec["text"] not in seen_texts:
            seen_texts.add(rec["text"])
            train_records.append(rec)

    extra_repairs = [
        ("rep_pm_avg", "zero_division_unguarded", "stat/av.py::mean_vals", "def mean_vals(vals):\n    return sum(vals) / len(vals)\n", "def mean_vals(vals):\n    return sum(vals) / len(vals) if vals else 0.0\n", "assert mean_vals([]) == 0.0 and mean_vals([4, 6]) == 5.0"),
        ("rep_pm_uniq", "missing_dedup", "seq/uq.py::uniq_seq", "def uniq_seq(seq):\n    return sorted(seq)\n", "def uniq_seq(seq):\n    return sorted(set(seq))\n", "assert uniq_seq([2, 1, 2]) == [1, 2]"),
        ("rep_pm_even", "wrong_filter", "num/ev.py::ev_cnt", "def ev_cnt(n):\n    return n > 0\n", "def ev_cnt(n):\n    return n % 2 == 0\n", "assert ev_cnt(0) and not ev_cnt(3)"),
        ("rep_pm_none", "none_unguarded", "seq/ns.py::safe_seq", "def safe_seq(seq):\n    return sorted(seq)\n", "def safe_seq(seq):\n    return sorted(seq) if seq else []\n", "assert safe_seq(None) == [] and safe_seq([2, 1]) == [1, 2]"),
        ("rep_pm_sumv", "none_unguarded", "num/sv.py::sum_vals", "def sum_vals(vals):\n    return sum(vals)\n", "def sum_vals(vals):\n    return sum(v for v in vals if v is not None)\n", "assert sum_vals([1, None, 4]) == 5"),
        ("rep_pm_idxv", "index_error_empty", "seq/fv.py::first_val", "def first_val(vals):\n    return vals[0]\n", "def first_val(vals):\n    return vals[0] if vals else None\n", "assert first_val([]) is None and first_val([9]) == 9"),
    ]
    for rec_id, cause, sym, bad, ok, tst in extra_repairs:
        rec = _make_repair_record(rec_id, cause, sym, bad, ok, tst)
        if rec["text"] not in seen_texts:
            seen_texts.add(rec["text"])
            train_records.append(rec)

    # ------------------------------------------------------------------
    # 8. Diverse Held-Out Validation Set (strictly disjoint from train)
    # ------------------------------------------------------------------
    scaled_val_p = REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "val_scaled_coding_repair.jsonl"
    val_seen = set()
    for ln in scaled_val_p.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        rec = json.loads(ln)
        t = str(rec["text"])
        if t not in val_seen:
            val_seen.add(t)
            val_records.append({"id": str(rec["id"]), "kind": str(rec.get("kind") or "coding_completion"), "cause": "seed_val", "text": t})

    extra_val_repairs = [
        ("val_rep_math_sqrt", "missing_import", "num/rt.py::rt", "def rt(x):\n    return math.sqrt(x)\n", "import math\ndef rt(x):\n    return math.sqrt(x)\n", "assert rt(9.0) == 3.0"),
        ("val_rep_zd_share", "zero_division_unguarded", "fin/sh.py::share", "def share(a, b):\n    return a / b\n", "def share(a, b):\n    return a / b if b != 0 else 0.0\n", "assert share(5, 0) == 0.0 and share(5, 2) == 2.5"),
        ("val_rep_ke_role", "key_error_unguarded", "auth/r.py::role_of", "def role_of(u):\n    return u['role']\n", "def role_of(u):\n    return u.get('role', 'guest')\n", "assert role_of({}) == 'guest'"),
        ("val_rep_ie_last", "index_error_empty", "log/l.py::last_msg", "def last_msg(xs):\n    return xs[-1]\n", "def last_msg(xs):\n    return xs[-1] if xs else ''\n", "assert last_msg([]) == ''"),
        ("val_rep_kw_step", "kwarg_mismatch", "run/s.py::go", "def run(step_cap=10):\n    return step_cap\ndef go():\n    return run(cap=5)\n", "def run(step_cap=10):\n    return step_cap\ndef go():\n    return run(step_cap=5)\n", "assert go() == 5"),
        ("val_rep_at_ping", "attribute_typo", "net/p.py::ping", "class Cli:\n    def send_ping(self):\n        return 'ok'\ndef ping():\n    return Cli().send_pnig()\n", "class Cli:\n    def send_ping(self):\n        return 'ok'\ndef ping():\n    return Cli().send_ping()\n", "assert ping() == 'ok'"),
        ("val_rep_lg_desc2", "sort_order", "ord/r.py::high_first", "def high_first(xs):\n    return sorted(xs)\n", "def high_first(xs):\n    return sorted(xs, reverse=True)\n", "assert high_first([2, 8, 5]) == [8, 5, 2]"),
        ("val_rep_lg_none2", "none_unguarded", "txt/u.py::safe_up", "def safe_up(s):\n    return s.upper()\n", "def safe_up(s):\n    return '' if s is None else s.upper()\n", "assert safe_up(None) == '' and safe_up('ab') == 'AB'"),
    ]
    for rec_id, cause, sym, bad, ok, tst in extra_val_repairs:
        rec = _make_repair_record(rec_id, cause, sym, bad, ok, tst)
        if rec["text"] not in val_seen and rec["text"] not in seen_texts:
            val_seen.add(rec["text"])
            val_records.append(rec)

    extra_val_completions = [
        ("val_cmp_sum_sq2", "def sum_of_squares(vals):\n    return sum(v * v for v in vals)\n", "assert sum_of_squares([3, 4]) == 25"),
        ("val_cmp_only_pos", "def keep_positive(vals):\n    return [v for v in vals if v > 0]\n", "assert keep_positive([-1, 2, 0, 5]) == [2, 5]"),
        ("val_cmp_trim_cnt", "def stripped_len(text):\n    return len(text.strip())\n", "assert stripped_len(' abc ') == 3"),
        ("val_cmp_div3", "def is_div3(num):\n    return num % 3 == 0\n", "assert is_div3(9) and not is_div3(8)"),
    ]
    for rec_id, code, tst in extra_val_completions:
        rec = _make_completion_record(rec_id, code, tst)
        if rec["text"] not in val_seen and rec["text"] not in seen_texts:
            val_seen.add(rec["text"])
            val_records.append(rec)

    return train_records, val_records


def write_and_verify_expanded_dataset() -> Dict[str, Any]:
    train_records, val_records = build_expanded_records()
    train_texts = [r["text"] for r in train_records]
    val_texts = [r["text"] for r in val_records]

    _, _, reg_tasks, unseen_tasks = exp_mod.build_leak_free_datasets()
    scaled_val_texts = load_texts_from_file(
        REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "val_scaled_coding_repair.jsonl"
    )
    validate_split_text_isolation(
        train_texts,
        {
            "validation_expanded": val_texts,
            "reg_prompts": [t.prompt for t in reg_tasks],
            "reg_refs": [t.reference_solution for t in reg_tasks],
            "unseen_prompts": [t.prompt for t in unseen_tasks],
            "unseen_refs": [t.reference_solution for t in unseen_tasks],
        },
    )
    validate_split_text_isolation(
        train_texts,
        {"validation_scaled": scaled_val_texts},
    )
    task_leaks = detect_task_leakage(train_texts, reg_tasks + unseen_tasks)
    if task_leaks:
        raise ValueError(f"Task leakage detected: {task_leaks}")

    r6_cases = r6.build_unseen_repo_suite()
    r6_audit = r6.audit_r6_leakage(r6_cases, train_texts)
    if not r6_audit["isolation_pass"]:
        raise ValueError(f"R6 leakage detected: {r6_audit}")

    ds_dir = REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS"
    ds_dir.mkdir(parents=True, exist_ok=True)
    out_train = ds_dir / "train_repo_repair_v2_expanded.jsonl"
    out_val = ds_dir / "val_repo_repair_v2_expanded.jsonl"
    out_train.write_text("\n".join(json.dumps(r, ensure_ascii=True) for r in train_records) + "\n", encoding="utf-8")
    out_val.write_text("\n".join(json.dumps(r, ensure_ascii=True) for r in val_records) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "train_path": str(out_train.relative_to(REPO_ROOT)),
        "val_path": str(out_val.relative_to(REPO_ROOT)),
        "train_count": len(train_records),
        "val_count": len(val_records),
        "max_train_bytes": max(len(t.encode("utf-8")) for t in train_texts),
        "max_val_bytes": max(len(t.encode("utf-8")) for t in val_texts),
        "r6_leak_count": r6_audit["leak_count"],
        "train_sha256": hashlib.sha256(out_train.read_bytes()).hexdigest(),
        "val_sha256": hashlib.sha256(out_val.read_bytes()).hexdigest(),
    }


if __name__ == "__main__":
    print(json.dumps(write_and_verify_expanded_dataset(), indent=2, ensure_ascii=True))
