"""Deterministic AST-verified Coding Learnability Dataset Generator & Validator.

Generates and validates a clean, zero-leakage `missing_return` Python coding
dataset partitioned strictly by template family and canonical AST structure:
  - train.jsonl  (1,000 examples)
  - val.jsonl    (50 examples)
  - unseen.jsonl (100 examples)
  - manifest.json
  - generation_report.json
  - rejected_examples.jsonl

Pure Python 3.11 standard library + ZYRQUEN native tokenizer/SFT/leakage modules.
Does not run optimization, does not start training, and does not touch checkpoints.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
import textwrap
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from apps.core.dataset_leakage_detector import DatasetLeakageDetector
from apps.core.native.dataset import SCHEMA as MANIFEST_SCHEMA
from apps.core.native.sft import SFT_SEP, encode_sft_pair
from apps.core.native.tokenizer import SCHEMA_V2, ZyrquenTokenizer

DEFAULT_SEED = 20261202
TARGET_COUNTS: dict[str, int] = {
    "train": 1000,
    "val": 50,
    "unseen": 100,
}
DEFAULT_VOCAB_SIZE = 1000
MAX_TOKEN_LENGTH = 256
TASK_FAMILY = "missing_return"


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class _AstCanonicalizer(ast.NodeTransformer):
    """Strip user-chosen identifiers and literal values to expose pure AST logic topology."""

    def __init__(self) -> None:
        self._id_map: dict[str, str] = {}
        self._counter = 0

    def _alias(self, name: str) -> str:
        # Preserve builtin/method semantics while normalizing variable & function names
        if name in _PRESERVED_NAMES:
            return name
        if name not in self._id_map:
            self._id_map[name] = f"v{self._counter}"
            self._counter += 1
        return self._id_map[name]

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node.name = "target_fn"
        node.decorator_list = []
        self.generic_visit(node)
        return node

    def visit_arg(self, node: ast.arg) -> ast.AST:
        node.arg = self._alias(node.arg)
        node.annotation = None
        return node

    def visit_Name(self, node: ast.Name) -> ast.AST:
        node.id = self._alias(node.id)
        return node

    def visit_Import(self, node: ast.Import) -> ast.AST:
        for alias in node.names:
            alias.name = "mod_sup"
            if alias.asname:
                alias.asname = self._alias(alias.asname)
        return node

    def visit_ImportFrom(self, node: ast.ImportFrom) -> ast.AST:
        node.module = "mod_sup"
        for alias in node.names:
            alias.name = self._alias(alias.name)
            if alias.asname:
                alias.asname = self._alias(alias.asname)
        return node

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        if isinstance(node.value, bool):
            return ast.copy_location(ast.Constant(value=True), node)
        if isinstance(node.value, int):
            return ast.copy_location(ast.Constant(value=1), node)
        if isinstance(node.value, float):
            return ast.copy_location(ast.Constant(value=1.0), node)
        if isinstance(node.value, str):
            return ast.copy_location(ast.Constant(value="S"), node)
        return node


_PRESERVED_NAMES = frozenset(
    {
        "abs",
        "all",
        "any",
        "bool",
        "dict",
        "divmod",
        "enumerate",
        "False",
        "float",
        "int",
        "isinstance",
        "len",
        "list",
        "max",
        "min",
        "None",
        "pow",
        "range",
        "reversed",
        "round",
        "set",
        "sorted",
        "str",
        "sum",
        "True",
        "tuple",
        "zip",
    }
)


def compute_canonical_ast_signature(code: str, support_files: dict[str, str] | None = None) -> str:
    """Compute SHA-256 over the alpha-renamed, constant-normalized AST of code + support_files."""
    tree = ast.parse(code)
    canon_main = ast.dump(_AstCanonicalizer().visit(tree), include_attributes=False)
    sup_parts: list[str] = []
    for fname in sorted((support_files or {}).keys()):
        stree = ast.parse(support_files[fname])
        sup_parts.append(ast.dump(_AstCanonicalizer().visit(stree), include_attributes=False))
    payload = canon_main + "||" + "|".join(sup_parts)
    return _sha256_text(payload)


def compute_exact_record_digest(record: dict[str, Any]) -> str:
    payload = {
        "instruction": str(record["instruction"]).strip(),
        "buggy_code": str(record["buggy_code"]).strip(),
        "fixed_code": str(record["fixed_code"]).strip(),
        "test_code": str(record["test_code"]).strip(),
        "support_files": dict(sorted((record.get("support_files") or {}).items())),
    }
    return _sha256_text(json.dumps(payload, sort_keys=True, ensure_ascii=False))


def format_sft_prompt(
    instruction: str,
    buggy_code: str,
    support_files: dict[str, str] | None = None,
) -> str:
    parts = [instruction.strip()]
    if support_files:
        for fname in sorted(support_files):
            parts.append(f"# {fname}\n{support_files[fname].strip()}")
    parts.append(buggy_code.strip())
    return "\n".join(parts)


def check_missing_return_ast_diff(buggy_code: str, fixed_code: str) -> tuple[bool, str]:
    """Verify both parse via AST, differ, and fixed_code adds non-None Return statements."""
    try:
        bug_tree = ast.parse(buggy_code)
        fix_tree = ast.parse(fixed_code)
    except SyntaxError as exc:
        return False, f"syntax_error:{exc}"

    if buggy_code.strip() == fixed_code.strip():
        return False, "identical_buggy_and_fixed"

    bug_fns = [n for n in bug_tree.body if isinstance(n, ast.FunctionDef)]
    fix_fns = [n for n in fix_tree.body if isinstance(n, ast.FunctionDef)]
    if not bug_fns or not fix_fns:
        return False, "missing_function_def"
    if bug_fns[-1].name != fix_fns[-1].name:
        return False, "function_name_mismatch"
    if [a.arg for a in bug_fns[-1].args.args] != [a.arg for a in fix_fns[-1].args.args]:
        return False, "signature_mismatch"

    bug_non_none_returns = sum(
        1 for n in ast.walk(bug_fns[-1]) if isinstance(n, ast.Return) and n.value is not None
    )
    fix_non_none_returns = sum(
        1 for n in ast.walk(fix_fns[-1]) if isinstance(n, ast.Return) and n.value is not None
    )
    if fix_non_none_returns <= bug_non_none_returns:
        return False, "fixed_does_not_add_return"

    return True, "ok"


def check_support_files(
    buggy_code: str,
    fixed_code: str,
    test_code: str,
    support_files: dict[str, str],
) -> tuple[bool, list[str]]:
    """Ensure all non-stdlib imports resolve inside support_files and every support file compiles."""
    if not isinstance(support_files, dict):
        return False, ["invalid_support_files_type"]

    missing: list[str] = []
    stdlib = getattr(sys, "stdlib_module_names", frozenset())

    for fname, content in support_files.items():
        if not isinstance(fname, str) or "/" in fname or "\\" in fname or ".." in fname or not fname.endswith(".py"):
            return False, [f"invalid_support_filename:{fname}"]
        if not isinstance(content, str) or not content.strip():
            return False, [f"empty_support_file:{fname}"]
        try:
            tree = ast.parse(content, filename=fname)
            compile(tree, fname, "exec")
        except SyntaxError as exc:
            return False, [f"support_syntax_error:{fname}:{exc}"]

    for src_label, code in (("buggy", buggy_code), ("fixed", fixed_code), ("test", test_code)):
        tree = ast.parse(code)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    mod = alias.name.split(".")[0]
                    if mod not in stdlib and f"{mod}.py" not in support_files:
                        missing.append(f"{src_label}:{mod}.py")
            elif isinstance(node, ast.ImportFrom) and node.module:
                mod = node.module.split(".")[0]
                if mod not in stdlib and f"{mod}.py" not in support_files:
                    missing.append(f"{src_label}:{mod}.py")

    return len(missing) == 0, missing


# ---------------------------------------------------------------------------
# Batched isolated subprocess runner for fast, airtight test execution
# ---------------------------------------------------------------------------

_BATCH_RUNNER_CODE = r"""
import json, os, shutil, signal, sys, tempfile, traceback

def _run_one(item):
    code = item["code"]
    test_code = item["test_code"]
    support = item.get("support_files") or {}
    timeout_sec = int(item.get("timeout_sec", 2))
    tmpdir = tempfile.mkdtemp(prefix="zq_eval_")
    added_modules = set()
    prev_sys_path = list(sys.path)
    def _alarm_handler(signum, frame):
        raise TimeoutError("execution timed out")
    old_handler = signal.signal(signal.SIGALRM, _alarm_handler)
    try:
        for fname, content in support.items():
            fpath = os.path.join(tmpdir, fname)
            with open(fpath, "w", encoding="utf-8") as fh:
                fh.write(content)
            added_modules.add(fname[:-3])
        for mod in list(added_modules):
            sys.modules.pop(mod, None)
        sys.path.insert(0, tmpdir)
        ns = {}
        signal.alarm(timeout_sec)
        exec(compile(code + "\n" + test_code, "<candidate>", "exec"), ns, ns)
        signal.alarm(0)
        return {"passed": True, "error": None}
    except Exception as exc:
        signal.alarm(0)
        return {"passed": False, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old_handler)
        sys.path[:] = prev_sys_path
        for mod in added_modules:
            sys.modules.pop(mod, None)
        shutil.rmtree(tmpdir, ignore_errors=True)

payload = json.load(sys.stdin)
results = []
for row in payload:
    bug_res = _run_one({
        "code": row["buggy_code"],
        "test_code": row["test_code"],
        "support_files": row.get("support_files") or {},
        "timeout_sec": 2,
    })
    fix_res = _run_one({
        "code": row["fixed_code"],
        "test_code": row["test_code"],
        "support_files": row.get("support_files") or {},
        "timeout_sec": 2,
    })
    results.append({"id": row["id"], "buggy": bug_res, "fixed": fix_res})
print(json.dumps(results))
"""


def execute_candidates_isolated(
    candidates: list[dict[str, Any]],
    *,
    chunk_size: int = 120,
    subprocess_timeout_sec: int = 30,
) -> dict[str, dict[str, Any]]:
    """Run buggy_code and fixed_code tests inside isolated subprocesses + fresh tmpdirs."""
    out: dict[str, dict[str, Any]] = {}
    for start in range(0, len(candidates), chunk_size):
        batch = candidates[start : start + chunk_size]
        minimal = [
            {
                "id": item["id"],
                "buggy_code": item["buggy_code"],
                "fixed_code": item["fixed_code"],
                "test_code": item["test_code"],
                "support_files": item.get("support_files") or {},
            }
            for item in batch
        ]
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _BATCH_RUNNER_CODE],
            input=json.dumps(minimal, ensure_ascii=False),
            text=True,
            capture_output=True,
            timeout=subprocess_timeout_sec,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Isolated validator subprocess failed (rc={proc.returncode}): {proc.stderr[:400]}"
            )
        parsed = json.loads(proc.stdout)
        for row in parsed:
            out[row["id"]] = row
    return out


# ---------------------------------------------------------------------------
# Split-disjoint deterministic code problem generators
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CandidateProblem:
    split: str
    domain: str
    template_family: str
    instruction: str
    buggy_code: str
    fixed_code: str
    test_code: str
    support_files: dict[str, str]


def _make_record_id(split: str, index: int, seed: int) -> str:
    tag = hashlib.sha256(f"{seed}:{split}:{index}".encode("utf-8")).hexdigest()[:8]
    return f"mr-{split}-{index:04d}-{tag}"


def _build_train_candidates(rng: random.Random) -> list[CandidateProblem]:
    """Generate >1,250 diverse train candidates across 7 disjoint template families."""
    candidates: list[CandidateProblem] = []

    # 1) tr_arith_chain (Target ~220+)
    fn_prefixes = ["calc_metric", "eval_score", "compute_delta", "adjust_total", "scale_reading"]
    stage1_ops = [
        ("p1 = a + b", lambda a, b: a + b),
        ("p1 = a * b", lambda a, b: a * b),
        ("p1 = abs(a - b)", lambda a, b: abs(a - b)),
        ("p1 = max(a, b)", lambda a, b: max(a, b)),
        ("p1 = min(a, b)", lambda a, b: min(a, b)),
        ("p1 = (a + b) // 2", lambda a, b: (a + b) // 2),
        ("p1 = a * a + b", lambda a, b: a * a + b),
        ("p1 = (a % 7) + b", lambda a, b: (a % 7) + b),
        ("p1 = a + abs(b)", lambda a, b: a + abs(b)),
        ("p1 = a * 2 - b", lambda a, b: a * 2 - b),
    ]
    stage2_ops = [
        ("p2 = p1 + 3", lambda p1, a, b: p1 + 3),
        ("p2 = p1 * 2 - 1", lambda p1, a, b: p1 * 2 - 1),
        ("p2 = max(p1, 0)", lambda p1, a, b: max(p1, 0)),
        ("p2 = min(p1, 50)", lambda p1, a, b: min(p1, 50)),
        ("p2 = abs(p1 - a)", lambda p1, a, b: abs(p1 - a)),
        ("p2 = p1 + b * 2", lambda p1, a, b: p1 + b * 2),
        ("p2 = (p1 // 2) + 1", lambda p1, a, b: (p1 // 2) + 1),
        ("p2 = p1 - (a % 5)", lambda p1, a, b: p1 - (a % 5)),
        ("p2 = (p1 % 9) ** 2", lambda p1, a, b: (p1 % 9) ** 2),
        ("p2 = p1 + a + 1", lambda p1, a, b: p1 + a + 1),
    ]
    stage3_ops = [
        ("", lambda p2, a, b: p2, "p2"),
        ("p3 = p2 + a", lambda p2, a, b: p2 + a, "p3"),
        ("p3 = max(p2, b)", lambda p2, a, b: max(p2, b), "p3"),
        ("p3 = abs(p2 - b)", lambda p2, a, b: abs(p2 - b), "p3"),
    ]
    for i1, (s1_code, s1_fn) in enumerate(stage1_ops):
        for i2, (s2_code, s2_fn) in enumerate(stage2_ops):
            for i3, (s3_code, s3_fn, ret_var) in enumerate(stage3_ops):
                fn = f"{fn_prefixes[(i1 + i2 + i3) % len(fn_prefixes)]}_{i1}_{i2}_{i3}"
                body_lines = [f"    {s1_code}", f"    {s2_code}"]
                if s3_code:
                    body_lines.append(f"    {s3_code}")
                buggy = f"def {fn}(a, b):\n" + "\n".join(body_lines) + "\n"
                fixed = buggy + f"    return {ret_var}\n"
                pairs = [(4, 3), (-2, 5), (0, 7)]
                tests = []
                for va, vb in pairs:
                    v1 = s1_fn(va, vb)
                    v2 = s2_fn(v1, va, vb)
                    v3 = s3_fn(v2, va, vb)
                    tests.append(f"assert {fn}({va}, {vb}) == {v3}")
                candidates.append(
                    CandidateProblem(
                        split="train",
                        domain="arithmetic",
                        template_family="tr_arith_chain",
                        instruction=f"Restore the missing return statement in arithmetic helper {fn}.",
                        buggy_code=buggy,
                        fixed_code=fixed,
                        test_code="\n".join(tests) + "\n",
                        support_files={},
                    )
                )

    # 2) tr_cond_dispatch (Target ~200+)
    cond_preds = [
        ("x > limit", lambda x, limit: x > limit),
        ("x <= limit", lambda x, limit: x <= limit),
        ("x % 2 == 0", lambda x, limit: x % 2 == 0),
        ("x == 0", lambda x, limit: x == 0),
        ("x + limit > 10", lambda x, limit: x + limit > 10),
        ("x < 0 or limit < 0", lambda x, limit: x < 0 or limit < 0),
        ("0 <= x <= limit", lambda x, limit: 0 <= x <= limit),
        ("x != limit and x > 0", lambda x, limit: x != limit and x > 0),
    ]
    true_branches = [
        ("out = x + limit", lambda x, limit: x + limit),
        ("out = x * 2", lambda x, limit: x * 2),
        ("out = limit - x", lambda x, limit: limit - x),
        ("out = abs(x) + 1", lambda x, limit: abs(x) + 1),
        ("out = max(x, limit)", lambda x, limit: max(x, limit)),
    ]
    false_branches = [
        ("out = x - 1", lambda x, limit: x - 1),
        ("out = limit + 5", lambda x, limit: limit + 5),
        ("out = min(x, limit)", lambda x, limit: min(x, limit)),
        ("out = abs(limit - x)", lambda x, limit: abs(limit - x)),
        ("out = x * 3 + 1", lambda x, limit: x * 3 + 1),
        ("out = 0", lambda x, limit: 0),
    ]
    cond_modes = ["end_return", "early_true_missing_false"]
    for ip, (p_code, p_fn) in enumerate(cond_preds):
        for it, (t_code, t_fn) in enumerate(true_branches):
            for ifb, (f_code, f_fn) in enumerate(false_branches):
                for im, mode in enumerate(cond_modes):
                    fn = f"route_threshold_{ip}_{it}_{ifb}_{im}"
                    if mode == "end_return":
                        buggy = (
                            f"def {fn}(x, limit):\n"
                            f"    if {p_code}:\n"
                            f"        {t_code}\n"
                            f"    else:\n"
                            f"        {f_code}\n"
                        )
                        fixed = buggy + "    return out\n"
                    else:
                        buggy = (
                            f"def {fn}(x, limit):\n"
                            f"    if {p_code}:\n"
                            f"        {t_code}\n"
                            f"        return out\n"
                            f"    {f_code}\n"
                        )
                        fixed = buggy + "    return out\n"
                    tests = []
                    for vx, vlim in [(12, 5), (0, 5), (-3, 4), (5, 5)]:
                        expected = t_fn(vx, vlim) if p_fn(vx, vlim) else f_fn(vx, vlim)
                        tests.append(f"assert {fn}({vx}, {vlim}) == {expected}")
                    candidates.append(
                        CandidateProblem(
                            split="train",
                            domain="conditional",
                            template_family="tr_cond_dispatch",
                            instruction=f"Fix conditional branching function {fn} that omits a return value.",
                            buggy_code=buggy,
                            fixed_code=fixed,
                            test_code="\n".join(tests) + "\n",
                            support_files={},
                        )
                    )

    # 3) tr_string_ops (Target ~192)
    s1_transforms = [
        ("s = raw.strip()", lambda s: s.strip()),
        ("s = raw.lower()", lambda s: s.lower()),
        ("s = raw.upper()", lambda s: s.upper()),
        ("s = raw.title()", lambda s: s.title()),
        ("s = raw.replace(' ', '_')", lambda s: s.replace(" ", "_")),
        ("s = raw.lstrip('0')", lambda s: s.lstrip("0")),
        ("s = raw.rstrip('/')", lambda s: s.rstrip("/")),
        ("s = raw.swapcase()", lambda s: s.swapcase()),
    ]
    s2_transforms = [
        ("res = s[::-1]", lambda s: s[::-1]),
        ("res = s[:4]", lambda s: s[:4]),
        ("res = s.replace('-', '')", lambda s: s.replace("-", "")),
        ("res = '-'.join(s.split())", lambda s: "-".join(s.split())),
        ("res = s.capitalize()", lambda s: s.capitalize()),
        ("res = f'{s}:{len(s)}'", lambda s: f"{s}:{len(s)}"),
        ("res = s + '_ok'", lambda s: s + "_ok"),
        ("res = s.strip('_')", lambda s: s.strip("_")),
    ]
    s3_post = [
        ("", lambda r: r),
        ("if not res:\n        res = 'empty'", lambda r: r if r else "empty"),
        ("res = f'[{res}]'", lambda r: f"[{r}]"),
    ]
    for i1, (c1, f1) in enumerate(s1_transforms):
        for i2, (c2, f2) in enumerate(s2_transforms):
            for i3, (c3, f3) in enumerate(s3_post):
                fn = f"norm_text_{i1}_{i2}_{i3}"
                body = [f"    {c1}", f"    {c2}"]
                if c3:
                    body.append(f"    {c3}")
                buggy = f"def {fn}(raw):\n" + "\n".join(body) + "\n"
                fixed = buggy + "    return res\n"
                tests = []
                for sample in ("  00Alpha-Beta/ ", "foo bar", ""):
                    exp = f3(f2(f1(sample)))
                    tests.append(f"assert {fn}({sample!r}) == {exp!r}")
                candidates.append(
                    CandidateProblem(
                        split="train",
                        domain="string",
                        template_family="tr_string_ops",
                        instruction=f"Add the missing return statement in string normalizer {fn}.",
                        buggy_code=buggy,
                        fixed_code=fixed,
                        test_code="\n".join(tests) + "\n",
                        support_files={},
                    )
                )

    # 4) tr_list_ops (Target ~192)
    l1_transforms = [
        ("ys = [x for x in xs if x > 0]", lambda xs: [x for x in xs if x > 0]),
        ("ys = [x * 2 for x in xs]", lambda xs: [x * 2 for x in xs]),
        ("ys = [abs(x) for x in xs]", lambda xs: [abs(x) for x in xs]),
        ("ys = sorted(xs)", lambda xs: sorted(xs)),
        ("ys = list(reversed(xs))", lambda xs: list(reversed(xs))),
        ("ys = xs[1:]", lambda xs: xs[1:]),
        ("ys = xs[:-1]", lambda xs: xs[:-1]),
        ("ys = [x + 1 for x in xs if x % 2 == 0]", lambda xs: [x + 1 for x in xs if x % 2 == 0]),
    ]
    l2_aggs = [
        ("ans = sum(ys)", lambda ys: sum(ys)),
        ("ans = len(ys)", lambda ys: len(ys)),
        ("ans = max(ys) if ys else 0", lambda ys: max(ys) if ys else 0),
        ("ans = min(ys) if ys else 0", lambda ys: min(ys) if ys else 0),
        ("ans = ys[0] if ys else -1", lambda ys: ys[0] if ys else -1),
        ("ans = sum(ys) + len(ys)", lambda ys: sum(ys) + len(ys)),
        ("ans = [y for y in ys if y != 0]", lambda ys: [y for y in ys if y != 0]),
        ("ans = ys[-1] - ys[0] if len(ys) >= 2 else 0", lambda ys: ys[-1] - ys[0] if len(ys) >= 2 else 0),
    ]
    l3_post = [
        ("", lambda a: a),
        ("if isinstance(ans, int):\n        ans = ans + 1", lambda a: a + 1 if isinstance(a, int) else a),
        ("if isinstance(ans, list):\n        ans = len(ans)", lambda a: len(a) if isinstance(a, list) else a),
    ]
    for i1, (c1, f1) in enumerate(l1_transforms):
        for i2, (c2, f2) in enumerate(l2_aggs):
            for i3, (c3, f3) in enumerate(l3_post):
                fn = f"process_seq_{i1}_{i2}_{i3}"
                body = [f"    {c1}", f"    {c2}"]
                if c3:
                    body.append(f"    {c3}")
                buggy = f"def {fn}(xs):\n" + "\n".join(body) + "\n"
                fixed = buggy + "    return ans\n"
                tests = []
                for arr in ([3, -1, 4, 2], [0, -5], []):
                    exp = f3(f2(f1(arr)))
                    tests.append(f"assert {fn}({arr!r}) == {exp!r}")
                candidates.append(
                    CandidateProblem(
                        split="train",
                        domain="list",
                        template_family="tr_list_ops",
                        instruction=f"Complete sequence processor {fn} by returning the computed result.",
                        buggy_code=buggy,
                        fixed_code=fixed,
                        test_code="\n".join(tests) + "\n",
                        support_files={},
                    )
                )

    # 5) tr_dict_ops (Target ~144)
    d1_transforms = [
        ("sub = {k: v + 1 for k, v in data.items()}", lambda d: {k: v + 1 for k, v in d.items()}),
        ("sub = {k: v for k, v in data.items() if v > 0}", lambda d: {k: v for k, v in d.items() if v > 0}),
        ("sub = {k.strip(): v for k, v in data.items()}", lambda d: {k.strip(): v for k, v in d.items()}),
        ("sub = {k: abs(v) for k, v in data.items()}", lambda d: {k: abs(v) for k, v in d.items()}),
        ("sub = {k: v * 2 for k, v in data.items()}", lambda d: {k: v * 2 for k, v in d.items()}),
        ("sub = {k: v for k, v in data.items() if v % 2 == 0}", lambda d: {k: v for k, v in d.items() if v % 2 == 0}),
    ]
    d2_aggs = [
        ("val = sub.get(key, 0)", lambda s, k: s.get(k, 0)),
        ("val = sum(sub.values())", lambda s, k: sum(s.values())),
        ("val = len(sub)", lambda s, k: len(s)),
        ("val = sorted(sub.keys())", lambda s, k: sorted(s.keys())),
        ("val = max(sub.values()) if sub else -1", lambda s, k: max(s.values()) if s else -1),
        ("val = sub.get(key, -1) + len(sub)", lambda s, k: s.get(k, -1) + len(s)),
    ]
    d3_post = [
        ("", lambda v: v),
        ("if isinstance(val, int):\n        val = val + 2", lambda v: v + 2 if isinstance(v, int) else v),
        ("if isinstance(val, list):\n        val = ','.join(val)", lambda v: ",".join(v) if isinstance(v, list) else v),
    ]
    for i1, (c1, f1) in enumerate(d1_transforms):
        for i2, (c2, f2) in enumerate(d2_aggs):
            for i3, (c3, f3) in enumerate(d3_post):
                fn = f"map_lookup_{i1}_{i2}_{i3}"
                body = [f"    {c1}", f"    {c2}"]
                if c3:
                    body.append(f"    {c3}")
                buggy = f"def {fn}(data, key):\n" + "\n".join(body) + "\n"
                fixed = buggy + "    return val\n"
                tests = []
                for dd, kk in [({"a": 2, "b": -3, "c": 4}, "a"), ({}, "x")]:
                    exp = f3(f2(f1(dd), kk))
                    tests.append(f"assert {fn}({dd!r}, {kk!r}) == {exp!r}")
                candidates.append(
                    CandidateProblem(
                        split="train",
                        domain="dictionary",
                        template_family="tr_dict_ops",
                        instruction=f"Fix dictionary aggregation function {fn} by returning the final value.",
                        buggy_code=buggy,
                        fixed_code=fixed,
                        test_code="\n".join(tests) + "\n",
                        support_files={},
                    )
                )

    # 6) tr_nested_logic (Target ~180)
    n_outer = [
        ("for row in grid:\n        for x in row:", lambda g, lim: [x for r in g for x in r]),
        ("for idx, row in enumerate(grid):\n        for x in row:", lambda g, lim: [x + idx for idx, r in enumerate(g) for x in r]),
    ]
    # Keep nested semantics crystal clear via direct builder per combination:
    nested_guards = [
        ("x > lim", lambda x, lim: x > lim),
        ("x >= 0", lambda x, lim: x >= 0),
        ("x % 2 == 0", lambda x, lim: x % 2 == 0),
        ("x != lim", lambda x, lim: x != lim),
        ("abs(x) <= lim", lambda x, lim: abs(x) <= lim),
    ]
    nested_accs = [
        ("acc += x", "acc = 0", lambda acc, x, idx: acc + x),
        ("acc += x * 2", "acc = 0", lambda acc, x, idx: acc + x * 2),
        ("acc += 1", "acc = 0", lambda acc, x, idx: acc + 1),
        ("acc.append(x)", "acc = []", lambda acc, x, idx: acc + [x]),
        ("acc = max(acc, x)", "acc = -999", lambda acc, x, idx: max(acc, x)),
    ]
    nested_posts = [
        ("", lambda a, g: a),
        ("if isinstance(acc, int):\n        acc = acc + len(grid)", lambda a, g: a + len(g) if isinstance(a, int) else a),
        ("if isinstance(acc, list):\n        acc = len(acc)", lambda a, g: len(a) if isinstance(a, list) else a),
    ]
    for io, use_idx in ((0, False), (1, True)):
        for ig, (g_code, g_fn) in enumerate(nested_guards):
            for ia, (acc_stmt, acc_init, acc_fn) in enumerate(nested_accs):
                for ip, (p_code, p_fn) in enumerate(nested_posts):
                    fn = f"scan_matrix_{io}_{ig}_{ia}_{ip}"
                    loop_hdr = (
                        "    for idx, row in enumerate(grid):\n"
                        if use_idx
                        else "    for row in grid:\n"
                    )
                    inner_op = acc_stmt if not (use_idx and acc_init == "acc = 0" and ia == 0) else "acc += x + idx"
                    buggy = (
                        f"def {fn}(grid, lim):\n"
                        f"    {acc_init}\n"
                        f"{loop_hdr}"
                        f"        for x in row:\n"
                        f"            if {g_code}:\n"
                        f"                {inner_op}\n"
                    )
                    if p_code:
                        buggy += f"    {p_code}\n"
                    fixed = buggy + "    return acc\n"
                    tests = []
                    for sample_grid, lim in (([[1, -2, 4], [3, 6]], 2), ([[0, 2]], 1)):
                        acc_val: Any = [] if acc_init == "acc = []" else (-999 if acc_init == "acc = -999" else 0)
                        for idx, row in enumerate(sample_grid):
                            for x in row:
                                if g_fn(x, lim):
                                    if use_idx and acc_init == "acc = 0" and ia == 0:
                                        acc_val = acc_val + x + idx
                                    else:
                                        acc_val = acc_fn(acc_val, x, idx)
                        exp = p_fn(acc_val, sample_grid)
                        tests.append(f"assert {fn}({sample_grid!r}, {lim}) == {exp!r}")
                    candidates.append(
                        CandidateProblem(
                            split="train",
                            domain="nested_logic",
                            template_family="tr_nested_logic",
                            instruction=f"Return the accumulated result from nested loop function {fn}.",
                            buggy_code=buggy,
                            fixed_code=fixed,
                            test_code="\n".join(tests) + "\n",
                            support_files={},
                        )
                    )

    # 7) tr_multifile (Target ~140+ with support_files)
    mf_helpers = [
        ("helper_math.py", "h_step", "def h_step(v):\n    return v * 2 + 1\n", lambda v: v * 2 + 1),
        ("helper_norm.py", "h_norm", "def h_norm(v):\n    return abs(v) + 3\n", lambda v: abs(v) + 3),
        ("helper_cap.py", "h_cap", "def h_cap(v):\n    return min(v, 20)\n", lambda v: min(v, 20)),
        ("helper_bump.py", "h_bump", "def h_bump(v):\n    return v + 5 if v >= 0 else 0\n", lambda v: v + 5 if v >= 0 else 0),
    ]
    mf_combines = [
        ("res = {h}(x) + y", lambda h, x, y: h(x) + y),
        ("res = {h}(x) * 2 - y", lambda h, x, y: h(x) * 2 - y),
        ("res = max({h}(x), y)", lambda h, x, y: max(h(x), y)),
        ("res = min({h}(x), {h}(y))", lambda h, x, y: min(h(x), h(y))),
        ("res = {h}(x + y) - 1", lambda h, x, y: h(x + y) - 1),
        ("res = abs({h}(x) - y)", lambda h, x, y: abs(h(x) - y)),
    ]
    mf_guards = [
        ("", lambda r: r),
        ("if res < 0:\n        res = 0", lambda r: 0 if r < 0 else r),
        ("res = res + 2", lambda r: r + 2),
        ("res = res * 3", lambda r: r * 3),
        ("if res % 2 == 0:\n        res += 1", lambda r: r + 1 if r % 2 == 0 else r),
    ]
    for im, (mfile, mfn, msrc, mfunc) in enumerate(mf_helpers):
        mod_name = mfile[:-3]
        for ic, (c_tmpl, c_fn) in enumerate(mf_combines):
            for ig, (g_code, g_fn) in enumerate(mf_guards):
                fn = f"compose_mod_{im}_{ic}_{ig}"
                c_line = c_tmpl.format(h=mfn)
                body = [f"    {c_line}"]
                if g_code:
                    body.append(f"    {g_code}")
                buggy = f"from {mod_name} import {mfn}\ndef {fn}(x, y):\n" + "\n".join(body) + "\n"
                fixed = buggy + "    return res\n"
                tests = []
                for vx, vy in ((4, 3), (-2, 5)):
                    exp = g_fn(c_fn(mfunc, vx, vy))
                    tests.append(f"assert {fn}({vx}, {vy}) == {exp}")
                candidates.append(
                    CandidateProblem(
                        split="train",
                        domain="multifile",
                        template_family="tr_multifile",
                        instruction=f"Fix multi-file helper {fn} ({mfile}) missing its return statement.",
                        buggy_code=buggy,
                        fixed_code=fixed,
                        test_code="\n".join(tests) + "\n",
                        support_files={mfile: msrc},
                    )
                )

    rng.shuffle(candidates)
    return candidates


def _build_val_candidates(rng: random.Random) -> list[CandidateProblem]:
    """Generate >80 validation candidates with AST families strictly disjoint from train & unseen."""
    candidates: list[CandidateProblem] = []

    # Validation uses distinct idioms: divmod, tuple-unpacking swap, bitwise XOR,
    # str.partition, list set-order dedup, dict key-inversion, 3-way elif, two-helper multifile.
    # 1) val_arith_divmod (12)
    dm_ops = [
        ("q, r = divmod(abs(x), d)", lambda x, d: divmod(abs(x), d)),
        ("q, r = divmod(x + 10, d)", lambda x, d: divmod(x + 10, d)),
        ("q, r = divmod(x * 3, d)", lambda x, d: divmod(x * 3, d)),
    ]
    dm_comb = [
        ("ans = q * 10 + r", lambda q, r: q * 10 + r),
        ("ans = (q ^ r) + 1", lambda q, r: (q ^ r) + 1),
        ("ans = q - r if q >= r else r - q", lambda q, r: q - r if q >= r else r - q),
        ("ans = (q + r, q * r)", lambda q, r: (q + r, q * r)),
    ]
    for i1, (c1, f1) in enumerate(dm_ops):
        for i2, (c2, f2) in enumerate(dm_comb):
            fn = f"val_divmod_{i1}_{i2}"
            buggy = f"def {fn}(x, d):\n    if d <= 0:\n        d = 2\n    {c1}\n    {c2}\n"
            fixed = buggy + "    return ans\n"
            tests = []
            for vx, vd in ((17, 5), (-9, 4), (6, 0)):
                eff_d = 2 if vd <= 0 else vd
                q, r = f1(vx, eff_d)
                exp = f2(q, r)
                tests.append(f"assert {fn}({vx}, {vd}) == {exp!r}")
            candidates.append(
                CandidateProblem(
                    split="val",
                    domain="arithmetic",
                    template_family="val_arith_divmod",
                    instruction=f"Supply the missing return in validation divmod function {fn}.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 2) val_cond_threeway (9)
    tri_conds = [
        ("n < 0", lambda n: n < 0, "n == 0", lambda n: n == 0),
        ("n % 3 == 0", lambda n: n % 3 == 0, "n % 2 == 0", lambda n: n % 2 == 0),
        ("n > 10", lambda n: n > 10, "n > 5", lambda n: n > 5),
    ]
    tri_outs = [
        (-1, 0, 1),
        (10, 20, 30),
        ("low", "mid", "high"),
    ]
    for i1, (c1, fn1, c2, fn2) in enumerate(tri_conds):
        for i2, (v1, v2, v3) in enumerate(tri_outs):
            fn = f"val_tri_band_{i1}_{i2}"
            buggy = (
                f"def {fn}(n):\n"
                f"    if {c1}:\n"
                f"        label = {v1!r}\n"
                f"    elif {c2}:\n"
                f"        label = {v2!r}\n"
                f"    else:\n"
                f"        label = {v3!r}\n"
            )
            fixed = buggy + "    return label\n"
            tests = []
            for vn in (-3, 0, 6, 15):
                exp = v1 if fn1(vn) else (v2 if fn2(vn) else v3)
                tests.append(f"assert {fn}({vn}) == {exp!r}")
            candidates.append(
                CandidateProblem(
                    split="val",
                    domain="conditional",
                    template_family="val_cond_threeway",
                    instruction=f"Repair 3-branch classifier {fn} by returning the selected label.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 3) val_str_partition (9)
    part_seps = [":", "=", "|"]
    part_picks = [
        ("res = head.strip() + '|' + tail.strip()", lambda h, t: h.strip() + "|" + t.strip()),
        ("res = (head.lower(), tail.upper())", lambda h, t: (h.lower(), t.upper())),
        ("res = tail.strip() or head.strip()", lambda h, t: t.strip() or h.strip()),
    ]
    for i1, sep in enumerate(part_seps):
        for i2, (pcode, pfn) in enumerate(part_picks):
            fn = f"val_partition_{i1}_{i2}"
            buggy = (
                f"def {fn}(text):\n"
                f"    head, _, tail = text.partition({sep!r})\n"
                f"    {pcode}\n"
            )
            fixed = buggy + "    return res\n"
            tests = []
            for txt in (f"key{sep} val ", "plain"):
                h, _, t = txt.partition(sep)
                tests.append(f"assert {fn}({txt!r}) == {pfn(h, t)!r}")
            candidates.append(
                CandidateProblem(
                    split="val",
                    domain="string",
                    template_family="val_str_partition",
                    instruction=f"Return parsed partition output from validation helper {fn}.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 4) val_list_zip_pair (9)
    zip_ops = [
        ("paired = [x + y for x, y in zip(a, b)]", lambda a, b: [x + y for x, y in zip(a, b)]),
        ("paired = [x * y for x, y in zip(a, b)]", lambda a, b: [x * y for x, y in zip(a, b)]),
        ("paired = [max(x, y) for x, y in zip(a, b)]", lambda a, b: [max(x, y) for x, y in zip(a, b)]),
    ]
    zip_posts = [
        ("", lambda p: p),
        ("paired = sum(paired)", lambda p: sum(p)),
        ("paired = tuple(paired)", lambda p: tuple(p)),
    ]
    for i1, (zc, zf) in enumerate(zip_ops):
        for i2, (pc, pf) in enumerate(zip_posts):
            fn = f"val_zip_combine_{i1}_{i2}"
            buggy = f"def {fn}(a, b):\n    {zc}\n" + (f"    {pc}\n" if pc else "")
            fixed = buggy + "    return paired\n"
            tests = []
            for la, lb in (([1, 2, 3], [4, 5, 6]), ([], [1])):
                tests.append(f"assert {fn}({la!r}, {lb!r}) == {pf(zf(la, lb))!r}")
            candidates.append(
                CandidateProblem(
                    split="val",
                    domain="list",
                    template_family="val_list_zip_pair",
                    instruction=f"Return zipped sequence combination from {fn}.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 5) val_dict_invert (9)
    inv_forms = [
        ("inv = {v: k for k, v in mapping.items()}", lambda m: {v: k for k, v in m.items()}),
        ("inv = {v: k.upper() for k, v in mapping.items()}", lambda m: {v: k.upper() for k, v in m.items()}),
        ("inv = {str(v): k for k, v in mapping.items() if v is not None}", lambda m: {str(v): k for k, v in m.items() if v is not None}),
    ]
    inv_posts = [
        ("", lambda inv: inv),
        ("inv = len(inv)", lambda inv: len(inv)),
        ("inv = sorted(inv.keys())", lambda inv: sorted(inv.keys())),
    ]
    for i1, (ic, ifn) in enumerate(inv_forms):
        for i2, (pc, pfn) in enumerate(inv_posts):
            fn = f"val_invert_map_{i1}_{i2}"
            buggy = f"def {fn}(mapping):\n    {ic}\n" + (f"    {pc}\n" if pc else "")
            fixed = buggy + "    return inv\n"
            tests = []
            for mp in ({"a": 1, "b": 2}, {}):
                tests.append(f"assert {fn}({mp!r}) == {pfn(ifn(mp))!r}")
            candidates.append(
                CandidateProblem(
                    split="val",
                    domain="dictionary",
                    template_family="val_dict_invert",
                    instruction=f"Fix dictionary inverter {fn} to return the inverted structure.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 6) val_nested_while (9)
    while_steps = [
        ("n = n // 2", lambda n: n // 2),
        ("n -= 2", lambda n: n - 2),
        ("n -= 3", lambda n: n - 3),
    ]
    while_accs = [
        ("steps += 1", "steps = 0", lambda acc, n: acc + 1),
        ("steps += n", "steps = 0", lambda acc, n: acc + n),
        ("steps.append(n)", "steps = []", lambda acc, n: acc + [n]),
    ]
    for i1, (sc, sf) in enumerate(while_steps):
        for i2, (ac, ainit, af) in enumerate(while_accs):
            fn = f"val_while_decay_{i1}_{i2}"
            buggy = (
                f"def {fn}(n):\n"
                f"    {ainit}\n"
                f"    while n > 0:\n"
                f"        {ac}\n"
                f"        {sc}\n"
            )
            fixed = buggy + "    return steps\n"
            tests = []
            for vn in (7, 0):
                acc: Any = [] if ainit == "steps = []" else 0
                cur = vn
                while cur > 0:
                    acc = af(acc, cur)
                    cur = sf(cur)
                tests.append(f"assert {fn}({vn}) == {acc!r}")
            candidates.append(
                CandidateProblem(
                    split="val",
                    domain="nested_logic",
                    template_family="val_nested_while",
                    instruction=f"Return loop tracker from validation countdown function {fn}.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 7) val_multifile_agg (12 with support_files)
    val_mods = [
        ("val_agg_mod.py", "agg_pair", "def agg_pair(u, v):\n    return (u + 1) * (v + 2)\n", lambda u, v: (u + 1) * (v + 2)),
        ("val_gate_mod.py", "gate_val", "def gate_val(u, v):\n    return u if u > v else v + 1\n", lambda u, v: u if u > v else v + 1),
    ]
    val_posts = [
        ("ans = {f}(a, b) + 4", lambda f, a, b: f(a, b) + 4),
        ("ans = ({f}(a, b), a + b)", lambda f, a, b: (f(a, b), a + b)),
        ("ans = abs({f}(a, b) - a)", lambda f, a, b: abs(f(a, b) - a)),
        ("ans = {f}(a, b) // 2", lambda f, a, b: f(a, b) // 2),
        ("ans = [{f}(a, b), {f}(b, a)]", lambda f, a, b: [f(a, b), f(b, a)]),
        ("ans = {f}(a + 1, b - 1)", lambda f, a, b: f(a + 1, b - 1)),
    ]
    for im, (mfile, mfn, msrc, mfunc) in enumerate(val_mods):
        mod_name = mfile[:-3]
        for ip, (ptmpl, pfunc) in enumerate(val_posts):
            fn = f"val_mf_run_{im}_{ip}"
            pline = ptmpl.format(f=mfn)
            buggy = f"import {mod_name}\ndef {fn}(a, b):\n    {pline.replace(mfn, f'{mod_name}.{mfn}')}\n"
            fixed = buggy + "    return ans\n"
            tests = []
            for va, vb in ((3, 5), (0, 2)):
                tests.append(f"assert {fn}({va}, {vb}) == {pfunc(mfunc, va, vb)!r}")
            candidates.append(
                CandidateProblem(
                    split="val",
                    domain="multifile",
                    template_family="val_multifile_agg",
                    instruction=f"Return result from multi-file validation module {fn} ({mfile}).",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={mfile: msrc},
                )
            )

    rng.shuffle(candidates)
    return candidates


def _build_unseen_candidates(rng: random.Random) -> list[CandidateProblem]:
    """Generate >130 unseen candidates with AST families strictly disjoint from train & val."""
    candidates: list[CandidateProblem] = []

    # Unseen uses distinct Python constructs not used in train/val:
    # sum-of-squares / polynomial list exprs, all()/any() predicates, str.splitlines/join/count,
    # set operations & enumerate comprehension, nested dict-of-lists grouping,
    # multi-module (2 support_files!) imports, etc.

    # 1) unseen_arith_poly (24)
    poly_bases = [
        ("terms = [c * (i + 1) for i, c in enumerate(coeffs)]", lambda cs: [c * (i + 1) for i, c in enumerate(cs)]),
        ("terms = [c ** 2 for c in coeffs]", lambda cs: [c ** 2 for c in cs]),
        ("terms = [c + base for c in coeffs]", lambda cs: [c + 3 for c in cs]),
        ("terms = [abs(c) * 2 for c in coeffs]", lambda cs: [abs(c) * 2 for c in cs]),
    ]
    poly_folds = [
        ("score = sum(terms) + base", lambda t, b: sum(t) + b),
        ("score = sum(terms) - min(terms, default=0)", lambda t, b: sum(t) - min(t, default=0)),
        ("score = (sum(terms), len(terms))", lambda t, b: (sum(t), len(t))),
        ("score = sum(terms) * base if terms else 0", lambda t, b: sum(t) * b if t else 0),
        ("score = max(terms, default=base) + base", lambda t, b: max(t, default=b) + b),
        ("score = round(sum(terms) / max(1, len(terms)), 2)", lambda t, b: round(sum(t) / max(1, len(t)), 2)),
    ]
    for i1, (bc, bf) in enumerate(poly_bases):
        for i2, (fc, ff) in enumerate(poly_folds):
            if i1 == 2:
                # uses base dynamically
                code_bc = bc
                eval_b = lambda cs, b: [c + b for c in cs]
            else:
                code_bc = bc
                eval_b = lambda cs, b, _bf=bf: _bf(cs)
            fn = f"unseen_poly_{i1}_{i2}"
            buggy = f"def {fn}(coeffs, base):\n    {code_bc}\n    {fc}\n"
            fixed = buggy + "    return score\n"
            tests = []
            for cs, bv in (([2, -1, 4], 3), ([], 5)):
                tests.append(f"assert {fn}({cs!r}, {bv}) == {ff(eval_b(cs, bv), bv)!r}")
            candidates.append(
                CandidateProblem(
                    split="unseen",
                    domain="arithmetic",
                    template_family="unseen_arith_poly",
                    instruction=f"Unseen polynomial scorer {fn} is missing its return statement.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 2) unseen_cond_quantifier (18) — uses all()/any()
    q_exprs = [
        ("ok = all(v > k for v in vals)", lambda vs, k: all(v > k for v in vs)),
        ("ok = any(v == k for v in vals)", lambda vs, k: any(v == k for v in vs)),
        ("ok = all(v % 2 == 0 for v in vals) and len(vals) > 0", lambda vs, k: all(v % 2 == 0 for v in vs) and len(vs) > 0),
        ("ok = any(v < 0 for v in vals) or k < 0", lambda vs, k: any(v < 0 for v in vs) or k < 0),
        ("ok = all(abs(v) <= k for v in vals)", lambda vs, k: all(abs(v) <= k for v in vs)),
        ("ok = not any(v == 0 for v in vals)", lambda vs, k: not any(v == 0 for v in vs)),
    ]
    q_posts = [
        ("", lambda ok, vs: ok),
        ("ok = 'YES' if ok else 'NO'", lambda ok, vs: "YES" if ok else "NO"),
        ("ok = (ok, len(vals))", lambda ok, vs: (ok, len(vs))),
    ]
    for i1, (qc, qf) in enumerate(q_exprs):
        for i2, (pc, pf) in enumerate(q_posts):
            fn = f"unseen_quant_{i1}_{i2}"
            buggy = f"def {fn}(vals, k):\n    {qc}\n" + (f"    {pc}\n" if pc else "")
            fixed = buggy + "    return ok\n"
            tests = []
            for vs, vk in (([2, 4, 6], 1), ([0, -1, 3], 2), ([], 3)):
                tests.append(f"assert {fn}({vs!r}, {vk}) == {pf(qf(vs, vk), vs)!r}")
            candidates.append(
                CandidateProblem(
                    split="unseen",
                    domain="conditional",
                    template_family="unseen_cond_quantifier",
                    instruction=f"Restore return in quantifier predicate {fn}.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 3) unseen_str_tokens (18)
    tok_prep = [
        ("parts = [w.strip() for w in raw.split(',') if w.strip()]", lambda s: [w.strip() for w in s.split(",") if w.strip()]),
        ("parts = [w.lower() for w in raw.splitlines() if w.strip()]", lambda s: [w.lower() for w in s.splitlines() if w.strip()]),
        ("parts = [w[:3] for w in raw.split() if len(w) >= 2]", lambda s: [w[:3] for w in s.split() if len(w) >= 2]),
    ]
    tok_outs = [
        ("out = '|'.join(parts)", lambda p: "|".join(p)),
        ("out = sorted(set(parts))", lambda p: sorted(set(p))),
        ("out = len(parts)", lambda p: len(p)),
        ("out = {w: len(w) for w in parts}", lambda p: {w: len(w) for w in p}),
        ("out = parts[0] if parts else 'none'", lambda p: p[0] if p else "none"),
        ("out = [w.upper() for w in parts]", lambda p: [w.upper() for w in p]),
    ]
    for i1, (tc, tf) in enumerate(tok_prep):
        for i2, (oc, of) in enumerate(tok_outs):
            fn = f"unseen_tokens_{i1}_{i2}"
            buggy = f"def {fn}(raw):\n    {tc}\n    {oc}\n"
            fixed = buggy + "    return out\n"
            tests = []
            for s in ("alpha, beta, alpha", "One\nTwo\n ", "x"):
                tests.append(f"assert {fn}({s!r}) == {of(tf(s))!r}")
            candidates.append(
                CandidateProblem(
                    split="unseen",
                    domain="string",
                    template_family="unseen_str_tokens",
                    instruction=f"Fix unseen tokenizer helper {fn} by returning the processed tokens.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 4) unseen_list_sets (18) — set intersection/difference & enumerate filter
    set_ops = [
        ("res = sorted(set(a) & set(b))", lambda a, b: sorted(set(a) & set(b))),
        ("res = sorted(set(a) - set(b))", lambda a, b: sorted(set(a) - set(b))),
        ("res = sorted(set(a) ^ set(b))", lambda a, b: sorted(set(a) ^ set(b))),
        ("res = [v for i, v in enumerate(a) if i % 2 == 0]", lambda a, b: [v for i, v in enumerate(a) if i % 2 == 0]),
        ("res = [x for x in a if x not in b]", lambda a, b: [x for x in a if x not in b]),
        ("res = sorted(set(a) | set(b))", lambda a, b: sorted(set(a) | set(b))),
    ]
    set_posts = [
        ("", lambda r: r),
        ("res = (len(res), res)", lambda r: (len(r), r)),
        ("res = sum(res)", lambda r: sum(r)),
    ]
    for i1, (sc, sf) in enumerate(set_ops):
        for i2, (pc, pf) in enumerate(set_posts):
            fn = f"unseen_set_list_{i1}_{i2}"
            buggy = f"def {fn}(a, b):\n    {sc}\n" + (f"    {pc}\n" if pc else "")
            fixed = buggy + "    return res\n"
            tests = []
            for la, lb in (([1, 2, 3, 4], [3, 4, 5]), ([10], [])):
                tests.append(f"assert {fn}({la!r}, {lb!r}) == {pf(sf(la, lb))!r}")
            candidates.append(
                CandidateProblem(
                    split="unseen",
                    domain="list",
                    template_family="unseen_list_sets",
                    instruction=f"Return computed list/set result in {fn}.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 5) unseen_dict_grouping (18)
    grp_ops = [
        ("grp.setdefault(k, []).append(v)", lambda ps: _grp_list(ps)),
        ("grp[k] = grp.get(k, 0) + v", lambda ps: _grp_sum(ps)),
        ("grp[k] = max(grp.get(k, v), v)", lambda ps: _grp_max(ps)),
    ]
    grp_posts = [
        ("", lambda g: g),
        ("grp = sorted(grp.items())", lambda g: sorted(g.items())),
        ("grp = len(grp)", lambda g: len(g)),
        ("grp = {k: len(v) if isinstance(v, list) else v for k, v in grp.items()}", lambda g: {k: len(v) if isinstance(v, list) else v for k, v in g.items()}),
        ("grp = sum(len(v) if isinstance(v, list) else v for v in grp.values())", lambda g: sum(len(v) if isinstance(v, list) else v for v in g.values())),
        ("grp = tuple(sorted(grp.keys()))", lambda g: tuple(sorted(g.keys()))),
    ]
    for i1, (gc, gf) in enumerate(grp_ops):
        for i2, (pc, pf) in enumerate(grp_posts):
            fn = f"unseen_group_{i1}_{i2}"
            buggy = (
                f"def {fn}(pairs):\n"
                f"    grp = {{}}\n"
                f"    for k, v in pairs:\n"
                f"        {gc}\n"
            )
            if pc:
                buggy += f"    {pc}\n"
            fixed = buggy + "    return grp\n"
            tests = []
            for ps in ([("a", 2), ("b", 5), ("a", 3)], []):
                tests.append(f"assert {fn}({ps!r}) == {pf(gf(ps))!r}")
            candidates.append(
                CandidateProblem(
                    split="unseen",
                    domain="dictionary",
                    template_family="unseen_dict_grouping",
                    instruction=f"Add return statement to grouping aggregator {fn}.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 6) unseen_nested_matrix_diag (18)
    diag_ops = [
        ("out = [grid[i][i] for i in range(len(grid))]", lambda g: [g[i][i] for i in range(len(g))]),
        ("out = [grid[i][len(grid) - 1 - i] for i in range(len(grid))]", lambda g: [g[i][len(g) - 1 - i] for i in range(len(g))]),
        ("out = [[row[c] for row in grid] for c in range(len(grid[0]))] if grid else []", lambda g: [[row[c] for row in g] for c in range(len(g[0]))] if g else []),
    ]
    diag_posts = [
        ("", lambda o: o),
        ("out = sum(out) if out and isinstance(out[0], int) else len(out)", lambda o: sum(o) if o and isinstance(o[0], int) else len(o)),
        ("out = tuple(out)", lambda o: tuple(o)),
        ("out = [x for x in out if x != 0] if out and isinstance(out[0], int) else out", lambda o: [x for x in o if x != 0] if o and isinstance(o[0], int) else o),
        ("out = max(out) if out and isinstance(out[0], int) else len(out)", lambda o: max(o) if o and isinstance(o[0], int) else len(o)),
        ("out = len(out)", lambda o: len(o)),
    ]
    for i1, (dc, df) in enumerate(diag_ops):
        for i2, (pc, pf) in enumerate(diag_posts):
            fn = f"unseen_diag_{i1}_{i2}"
            buggy = f"def {fn}(grid):\n    {dc}\n" + (f"    {pc}\n" if pc else "")
            fixed = buggy + "    return out\n"
            tests = []
            for g in ([[1, 2], [3, 4]], [[5, 0, 1], [2, 6, 3], [4, 7, 8]]):
                tests.append(f"assert {fn}({g!r}) == {pf(df(g))!r}")
            candidates.append(
                CandidateProblem(
                    split="unseen",
                    domain="nested_logic",
                    template_family="unseen_nested_matrix_diag",
                    instruction=f"Return matrix projection computed in unseen function {fn}.",
                    buggy_code=buggy,
                    fixed_code=fixed,
                    test_code="\n".join(tests) + "\n",
                    support_files={},
                )
            )

    # 7) unseen_multifile_dual (20 with 2 support_files!)
    dual_a = [
        ("u_mod_a.py", "ua_fn", "def ua_fn(n):\n    return n * n + 1\n", lambda n: n * n + 1),
        ("u_mod_c.py", "uc_fn", "def uc_fn(n):\n    return abs(n) + 4\n", lambda n: abs(n) + 4),
    ]
    dual_b = [
        ("u_mod_b.py", "ub_fn", "def ub_fn(n):\n    return n * 3 - 2\n", lambda n: n * 3 - 2),
        ("u_mod_d.py", "ud_fn", "def ud_fn(n):\n    return max(n, 1) * 2\n", lambda n: max(n, 1) * 2),
    ]
    dual_combs = [
        ("res = {fa}(x) + {fb}(y)", lambda fa, fb, x, y: fa(x) + fb(y)),
        ("res = {fa}(x) - {fb}(y)", lambda fa, fb, x, y: fa(x) - fb(y)),
        ("res = ({fa}(x), {fb}(y))", lambda fa, fb, x, y: (fa(x), fb(y))),
        ("res = max({fa}(x), {fb}(y))", lambda fa, fb, x, y: max(fa(x), fb(y))),
        ("res = {fb}({fa}(x)) + y", lambda fa, fb, x, y: fb(fa(x)) + y),
    ]
    for ia, (fa_file, fa_name, fa_src, fa_func) in enumerate(dual_a):
        for ib, (fb_file, fb_name, fb_src, fb_func) in enumerate(dual_b):
            for ic, (ctmpl, cfn) in enumerate(dual_combs):
                fn = f"unseen_dual_mf_{ia}_{ib}_{ic}"
                cline = ctmpl.format(fa=fa_name, fb=fb_name)
                buggy = (
                    f"from {fa_file[:-3]} import {fa_name}\n"
                    f"from {fb_file[:-3]} import {fb_name}\n"
                    f"def {fn}(x, y):\n"
                    f"    {cline}\n"
                )
                fixed = buggy + "    return res\n"
                tests = []
                for vx, vy in ((2, 3), (-1, 4)):
                    tests.append(f"assert {fn}({vx}, {vy}) == {cfn(fa_func, fb_func, vx, vy)!r}")
                candidates.append(
                    CandidateProblem(
                        split="unseen",
                        domain="multifile",
                        template_family="unseen_multifile_dual",
                        instruction=f"Restore return in dual-module unseen function {fn}.",
                        buggy_code=buggy,
                        fixed_code=fixed,
                        test_code="\n".join(tests) + "\n",
                        support_files={fa_file: fa_src, fb_file: fb_src},
                    )
                )

    rng.shuffle(candidates)
    return candidates


def _grp_list(ps: list[tuple[str, int]]) -> dict[str, list[int]]:
    g: dict[str, list[int]] = {}
    for k, v in ps:
        g.setdefault(k, []).append(v)
    return g


def _grp_sum(ps: list[tuple[str, int]]) -> dict[str, int]:
    g: dict[str, int] = {}
    for k, v in ps:
        g[k] = g.get(k, 0) + v
    return g


def _grp_max(ps: list[tuple[str, int]]) -> dict[str, int]:
    g: dict[str, int] = {}
    for k, v in ps:
        g[k] = max(g.get(k, v), v)
    return g


def _validate_json_schema(row: dict[str, Any]) -> tuple[bool, str]:
    required_str = ("instruction", "buggy_code", "fixed_code", "test_code")
    for key in required_str:
        if not isinstance(row.get(key), str) or not row[key].strip():
            return False, f"invalid_or_empty_{key}"
    if not isinstance(row.get("support_files"), dict):
        return False, "invalid_support_files"
    if row.get("task_family") != TASK_FAMILY:
        return False, "invalid_task_family"
    if row.get("split") not in TARGET_COUNTS:
        return False, "invalid_split"
    return True, "ok"


def generate_coding_learnability_dataset(
    out_dir: str | Path,
    *,
    seed: int = DEFAULT_SEED,
    vocab_size: int = DEFAULT_VOCAB_SIZE,
    max_token_length: int = MAX_TOKEN_LENGTH,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Generate, validate, deduplicate, audit, and persist the full dataset."""
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()) and not overwrite:
        raise FileExistsError(
            f"Target dataset directory {out} already exists and is non-empty (refusing to overwrite)."
        )
    out.mkdir(parents=True, exist_ok=True)

    rng = random.Random(seed)
    pools: dict[str, list[CandidateProblem]] = {
        "train": _build_train_candidates(rng),
        "val": _build_val_candidates(rng),
        "unseen": _build_unseen_candidates(rng),
    }

    # Verify split template families are strictly disjoint BEFORE selection
    family_sets = {
        sp: {c.template_family for c in cands} for sp, cands in pools.items()
    }
    cross_family_overlaps = {
        "train_val": sorted(family_sets["train"] & family_sets["val"]),
        "train_unseen": sorted(family_sets["train"] & family_sets["unseen"]),
        "val_unseen": sorted(family_sets["val"] & family_sets["unseen"]),
    }

    rejected: list[dict[str, Any]] = []
    seen_exact: set[str] = set()
    seen_ast: set[str] = set()

    preliminary: dict[str, list[dict[str, Any]]] = {sp: [] for sp in TARGET_COUNTS}

    for sp in ("train", "val", "unseen"):
        target_n = TARGET_COUNTS[sp]
        # Buffer slightly above target_n in case token/execution/leakage filters reject any
        candidate_objs: list[dict[str, Any]] = []
        for idx, cand in enumerate(pools[sp]):
            rec_id = _make_record_id(sp, idx, seed)
            row = {
                "id": rec_id,
                "split": sp,
                "task_family": TASK_FAMILY,
                "domain": cand.domain,
                "template_family": cand.template_family,
                "instruction": cand.instruction,
                "buggy_code": cand.buggy_code,
                "fixed_code": cand.fixed_code,
                "test_code": cand.test_code,
                "support_files": dict(cand.support_files),
                "is_multifile": bool(cand.support_files),
                "input": format_sft_prompt(cand.instruction, cand.buggy_code, cand.support_files),
                "target": cand.fixed_code,
            }
            schema_ok, schema_err = _validate_json_schema(row)
            if not schema_ok:
                rejected.append({"id": rec_id, "split": sp, "template_family": cand.template_family, "reason": schema_err})
                continue

            sup_ok, sup_missing = check_support_files(
                cand.buggy_code, cand.fixed_code, cand.test_code, cand.support_files
            )
            if not sup_ok:
                rejected.append({"id": rec_id, "split": sp, "template_family": cand.template_family, "reason": "missing_or_invalid_support_files", "detail": sup_missing})
                continue

            ast_ok, ast_err = check_missing_return_ast_diff(cand.buggy_code, cand.fixed_code)
            if not ast_ok:
                rejected.append({"id": rec_id, "split": sp, "template_family": cand.template_family, "reason": ast_err})
                continue

            try:
                compile(cand.buggy_code, f"<{rec_id}:buggy>", "exec")
                compile(cand.fixed_code, f"<{rec_id}:fixed>", "exec")
                compile(cand.test_code, f"<{rec_id}:test>", "exec")
            except SyntaxError as exc:
                rejected.append({"id": rec_id, "split": sp, "template_family": cand.template_family, "reason": "compile_error", "detail": str(exc)})
                continue

            exact_sig = compute_exact_record_digest(row)
            if exact_sig in seen_exact:
                rejected.append({"id": rec_id, "split": sp, "template_family": cand.template_family, "reason": "exact_duplicate"})
                continue

            ast_sig = compute_canonical_ast_signature(cand.fixed_code, cand.support_files)
            if ast_sig in seen_ast:
                rejected.append({"id": rec_id, "split": sp, "template_family": cand.template_family, "reason": "structural_ast_duplicate"})
                continue

            seen_exact.add(exact_sig)
            seen_ast.add(ast_sig)
            row["exact_sha256"] = exact_sig
            row["ast_signature"] = ast_sig
            candidate_objs.append(row)
            if len(candidate_objs) >= target_n + 40:
                break

        # Execute in isolated subprocesses with timeout
        exec_results = execute_candidates_isolated(candidate_objs)
        for row in candidate_objs:
            res = exec_results.get(row["id"])
            if not res:
                rejected.append({"id": row["id"], "split": sp, "template_family": row["template_family"], "reason": "missing_exec_result"})
                continue
            if res["buggy"]["passed"]:
                rejected.append({"id": row["id"], "split": sp, "template_family": row["template_family"], "reason": "buggy_unexpectedly_passed"})
                continue
            if not res["fixed"]["passed"]:
                rejected.append({"id": row["id"], "split": sp, "template_family": row["template_family"], "reason": "fixed_failed_test", "detail": res["fixed"]["error"]})
                continue
            if len(preliminary[sp]) < target_n:
                preliminary[sp].append(row)
            else:
                rejected.append({"id": row["id"], "split": sp, "template_family": row["template_family"], "reason": "surplus_above_split_target"})

    # Train BPE tokenizer STRICTLY on train split only (never val or unseen)
    train_corpus = [f"{r['input']}{SFT_SEP}{r['target']}" for r in preliminary["train"]]
    tokenizer = ZyrquenTokenizer.train(
        train_corpus,
        vocab_size=vocab_size,
        version="1.0.0",
        schema=SCHEMA_V2,
    )

    final_splits: dict[str, list[dict[str, Any]]] = {"train": [], "val": [], "unseen": []}
    token_stats: dict[str, dict[str, Any]] = {}
    for sp in ("train", "val", "unseen"):
        lengths: list[int] = []
        exceeded = 0
        for row in preliminary[sp]:
            try:
                x, _ = encode_sft_pair(
                    tokenizer,
                    row["input"],
                    row["target"],
                    max_seq_len=max_token_length,
                )
            except ValueError as exc:
                exceeded += 1
                rejected.append({"id": row["id"], "split": sp, "template_family": row["template_family"], "reason": "token_length_exceeded", "detail": str(exc)})
                continue
            row["token_length"] = len(x)
            lengths.append(len(x))
            final_splits[sp].append(row)
        token_stats[sp] = {
            "count": len(lengths),
            "min_tokens": min(lengths) if lengths else 0,
            "max_tokens": max(lengths) if lengths else 0,
            "mean_tokens": round(sum(lengths) / max(1, len(lengths)), 2),
            "exceeded_max_tokens": exceeded,
        }

    # Global post-generation audit (leakage, duplicates, missing support files, counts)
    audit = audit_dataset_splits(
        final_splits,
        cross_family_overlaps=cross_family_overlaps,
        max_token_length=max_token_length,
    )

    # Persist JSONL files (even if blocked, write actual generated outputs honestly)
    split_filenames = {"train": "train.jsonl", "val": "val.jsonl", "unseen": "unseen.jsonl"}
    files_meta: dict[str, dict[str, Any]] = {}
    for sp, fname in split_filenames.items():
        fpath = out / fname
        with fpath.open("w", encoding="utf-8") as fh:
            for row in final_splits[sp]:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        files_meta[fname] = {
            "path": fname,
            "documents": len(final_splits[sp]),
            "sha256": _sha256_file(fpath),
            "bytes": fpath.stat().st_size,
        }

    rej_path = out / "rejected_examples.jsonl"
    with rej_path.open("w", encoding="utf-8") as fh:
        for rej in rejected:
            fh.write(json.dumps(rej, ensure_ascii=False) + "\n")
    files_meta["rejected_examples.jsonl"] = {
        "path": "rejected_examples.jsonl",
        "documents": len(rejected),
        "sha256": _sha256_file(rej_path),
        "bytes": rej_path.stat().st_size,
    }

    report = {
        "generated_at_utc": _now_iso(),
        "seed": seed,
        "task_family": TASK_FAMILY,
        "target_counts": TARGET_COUNTS,
        "actual_counts": {sp: len(final_splits[sp]) for sp in TARGET_COUNTS},
        "multifile_counts": {
            sp: sum(1 for r in final_splits[sp] if r.get("is_multifile"))
            for sp in TARGET_COUNTS
        },
        "domain_distribution": {
            sp: dict(Counter(r["domain"] for r in final_splits[sp]))
            for sp in TARGET_COUNTS
        },
        "template_families": {
            sp: sorted({r["template_family"] for r in final_splits[sp]})
            for sp in TARGET_COUNTS
        },
        "tokenizer": {
            "schema": SCHEMA_V2,
            "vocab_size": tokenizer.vocab_size,
            "trained_on_split_only": "train",
            "fingerprint_sha256": tokenizer.fingerprint(),
            "max_token_length": max_token_length,
        },
        "token_stats": token_stats,
        "rejected_summary": dict(Counter(r["reason"] for r in rejected)),
        "rejected_count": len(rejected),
        "leakage_audit": audit["leakage_audit"],
        "acceptance": audit["acceptance"],
        "governance": {
            "optimizer_called": False,
            "training_started": False,
            "existing_checkpoints_modified": False,
            "push_merge_deploy": False,
        },
    }
    rep_path = out / "generation_report.json"
    rep_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    files_meta["generation_report.json"] = {
        "path": "generation_report.json",
        "sha256": _sha256_file(rep_path),
        "bytes": rep_path.stat().st_size,
    }

    split_hashes_combined = _sha256_text(
        "".join(files_meta[split_filenames[sp]]["sha256"] for sp in ("train", "val", "unseen"))
    )
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "dataset": "coding_learnability_missing_return_v1",
        "version": "1.0.0",
        "created_at_utc": _now_iso(),
        "seed": seed,
        "task_family": TASK_FAMILY,
        "content_sha256": split_hashes_combined,
        "splits": {
            sp: {
                "path": split_filenames[sp],
                "count": len(final_splits[sp]),
                "documents": len(final_splits[sp]),
                "sha256": files_meta[split_filenames[sp]]["sha256"],
                "template_family_count": len(report["template_families"][sp]),
                "template_families": report["template_families"][sp],
                "multifile_count": report["multifile_counts"][sp],
            }
            for sp in ("train", "val", "unseen")
        },
        "files": files_meta,
        "total_examples": sum(len(final_splits[sp]) for sp in TARGET_COUNTS),
        "total_template_families": sum(len(report["template_families"][sp]) for sp in TARGET_COUNTS),
        "leakage_audit": audit["leakage_audit"],
        "acceptance": audit["acceptance"],
    }
    man_path = out / "manifest.json"
    man_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest_sha256 = _sha256_file(man_path)

    return {
        "out_dir": str(out.resolve()),
        "manifest_sha256": manifest_sha256,
        "manifest": manifest,
        "report": report,
    }


def audit_dataset_splits(
    splits: dict[str, list[dict[str, Any]]],
    *,
    cross_family_overlaps: dict[str, list[str]] | None = None,
    max_token_length: int = MAX_TOKEN_LENGTH,
) -> dict[str, Any]:
    """Run independent integrity, duplicate, AST structural, and cross-split leakage checks."""
    exact_seen: set[str] = set()
    ast_seen: set[str] = set()
    exact_dups = 0
    ast_dups = 0
    missing_support = 0
    ast_failures = 0
    token_failures = 0

    ast_by_split: dict[str, set[str]] = {sp: set() for sp in TARGET_COUNTS}
    fam_by_split: dict[str, set[str]] = {sp: set() for sp in TARGET_COUNTS}

    for sp, rows in splits.items():
        for row in rows:
            ok_sup, _ = check_support_files(
                row["buggy_code"], row["fixed_code"], row["test_code"], row.get("support_files") or {}
            )
            if not ok_sup:
                missing_support += 1
            ok_ast, _ = check_missing_return_ast_diff(row["buggy_code"], row["fixed_code"])
            if not ok_ast:
                ast_failures += 1
            ex = compute_exact_record_digest(row)
            if ex in exact_seen:
                exact_dups += 1
            exact_seen.add(ex)

            ast_sig = compute_canonical_ast_signature(row["fixed_code"], row.get("support_files") or {})
            if ast_sig in ast_seen:
                ast_dups += 1
            ast_seen.add(ast_sig)
            ast_by_split[sp].add(ast_sig)
            fam_by_split[sp].add(str(row["template_family"]))

            if int(row.get("token_length", max_token_length + 1)) > max_token_length:
                token_failures += 1

    cross_ast_overlaps = {
        "train_val": len(ast_by_split["train"] & ast_by_split["val"]),
        "train_unseen": len(ast_by_split["train"] & ast_by_split["unseen"]),
        "val_unseen": len(ast_by_split["val"] & ast_by_split["unseen"]),
    }
    fam_overlaps = cross_family_overlaps or {
        "train_val": sorted(fam_by_split["train"] & fam_by_split["val"]),
        "train_unseen": sorted(fam_by_split["train"] & fam_by_split["unseen"]),
        "val_unseen": sorted(fam_by_split["val"] & fam_by_split["unseen"]),
    }

    # Semantic exact-hash cross-split check using ZYRQUEN's DatasetLeakageDetector
    detector = DatasetLeakageDetector(
        simhash_max_hamming=8,
        min_semantic_similarity=0.88,
        reference_splits=("train", "val"),
    )
    semantic_report = detector.check_entries(
        {
            "train": [{"input": r["input"], "target": r["target"]} for r in splits["train"]],
            "val": [{"input": r["input"], "target": r["target"]} for r in splits["val"]],
            "unseen": [{"input": r["input"], "target": r["target"]} for r in splits["unseen"]],
        },
        check_internal_splits=True,
    )

    leakage_count = (
        sum(cross_ast_overlaps.values())
        + sum(len(v) for v in fam_overlaps.values())
        + semantic_report.exact_matches
    )
    duplicate_count = exact_dups + ast_dups

    counts_match = all(len(splits.get(sp, [])) == TARGET_COUNTS[sp] for sp in TARGET_COUNTS)
    all_passed = (
        counts_match
        and leakage_count == 0
        and duplicate_count == 0
        and missing_support == 0
        and ast_failures == 0
        and token_failures == 0
    )

    return {
        "leakage_audit": {
            "status": "PASS" if leakage_count == 0 else "FAIL",
            "leakage_count": leakage_count,
            "cross_split_ast_overlaps": cross_ast_overlaps,
            "cross_split_family_overlaps": fam_overlaps,
            "semantic_detector": {
                "exact_matches": semantic_report.exact_matches,
                "near_duplicate_matches": semantic_report.near_duplicate_matches,
                "structural_matches": semantic_report.structural_matches,
            },
        },
        "acceptance": {
            "dataset_integrity": "PASS" if all_passed else "BLOCKED",
            "counts_match": counts_match,
            "actual_counts": {sp: len(splits.get(sp, [])) for sp in TARGET_COUNTS},
            "target_counts": TARGET_COUNTS,
            "leakage_count": leakage_count,
            "duplicate_count": duplicate_count,
            "exact_duplicates": exact_dups,
            "structural_ast_duplicates": ast_dups,
            "missing_support_files": missing_support,
            "ast_validation_failures": ast_failures,
            "token_limit_failures": token_failures,
        },
    }


def validate_persisted_dataset(dataset_dir: str | Path) -> dict[str, Any]:
    """Re-read all persisted JSONL + manifest files, verify SHA-256, and re-run isolated tests."""
    d = Path(dataset_dir)
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    hash_mismatches: list[str] = []
    for fname, meta in manifest["files"].items():
        fpath = d / fname
        if not fpath.is_file():
            hash_mismatches.append(f"missing:{fname}")
            continue
        actual_sha = _sha256_file(fpath)
        if actual_sha != meta["sha256"]:
            hash_mismatches.append(f"sha256_mismatch:{fname}")

    splits: dict[str, list[dict[str, Any]]] = {}
    exec_failures: list[dict[str, Any]] = []
    for sp in ("train", "val", "unseen"):
        fpath = d / manifest["splits"][sp]["path"]
        rows = [
            json.loads(line)
            for line in fpath.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        splits[sp] = rows
        exec_res = execute_candidates_isolated(rows)
        for row in rows:
            res = exec_res[row["id"]]
            if res["buggy"]["passed"] or not res["fixed"]["passed"]:
                exec_failures.append({"split": sp, "id": row["id"], "result": res})

    audit = audit_dataset_splits(splits)
    overall_pass = (
        not hash_mismatches
        and not exec_failures
        and audit["acceptance"]["dataset_integrity"] == "PASS"
    )
    return {
        "status": "PASS" if overall_pass else "BLOCKED",
        "hash_mismatches": hash_mismatches,
        "exec_failures": exec_failures,
        "split_counts": {sp: len(rows) for sp, rows in splits.items()},
        "audit": audit,
    }


def main() -> int:
    target_dir = Path("data/coding_learnability_v1")
    result = generate_coding_learnability_dataset(target_dir, overwrite=False)
    verified = validate_persisted_dataset(target_dir)
    summary = {
        "out_dir": result["out_dir"],
        "manifest_sha256": result["manifest_sha256"],
        "files": result["manifest"]["files"],
        "report_summary": {
            "actual_counts": result["report"]["actual_counts"],
            "multifile_counts": result["report"]["multifile_counts"],
            "token_stats": result["report"]["token_stats"],
            "rejected_count": result["report"]["rejected_count"],
            "rejected_summary": result["report"]["rejected_summary"],
            "leakage_audit": result["report"]["leakage_audit"],
            "acceptance": result["report"]["acceptance"],
        },
        "independent_revalidation": verified,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if verified["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
