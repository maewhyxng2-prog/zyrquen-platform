#!/usr/bin/env python3
"""Build a verified Multi-File Repository Repair Training & Validation Dataset.

Unlike single-function `exec()` snippets, every repair record here is generated from
a real multi-file Python package (helper/dependency module + caller/faulty module +
target unit test + regression test + hidden edge-case test) verified inside an
isolated temporary directory via `repo_repair.run_repo_tests`:
  1. Buggy repository: target test MUST FAIL; regression test MUST PASS.
  2. Patched repository: AST-valid AND target + regression + hidden tests ALL PASS.
  3. Format aligned cleanly with `native_patch_generator.py` (`FIX: file::sym | CAUSE: cause`)
     within <= 240 UTF-8 bytes (`max_seq_len=256` compatible, zero truncation).
  4. Stores contrastive `(buggy_text, patched_text)` pairs for contrastive/SFT training.
  5. Enforces strict zero-leakage isolation against:
       - Validation split
       - V2 `reg_tasks` and `unseen_tasks`
       - All R6 unseen repositories (`audit_r6_leakage`)
       - All R7 competitive repositories (`audit_r7_leakage`)
       - All R8 unseen + hidden-test repositories (`audit_r8_leakage`)
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
for _p in (str(REPO_ROOT), str(PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import r6_unseen_eval as r6  # noqa: E402
import r7_competitive_eval as r7  # noqa: E402
import r8_verified_repair_eval as r8  # noqa: E402
import repo_repair  # noqa: E402
from tools.resume_v2_lab import validate_split_text_isolation  # noqa: E402
from v2 import run_zyrquen_v2_experiment as exp_mod  # noqa: E402
from v2.zyrquen_v2_trainer import detect_task_leakage  # noqa: E402

MAX_RECORD_UTF8_BYTES = 240


def _verify_multifile_repo_pair(spec: Dict[str, Any]) -> None:
    """Materialize a multi-file package and verify buggy fails while patched passes all tests."""
    faulty_file = str(spec["faulty_file"])
    top_pkg = faulty_file.split("/")[0]
    if top_pkg in sys.stdlib_module_names:
        raise AssertionError(f"{spec['id']}: package '{top_pkg}' collides with Python stdlib")
    buggy_src = str(spec["buggy_file_src"])
    patched_src = str(spec["patched_file_src"])
    ast.parse(patched_src)

    base_files: Dict[str, str] = dict(spec["other_files"])
    target_tests = list(spec["target_tests"])
    reg_tests = list(spec["regression_tests"])
    hidden_tests = list(spec["hidden_tests"])

    with tempfile.TemporaryDirectory(prefix=f"zyrquen_ds_{spec['id']}_bug_") as tmp_bug:
        ws_bug = Path(tmp_bug)
        for rel, content in {**base_files, faulty_file: buggy_src}.items():
            fp = (ws_bug / rel).resolve()
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")

        pre_t = repo_repair.run_repo_tests(ws_bug, target_tests)
        if pre_t.get("status") != "FAIL":
            raise AssertionError(f"{spec['id']}: buggy repo did not fail target_tests ({pre_t})")
        pre_r = repo_repair.run_repo_tests(ws_bug, reg_tests)
        if pre_r.get("status") != "PASS":
            raise AssertionError(f"{spec['id']}: regression_tests did not pass pre-patch ({pre_r})")

    with tempfile.TemporaryDirectory(prefix=f"zyrquen_ds_{spec['id']}_fix_") as tmp_fix:
        ws_fix = Path(tmp_fix)
        for rel, content in {**base_files, faulty_file: patched_src}.items():
            fp = (ws_fix / rel).resolve()
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")
        post_all = repo_repair.run_repo_tests(ws_fix, target_tests + reg_tests + hidden_tests)
        if post_all.get("status") != "PASS":
            raise AssertionError(f"{spec['id']}: patched repo failed tests ({post_all})")


def _build_record_from_multifile_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    _verify_multifile_repo_pair(spec)

    cause = str(spec["cause"])
    file_sym = f"{spec['faulty_file']}::{spec['symbol']}"
    buggy_src = str(spec["buggy_file_src"]).rstrip()
    patched_src = str(spec["patched_file_src"]).rstrip()

    # R4-aligned syntax format (`FIX: file::sym | CAUSE: cause\n<python body>`)
    patched_text = f"FIX: {file_sym} | CAUSE: {cause}\n{patched_src}\n"
    buggy_text = f"FIX: {file_sym} | CAUSE: {cause}\n{buggy_src}\n"

    n_bytes = len(patched_text.encode("utf-8"))
    if n_bytes > MAX_RECORD_UTF8_BYTES:
        raise ValueError(
            f"Record {spec['id']} exceeds {MAX_RECORD_UTF8_BYTES} bytes ({n_bytes}): {patched_text!r}"
        )

    # Body after FIX header must be clean, valid Python AST (no `# TEST:` pollution)
    body = patched_text.split("\n", 1)[1]
    ast.parse(body)

    return {
        "id": str(spec["id"]),
        "kind": "multifile_repo_repair",
        "cause": cause,
        "faulty_file": str(spec["faulty_file"]),
        "symbol": str(spec["symbol"]),
        "text": patched_text,
        "buggy_text": buggy_text,
        "verified_multifile_hidden": True,
        "utf8_bytes": n_bytes,
    }


def _train_multifile_specs() -> List[Dict[str, Any]]:
    """Disjoint multi-file repository repair tasks across 6 core bug classes."""
    return [
        # 1. Missing stdlib imports inside multi-file modules
        {
            "id": "mf_tr_imp_json",
            "cause": "missing_safe_stdlib_import",
            "faulty_file": "codec/pack.py",
            "symbol": "pack_msg",
            "buggy_file_src": (
                "from codec.keys import norm_k\n"
                "def pack_msg(k: str, v: int) -> str:\n"
                "    return json.dumps({norm_k(k): v})\n"
            ),
            "patched_file_src": (
                "import json\n"
                "from codec.keys import norm_k\n"
                "def pack_msg(k: str, v: int) -> str:\n"
                "    return json.dumps({norm_k(k): v})\n"
            ),
            "other_files": {
                "codec/__init__.py": "",
                "codec/keys.py": "def norm_k(k: str) -> str:\n    return k.strip().lower()\n",
                "codec/test_pack.py": (
                    "import unittest\nfrom codec.pack import pack_msg\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_p(self): self.assertEqual(pack_msg(' A ', 3), '{\"a\": 3}')\n"
                ),
                "codec/test_keys_reg.py": (
                    "import unittest\nfrom codec.keys import norm_k\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_k(self): self.assertEqual(norm_k(' B '), 'b')\n"
                ),
                "codec/test_pack_hidden.py": (
                    "import unittest\nfrom codec.pack import pack_msg\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(pack_msg('Z', 0), '{\"z\": 0}')\n"
                ),
            },
            "target_tests": ["codec/test_pack.py"],
            "regression_tests": ["codec/test_keys_reg.py"],
            "hidden_tests": ["codec/test_pack_hidden.py"],
        },
        {
            "id": "mf_tr_imp_math",
            "cause": "missing_safe_stdlib_import",
            "faulty_file": "geom/dist.py",
            "symbol": "vec_norm",
            "buggy_file_src": (
                "from geom.scale import unit\n"
                "def vec_norm(x: float, y: float) -> float:\n"
                "    return round(math.hypot(x, y) * unit(), 2)\n"
            ),
            "patched_file_src": (
                "import math\n"
                "from geom.scale import unit\n"
                "def vec_norm(x: float, y: float) -> float:\n"
                "    return round(math.hypot(x, y) * unit(), 2)\n"
            ),
            "other_files": {
                "geom/__init__.py": "",
                "geom/scale.py": "def unit() -> float:\n    return 1.0\n",
                "geom/test_dist.py": (
                    "import unittest\nfrom geom.dist import vec_norm\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_n(self): self.assertEqual(vec_norm(3.0, 4.0), 5.0)\n"
                ),
                "geom/test_scale_reg.py": (
                    "import unittest\nfrom geom.scale import unit\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_u(self): self.assertEqual(unit(), 1.0)\n"
                ),
                "geom/test_dist_hidden.py": (
                    "import unittest\nfrom geom.dist import vec_norm\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(vec_norm(6.0, 8.0), 10.0)\n"
                ),
            },
            "target_tests": ["geom/test_dist.py"],
            "regression_tests": ["geom/test_scale_reg.py"],
            "hidden_tests": ["geom/test_dist_hidden.py"],
        },
        {
            "id": "mf_tr_imp_re",
            "cause": "missing_safe_stdlib_import",
            "faulty_file": "lex/slug.py",
            "symbol": "make_slug",
            "buggy_file_src": (
                "from lex.case import low\n"
                "def make_slug(s: str) -> str:\n"
                "    return re.sub(r'[^a-z]+', '-', low(s)).strip('-')\n"
            ),
            "patched_file_src": (
                "import re\n"
                "from lex.case import low\n"
                "def make_slug(s: str) -> str:\n"
                "    return re.sub(r'[^a-z]+', '-', low(s)).strip('-')\n"
            ),
            "other_files": {
                "lex/__init__.py": "",
                "lex/case.py": "def low(s: str) -> str:\n    return s.lower()\n",
                "lex/test_slug.py": (
                    "import unittest\nfrom lex.slug import make_slug\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_s(self): self.assertEqual(make_slug('Hi Bob!'), 'hi-bob')\n"
                ),
                "lex/test_case_reg.py": (
                    "import unittest\nfrom lex.case import low\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_l(self): self.assertEqual(low('AB'), 'ab')\n"
                ),
                "lex/test_slug_hidden.py": (
                    "import unittest\nfrom lex.slug import make_slug\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(make_slug(' A  B '), 'a-b')\n"
                ),
            },
            "target_tests": ["lex/test_slug.py"],
            "regression_tests": ["lex/test_case_reg.py"],
            "hidden_tests": ["lex/test_slug_hidden.py"],
        },
        {
            "id": "mf_tr_imp_hashlib",
            "cause": "missing_safe_stdlib_import",
            "faulty_file": "tok/digest.py",
            "symbol": "short_sig",
            "buggy_file_src": (
                "from tok.salt import get_salt\n"
                "def short_sig(v: str) -> str:\n"
                "    return hashlib.sha256((get_salt() + v).encode()).hexdigest()[:8]\n"
            ),
            "patched_file_src": (
                "import hashlib\n"
                "from tok.salt import get_salt\n"
                "def short_sig(v: str) -> str:\n"
                "    return hashlib.sha256((get_salt() + v).encode()).hexdigest()[:8]\n"
            ),
            "other_files": {
                "tok/__init__.py": "",
                "tok/salt.py": "def get_salt() -> str:\n    return 's:'\n",
                "tok/test_digest.py": (
                    "import hashlib, unittest\nfrom tok.digest import short_sig\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_d(self): self.assertEqual(short_sig('a'), hashlib.sha256(b's:a').hexdigest()[:8])\n"
                ),
                "tok/test_salt_reg.py": (
                    "import unittest\nfrom tok.salt import get_salt\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_r(self): self.assertEqual(get_salt(), 's:')\n"
                ),
                "tok/test_digest_hidden.py": (
                    "import hashlib, unittest\nfrom tok.digest import short_sig\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(short_sig(''), hashlib.sha256(b's:').hexdigest()[:8])\n"
                ),
            },
            "target_tests": ["tok/test_digest.py"],
            "regression_tests": ["tok/test_salt_reg.py"],
            "hidden_tests": ["tok/test_digest_hidden.py"],
        },
        # 2. Cross-file kwarg mismatches
        {
            "id": "mf_tr_kw_retry",
            "cause": "cross_file_kwarg_mismatch",
            "faulty_file": "rpc/client.py",
            "symbol": "send_ping",
            "buggy_file_src": (
                "from rpc.cfg import mk_cfg\n"
                "def send_ping() -> int:\n"
                "    return mk_cfg(retry_cnt=3)['retries']\n"
            ),
            "patched_file_src": (
                "from rpc.cfg import mk_cfg\n"
                "def send_ping() -> int:\n"
                "    return mk_cfg(retries=3)['retries']\n"
            ),
            "other_files": {
                "rpc/__init__.py": "",
                "rpc/cfg.py": "def mk_cfg(retries: int = 1) -> dict:\n    return {'retries': retries}\n",
                "rpc/test_client.py": (
                    "import unittest\nfrom rpc.client import send_ping\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_p(self): self.assertEqual(send_ping(), 3)\n"
                ),
                "rpc/test_cfg_reg.py": (
                    "import unittest\nfrom rpc.cfg import mk_cfg\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_c(self): self.assertEqual(mk_cfg(), {'retries': 1})\n"
                ),
                "rpc/test_client_hidden.py": (
                    "import unittest\nfrom rpc.client import send_ping\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertIsInstance(send_ping(), int)\n"
                ),
            },
            "target_tests": ["rpc/test_client.py"],
            "regression_tests": ["rpc/test_cfg_reg.py"],
            "hidden_tests": ["rpc/test_client_hidden.py"],
        },
        {
            "id": "mf_tr_kw_timeout",
            "cause": "cross_file_kwarg_mismatch",
            "faulty_file": "net/probe.py",
            "symbol": "check_url",
            "buggy_file_src": (
                "from net.opts import build_opts\n"
                "def check_url() -> int:\n"
                "    return build_opts(timout_ms=90)['ms']\n"
            ),
            "patched_file_src": (
                "from net.opts import build_opts\n"
                "def check_url() -> int:\n"
                "    return build_opts(timeout_ms=90)['ms']\n"
            ),
            "other_files": {
                "net/__init__.py": "",
                "net/opts.py": "def build_opts(timeout_ms: int = 50) -> dict:\n    return {'ms': timeout_ms}\n",
                "net/test_probe.py": (
                    "import unittest\nfrom net.probe import check_url\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_u(self): self.assertEqual(check_url(), 90)\n"
                ),
                "net/test_opts_reg.py": (
                    "import unittest\nfrom net.opts import build_opts\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_o(self): self.assertEqual(build_opts(), {'ms': 50})\n"
                ),
                "net/test_probe_hidden.py": (
                    "import unittest\nfrom net.probe import check_url\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertGreater(check_url(), 50)\n"
                ),
            },
            "target_tests": ["net/test_probe.py"],
            "regression_tests": ["net/test_opts_reg.py"],
            "hidden_tests": ["net/test_probe_hidden.py"],
        },
        {
            "id": "mf_tr_kw_batch",
            "cause": "cross_file_kwarg_mismatch",
            "faulty_file": "etl/loader.py",
            "symbol": "run_load",
            "buggy_file_src": (
                "from etl.chunk import chunk_cfg\n"
                "def run_load() -> int:\n"
                "    return chunk_cfg(chunk_siz=8)['sz']\n"
            ),
            "patched_file_src": (
                "from etl.chunk import chunk_cfg\n"
                "def run_load() -> int:\n"
                "    return chunk_cfg(chunk_size=8)['sz']\n"
            ),
            "other_files": {
                "etl/__init__.py": "",
                "etl/chunk.py": "def chunk_cfg(chunk_size: int = 4) -> dict:\n    return {'sz': chunk_size}\n",
                "etl/test_loader.py": (
                    "import unittest\nfrom etl.loader import run_load\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_l(self): self.assertEqual(run_load(), 8)\n"
                ),
                "etl/test_chunk_reg.py": (
                    "import unittest\nfrom etl.chunk import chunk_cfg\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_c(self): self.assertEqual(chunk_cfg(), {'sz': 4})\n"
                ),
                "etl/test_loader_hidden.py": (
                    "import unittest\nfrom etl.loader import run_load\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(run_load() * 2, 16)\n"
                ),
            },
            "target_tests": ["etl/test_loader.py"],
            "regression_tests": ["etl/test_chunk_reg.py"],
            "hidden_tests": ["etl/test_loader_hidden.py"],
        },
        # 3. Cross-file attribute typos
        {
            "id": "mf_tr_attr_store",
            "cause": "localized_attribute_typo",
            "faulty_file": "kv/view.py",
            "symbol": "read_key",
            "buggy_file_src": (
                "from kv.mem import MemStore\n"
                "def read_key(k: str) -> int:\n"
                "    return MemStore().fetch_val(k)\n"
            ),
            "patched_file_src": (
                "from kv.mem import MemStore\n"
                "def read_key(k: str) -> int:\n"
                "    return MemStore().fetch_value(k)\n"
            ),
            "other_files": {
                "kv/__init__.py": "",
                "kv/mem.py": "class MemStore:\n    def fetch_value(self, k: str) -> int:\n        return len(k)\n",
                "kv/test_view.py": (
                    "import unittest\nfrom kv.view import read_key\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_v(self): self.assertEqual(read_key('abc'), 3)\n"
                ),
                "kv/test_mem_reg.py": (
                    "import unittest\nfrom kv.mem import MemStore\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_m(self): self.assertEqual(MemStore().fetch_value('x'), 1)\n"
                ),
                "kv/test_view_hidden.py": (
                    "import unittest\nfrom kv.view import read_key\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(read_key(''), 0)\n"
                ),
            },
            "target_tests": ["kv/test_view.py"],
            "regression_tests": ["kv/test_mem_reg.py"],
            "hidden_tests": ["kv/test_view_hidden.py"],
        },
        {
            "id": "mf_tr_attr_clock",
            "cause": "localized_attribute_typo",
            "faulty_file": "timer/read.py",
            "symbol": "read_ticks",
            "buggy_file_src": (
                "from timer.src import Clock\n"
                "def read_ticks() -> int:\n"
                "    return Clock().current_tick()\n"
            ),
            "patched_file_src": (
                "from timer.src import Clock\n"
                "def read_ticks() -> int:\n"
                "    return Clock().current_ticks()\n"
            ),
            "other_files": {
                "timer/__init__.py": "",
                "timer/src.py": "class Clock:\n    def current_ticks(self) -> int:\n        return 42\n",
                "timer/test_read.py": (
                    "import unittest\nfrom timer.read import read_ticks\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_t(self): self.assertEqual(read_ticks(), 42)\n"
                ),
                "timer/test_src_reg.py": (
                    "import unittest\nfrom timer.src import Clock\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_s(self): self.assertEqual(Clock().current_ticks(), 42)\n"
                ),
                "timer/test_read_hidden.py": (
                    "import unittest\nfrom timer.read import read_ticks\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertGreater(read_ticks(), 0)\n"
                ),
            },
            "target_tests": ["timer/test_read.py"],
            "regression_tests": ["timer/test_src_reg.py"],
            "hidden_tests": ["timer/test_read_hidden.py"],
        },
        {
            "id": "mf_tr_attr_guard",
            "cause": "localized_attribute_typo",
            "faulty_file": "auth/check.py",
            "symbol": "can_enter",
            "buggy_file_src": (
                "from auth.role import Role\n"
                "def can_enter(r: Role) -> bool:\n"
                "    return r.is_allowd()\n"
            ),
            "patched_file_src": (
                "from auth.role import Role\n"
                "def can_enter(r: Role) -> bool:\n"
                "    return r.is_allowed()\n"
            ),
            "other_files": {
                "auth/__init__.py": "",
                "auth/role.py": "class Role:\n    def __init__(self, ok: bool): self.ok = ok\n    def is_allowed(self) -> bool: return self.ok\n",
                "auth/test_check.py": (
                    "import unittest\nfrom auth.role import Role\nfrom auth.check import can_enter\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_y(self): self.assertTrue(can_enter(Role(True)))\n"
                ),
                "auth/test_role_reg.py": (
                    "import unittest\nfrom auth.role import Role\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_n(self): self.assertFalse(Role(False).is_allowed())\n"
                ),
                "auth/test_check_hidden.py": (
                    "import unittest\nfrom auth.role import Role\nfrom auth.check import can_enter\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertFalse(can_enter(Role(False)))\n"
                ),
            },
            "target_tests": ["auth/test_check.py"],
            "regression_tests": ["auth/test_role_reg.py"],
            "hidden_tests": ["auth/test_check_hidden.py"],
        },
        # 4. ZeroDivision guards across multi-file packages
        {
            "id": "mf_tr_zd_seq_zero",
            "cause": "zero_division_empty_collection",
            "faulty_file": "statx/avg.py",
            "symbol": "mean_vals",
            "buggy_file_src": (
                "def mean_vals(xs: list[float]) -> float:\n"
                "    return sum(xs) / len(xs)\n"
            ),
            "patched_file_src": (
                "def mean_vals(xs: list[float]) -> float:\n"
                "    if not xs:\n"
                "        return 0.0\n"
                "    return sum(xs) / len(xs)\n"
            ),
            "other_files": {
                "statx/__init__.py": "",
                "statx/norm.py": "def clamp0(x: float) -> float:\n    return max(0.0, x)\n",
                "statx/test_avg.py": (
                    "import unittest\nfrom statx.avg import mean_vals\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_empty(self): self.assertEqual(mean_vals([]), 0.0)\n"
                ),
                "statx/test_norm_reg.py": (
                    "import unittest\nfrom statx.norm import clamp0\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_c(self): self.assertEqual(clamp0(-2.0), 0.0)\n"
                ),
                "statx/test_avg_hidden.py": (
                    "import unittest\nfrom statx.avg import mean_vals\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(mean_vals([2.0, 6.0]), 4.0)\n"
                ),
            },
            "target_tests": ["statx/test_avg.py"],
            "regression_tests": ["statx/test_norm_reg.py"],
            "hidden_tests": ["statx/test_avg_hidden.py"],
        },
        {
            "id": "mf_tr_zd_den_valerr",
            "cause": "zero_division_unguarded",
            "faulty_file": "fin/ratio.py",
            "symbol": "calc_ratio",
            "buggy_file_src": (
                "def calc_ratio(num: float, den: int) -> float:\n"
                "    return num / den\n"
            ),
            "patched_file_src": (
                "def calc_ratio(num: float, den: int) -> float:\n"
                "    if den == 0:\n"
                "        raise ValueError('zero')\n"
                "    return num / den\n"
            ),
            "other_files": {
                "fin/__init__.py": "",
                "fin/fee.py": "def flat_fee() -> float:\n    return 1.5\n",
                "fin/test_ratio.py": (
                    "import unittest\nfrom fin.ratio import calc_ratio\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_z(self):\n"
                    "        with self.assertRaises(ValueError): calc_ratio(1.0, 0)\n"
                ),
                "fin/test_fee_reg.py": (
                    "import unittest\nfrom fin.fee import flat_fee\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_f(self): self.assertEqual(flat_fee(), 1.5)\n"
                ),
                "fin/test_ratio_hidden.py": (
                    "import unittest\nfrom fin.ratio import calc_ratio\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(calc_ratio(9.0, 3), 3.0)\n"
                ),
            },
            "target_tests": ["fin/test_ratio.py"],
            "regression_tests": ["fin/test_fee_reg.py"],
            "hidden_tests": ["fin/test_ratio_hidden.py"],
        },
        # 5. Cross-file import relocation
        {
            "id": "mf_tr_imp_reloc",
            "cause": "cross_file_import_module_mismatch",
            "faulty_file": "ship/quote.py",
            "symbol": "quote_fee",
            "buggy_file_src": (
                "from ship.zones import base_fee\n"
                "def quote_fee(kg: float) -> float:\n"
                "    return base_fee(kg)\n"
            ),
            "patched_file_src": (
                "from ship.rates import base_fee\n"
                "def quote_fee(kg: float) -> float:\n"
                "    return base_fee(kg)\n"
            ),
            "other_files": {
                "ship/__init__.py": "",
                "ship/rates.py": "def base_fee(kg: float) -> float:\n    return round(kg * 2.5, 2)\n",
                "ship/zones.py": "def zone_ok(z: str) -> bool:\n    return z in ('A', 'B')\n",
                "ship/test_quote.py": (
                    "import unittest\nfrom ship.quote import quote_fee\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_q(self): self.assertEqual(quote_fee(4.0), 10.0)\n"
                ),
                "ship/test_zones_reg.py": (
                    "import unittest\nfrom ship.zones import zone_ok\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_z(self): self.assertTrue(zone_ok('A'))\n"
                ),
                "ship/test_quote_hidden.py": (
                    "import unittest\nfrom ship.quote import quote_fee\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(quote_fee(1.2), 3.0)\n"
                ),
            },
            "target_tests": ["ship/test_quote.py"],
            "regression_tests": ["ship/test_zones_reg.py"],
            "hidden_tests": ["ship/test_quote_hidden.py"],
        },
        {
            "id": "mf_tr_imp_cross",
            "cause": "missing_cross_file_import",
            "faulty_file": "cart/total.py",
            "symbol": "cart_sum",
            "buggy_file_src": (
                "def cart_sum(p: float) -> float:\n"
                "    return add_tax(p)\n"
            ),
            "patched_file_src": (
                "from cart.tax import add_tax\n"
                "def cart_sum(p: float) -> float:\n"
                "    return add_tax(p)\n"
            ),
            "other_files": {
                "cart/__init__.py": "",
                "cart/tax.py": "def add_tax(p: float) -> float:\n    return round(p * 1.1, 2)\n",
                "cart/fmt.py": "def fmt_usd(p: float) -> str:\n    return f'${p:.2f}'\n",
                "cart/test_total.py": (
                    "import unittest\nfrom cart.total import cart_sum\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_c(self): self.assertEqual(cart_sum(10.0), 11.0)\n"
                ),
                "cart/test_fmt_reg.py": (
                    "import unittest\nfrom cart.fmt import fmt_usd\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_f(self): self.assertEqual(fmt_usd(5.0), '$5.00')\n"
                ),
                "cart/test_total_hidden.py": (
                    "import unittest\nfrom cart.total import cart_sum\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(cart_sum(0.0), 0.0)\n"
                ),
            },
            "target_tests": ["cart/test_total.py"],
            "regression_tests": ["cart/test_fmt_reg.py"],
            "hidden_tests": ["cart/test_total_hidden.py"],
        },
        # 6. SyntaxError missing colon
        {
            "id": "mf_tr_syn_colon",
            "cause": "syntax_error_missing_colon",
            "faulty_file": "par/split.py",
            "symbol": "split_items",
            "buggy_file_src": (
                "from par.trim import tidy\n"
                "def split_items(s: str) -> list[str]\n"
                "    return [tidy(x) for x in s.split(',') if x]\n"
            ),
            "patched_file_src": (
                "from par.trim import tidy\n"
                "def split_items(s: str) -> list[str]:\n"
                "    return [tidy(x) for x in s.split(',') if x]\n"
            ),
            "other_files": {
                "par/__init__.py": "",
                "par/trim.py": "def tidy(s: str) -> str:\n    return s.strip()\n",
                "par/test_split.py": (
                    "import unittest\nfrom par.split import split_items\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_s(self): self.assertEqual(split_items(' a , b '), ['a', 'b'])\n"
                ),
                "par/test_trim_reg.py": (
                    "import unittest\nfrom par.trim import tidy\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_t(self): self.assertEqual(tidy(' x '), 'x')\n"
                ),
                "par/test_split_hidden.py": (
                    "import unittest\nfrom par.split import split_items\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(split_items(''), [])\n"
                ),
            },
            "target_tests": ["par/test_split.py"],
            "regression_tests": ["par/test_trim_reg.py"],
            "hidden_tests": ["par/test_split_hidden.py"],
        },
    ]


def _val_multifile_specs() -> List[Dict[str, Any]]:
    """Disjoint validation multi-file repository repair tasks."""
    return [
        {
            "id": "mf_val_imp_csv",
            "cause": "missing_safe_stdlib_import",
            "faulty_file": "rep/fmt.py",
            "symbol": "to_row",
            "buggy_file_src": (
                "from rep.clean import esc\n"
                "def to_row(xs: list[str]) -> str:\n"
                "    return base64.b64encode(esc(xs).encode()).decode()\n"
            ),
            "patched_file_src": (
                "import base64\n"
                "from rep.clean import esc\n"
                "def to_row(xs: list[str]) -> str:\n"
                "    return base64.b64encode(esc(xs).encode()).decode()\n"
            ),
            "other_files": {
                "rep/__init__.py": "",
                "rep/clean.py": "def esc(xs: list[str]) -> str:\n    return ','.join(xs)\n",
                "rep/test_fmt.py": (
                    "import base64, unittest\nfrom rep.fmt import to_row\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_r(self): self.assertEqual(to_row(['a', 'b']), base64.b64encode(b'a,b').decode())\n"
                ),
                "rep/test_clean_reg.py": (
                    "import unittest\nfrom rep.clean import esc\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_c(self): self.assertEqual(esc(['x']), 'x')\n"
                ),
                "rep/test_fmt_hidden.py": (
                    "import unittest\nfrom rep.fmt import to_row\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(to_row([]), '')\n"
                ),
            },
            "target_tests": ["rep/test_fmt.py"],
            "regression_tests": ["rep/test_clean_reg.py"],
            "hidden_tests": ["rep/test_fmt_hidden.py"],
        },
        {
            "id": "mf_val_kw_limit",
            "cause": "cross_file_kwarg_mismatch",
            "faulty_file": "pg/query.py",
            "symbol": "fetch_pg",
            "buggy_file_src": (
                "from pg.lim import cap_cfg\n"
                "def fetch_pg() -> int:\n"
                "    return cap_cfg(max_lim=25)['lim']\n"
            ),
            "patched_file_src": (
                "from pg.lim import cap_cfg\n"
                "def fetch_pg() -> int:\n"
                "    return cap_cfg(max_limit=25)['lim']\n"
            ),
            "other_files": {
                "pg/__init__.py": "",
                "pg/lim.py": "def cap_cfg(max_limit: int = 10) -> dict:\n    return {'lim': max_limit}\n",
                "pg/test_query.py": (
                    "import unittest\nfrom pg.query import fetch_pg\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_q(self): self.assertEqual(fetch_pg(), 25)\n"
                ),
                "pg/test_lim_reg.py": (
                    "import unittest\nfrom pg.lim import cap_cfg\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_l(self): self.assertEqual(cap_cfg(), {'lim': 10})\n"
                ),
                "pg/test_query_hidden.py": (
                    "import unittest\nfrom pg.query import fetch_pg\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(fetch_pg() - 5, 20)\n"
                ),
            },
            "target_tests": ["pg/test_query.py"],
            "regression_tests": ["pg/test_lim_reg.py"],
            "hidden_tests": ["pg/test_query_hidden.py"],
        },
        {
            "id": "mf_val_attr_buf",
            "cause": "localized_attribute_typo",
            "faulty_file": "io_pkg/head.py",
            "symbol": "head_bytes",
            "buggy_file_src": (
                "from io_pkg.buf import RingBuf\n"
                "def head_bytes(b: RingBuf) -> int:\n"
                "    return b.byte_cunt()\n"
            ),
            "patched_file_src": (
                "from io_pkg.buf import RingBuf\n"
                "def head_bytes(b: RingBuf) -> int:\n"
                "    return b.byte_count()\n"
            ),
            "other_files": {
                "io_pkg/__init__.py": "",
                "io_pkg/buf.py": "class RingBuf:\n    def __init__(self, n: int): self.n = n\n    def byte_count(self) -> int: return self.n\n",
                "io_pkg/test_head.py": (
                    "import unittest\nfrom io_pkg.buf import RingBuf\nfrom io_pkg.head import head_bytes\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_b(self): self.assertEqual(head_bytes(RingBuf(7)), 7)\n"
                ),
                "io_pkg/test_buf_reg.py": (
                    "import unittest\nfrom io_pkg.buf import RingBuf\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_r(self): self.assertEqual(RingBuf(2).byte_count(), 2)\n"
                ),
                "io_pkg/test_head_hidden.py": (
                    "import unittest\nfrom io_pkg.buf import RingBuf\nfrom io_pkg.head import head_bytes\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(head_bytes(RingBuf(0)), 0)\n"
                ),
            },
            "target_tests": ["io_pkg/test_head.py"],
            "regression_tests": ["io_pkg/test_buf_reg.py"],
            "hidden_tests": ["io_pkg/test_head_hidden.py"],
        },
        {
            "id": "mf_val_zd_unit",
            "cause": "zero_division_unguarded",
            "faulty_file": "ops/pct.py",
            "symbol": "share_pct",
            "buggy_file_src": (
                "def share_pct(part: int, tot: int) -> float:\n"
                "    return (part * 100.0) / tot\n"
            ),
            "patched_file_src": (
                "def share_pct(part: int, tot: int) -> float:\n"
                "    if tot == 0:\n"
                "        return 0.0\n"
                "    return (part * 100.0) / tot\n"
            ),
            "other_files": {
                "ops/__init__.py": "",
                "ops/tag.py": "def tag_ok() -> str:\n    return 'ok'\n",
                "ops/test_pct.py": (
                    "import unittest\nfrom ops.pct import share_pct\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_z(self): self.assertEqual(share_pct(3, 0), 0.0)\n"
                ),
                "ops/test_tag_reg.py": (
                    "import unittest\nfrom ops.tag import tag_ok\n"
                    "class R(unittest.TestCase):\n"
                    "    def test_t(self): self.assertEqual(tag_ok(), 'ok')\n"
                ),
                "ops/test_pct_hidden.py": (
                    "import unittest\nfrom ops.pct import share_pct\n"
                    "class H(unittest.TestCase):\n"
                    "    def test_h(self): self.assertEqual(share_pct(1, 4), 25.0)\n"
                ),
            },
            "target_tests": ["ops/test_pct.py"],
            "regression_tests": ["ops/test_tag_reg.py"],
            "hidden_tests": ["ops/test_pct_hidden.py"],
        },
    ]


def build_multifile_repo_repair_records() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    train_records = [_build_record_from_multifile_spec(s) for s in _train_multifile_specs()]
    val_records = [_build_record_from_multifile_spec(s) for s in _val_multifile_specs()]
    return train_records, val_records


def write_and_verify_multifile_dataset(
    out_dir: Path | None = None,
) -> Dict[str, Any]:
    train_records, val_records = build_multifile_repo_repair_records()
    train_texts = [str(r["text"]) for r in train_records]
    train_buggy_texts = [str(r["buggy_text"]) for r in train_records]
    all_train_corpus = train_texts + train_buggy_texts
    val_texts = [str(r["text"]) for r in val_records]

    _, _, reg_tasks, unseen_tasks = exp_mod.build_leak_free_datasets()
    validate_split_text_isolation(
        all_train_corpus,
        {
            "validation_multifile": val_texts + [str(r["buggy_text"]) for r in val_records],
            "reg_prompts": [t.prompt for t in reg_tasks],
            "reg_refs": [t.reference_solution for t in reg_tasks],
            "unseen_prompts": [t.prompt for t in unseen_tasks],
            "unseen_refs": [t.reference_solution for t in unseen_tasks],
        },
    )
    task_leaks = detect_task_leakage(all_train_corpus, reg_tasks + unseen_tasks)
    if task_leaks:
        raise ValueError(f"Task leakage detected: {task_leaks}")

    r6_audit = r6.audit_r6_leakage(r6.build_unseen_repo_suite(), all_train_corpus)
    r7_audit = r7.audit_r7_leakage(r7.build_r7_competitive_suite(), all_train_corpus)
    r8_audit = r8.audit_r8_leakage(r8.build_r8_verified_repair_suite(), all_train_corpus)
    for suite_name, audit in (("R6", r6_audit), ("R7", r7_audit), ("R8", r8_audit)):
        if not audit["isolation_pass"]:
            raise ValueError(f"{suite_name} leakage detected: {audit}")

    ds_dir = out_dir or (REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS")
    ds_dir.mkdir(parents=True, exist_ok=True)
    out_train = ds_dir / "train_multifile_repo_repair.jsonl"
    out_val = ds_dir / "val_multifile_repo_repair.jsonl"
    out_train.write_text("\n".join(json.dumps(r, ensure_ascii=True) for r in train_records) + "\n", encoding="utf-8")
    out_val.write_text("\n".join(json.dumps(r, ensure_ascii=True) for r in val_records) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "train_path": str(out_train),
        "val_path": str(out_val),
        "train_count": len(train_records),
        "val_count": len(val_records),
        "max_train_bytes": max(r["utf8_bytes"] for r in train_records),
        "max_val_bytes": max(r["utf8_bytes"] for r in val_records),
        "r6_leak_count": r6_audit["leak_count"],
        "r7_leak_count": r7_audit["leak_count"],
        "r8_leak_count": r8_audit["leak_count"],
        "train_sha256": hashlib.sha256(out_train.read_bytes()).hexdigest(),
        "val_sha256": hashlib.sha256(out_val.read_bytes()).hexdigest(),
    }


if __name__ == "__main__":
    print(json.dumps(write_and_verify_multifile_dataset(), indent=2, ensure_ascii=True))
