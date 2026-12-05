"""Read-Only Repository Corpus Builder for ZYRQUEN V2.

IMPORTANT PROVENANCE NOTICE:
- Extracting functions and task snippets from this repository constructs a NEW
  experimental training corpus (`repo_extracted_new_corpus`).
- It is NOT a recovery of the original Step 6600 `transfer_train.jsonl` dataset,
  and it MUST NOT be used to claim continual training from Step 6600 without
  separate provenance verification.
- This module is strictly READ-ONLY over repository source files, existing
  datasets, and checkpoints.
"""

from __future__ import annotations

import argparse
import ast
import builtins
import hashlib
import importlib
import json
import sys
import textwrap
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

_PYTHON_CORE = Path(__file__).resolve().parent.parent
_REPO_ROOT = _PYTHON_CORE.parent
if str(_PYTHON_CORE) not in sys.path:
    sys.path.insert(0, str(_PYTHON_CORE))

from v2.zyrquen_v2_trainer import (  # noqa: E402
    ByteTokenizer,
    CodingTask,
    detect_task_leakage,
    run_code_in_sandbox,
)

# Preserve the exact 3 unseen tasks untouched for strict leakage verification.
PRESERVED_UNSEEN_TASKS: Tuple[CodingTask, ...] = (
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
        test_code="assert distinct_ordered([4, 2, 4, 1]) == [1, 2, 4]",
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
)

SAFE_STDLIB_MODULES: Set[str] = {
    "ast",
    "collections",
    "functools",
    "hashlib",
    "heapq",
    "itertools",
    "json",
    "math",
    "operator",
    "re",
    "statistics",
    "string",
    "unicodedata",
}

SAFE_STDLIB_SYMBOLS: Dict[str, Tuple[str, str]] = {
    "Counter": ("collections", "Counter"),
    "defaultdict": ("collections", "defaultdict"),
    "deque": ("collections", "deque"),
    "dataclass": ("dataclasses", "dataclass"),
    "field": ("dataclasses", "field"),
    "asdict": ("dataclasses", "asdict"),
}

SAFE_TYPING_SYMBOLS: Set[str] = {
    "Any",
    "Callable",
    "Dict",
    "Iterable",
    "List",
    "Mapping",
    "Optional",
    "Sequence",
    "Set",
    "Tuple",
    "Union",
}

UNSAFE_BUILTINS: Set[str] = {
    "__import__",
    "breakpoint",
    "compile",
    "eval",
    "exec",
    "globals",
    "input",
    "locals",
    "open",
    "vars",
}

SAFE_BUILTINS: Set[str] = set(dir(builtins)) - UNSAFE_BUILTINS

_RUN_V2_TRAIN_BUILDERS: Tuple[Tuple[str, str], ...] = (
    ("v2.zyrquen_v2_suite", "build_diverse_training_corpus"),
    ("v2.run_v2_exec_debug_skills", "build_exec_debug_splits"),
    ("v2.run_v2_general_skills_suite", "build_general_skills_corpus"),
    ("v2.run_v2_full_general_skills", "build_rich_10_skill_corpus"),
    ("v2.run_v2_compositional_generalization", "build_compositional_generalization_splits"),
    ("v2.run_v2_autonomous_agent_skills", "build_autonomous_skill_splits"),
    ("v2.run_v2_multi_step_agent_workflow", "build_multi_step_workflow_splits"),
    ("v2.run_v2_tool_planning_skills", "build_tool_planning_splits"),
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_texts(texts: Sequence[str]) -> str:
    payload = json.dumps(list(texts), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class _AstAlphaNormalizer(ast.NodeTransformer):
    """Canonicalize function, parameter, and local variable identifiers for AST dedup/leakage."""

    def __init__(self) -> None:
        self._name_map: Dict[str, str] = {}
        self._fn_idx = 0
        self._var_idx = 0

    def _alias(self, name: str) -> str:
        if name not in self._name_map:
            self._name_map[name] = f"v{self._var_idx}"
            self._var_idx += 1
        return self._name_map[name]

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node = ast.fix_missing_locations(node)
        node.name = f"fn{self._fn_idx}"
        self._fn_idx += 1
        for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
            arg.arg = self._alias(arg.arg)
            arg.annotation = None
        if node.args.vararg:
            node.args.vararg.arg = self._alias(node.args.vararg.arg)
            node.args.vararg.annotation = None
        if node.args.kwarg:
            node.args.kwarg.arg = self._alias(node.args.kwarg.arg)
            node.args.kwarg.annotation = None
        node.returns = None
        if (
            node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        ):
            node.body = node.body[1:] or [ast.Pass()]
        self.generic_visit(node)
        return node

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if node.id in self._name_map:
            node.id = self._name_map[node.id]
        elif isinstance(node.ctx, ast.Store):
            node.id = self._alias(node.id)
        return node


def normalize_ast_sha256(code: str) -> str:
    """Compute SHA-256 of alpha-normalized AST (ignoring comments, whitespace, imports, docstrings)."""
    tree = ast.parse(code)
    tree.body = [n for n in tree.body if not isinstance(n, (ast.Import, ast.ImportFrom))]
    normalized = _AstAlphaNormalizer().visit(tree)
    dumped = ast.dump(normalized, include_attributes=False)
    return hashlib.sha256(dumped.encode("utf-8")).hexdigest()


def _extract_primary_fn_name(code: str) -> Optional[str]:
    tree = ast.parse(code)
    fn_names = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
    return fn_names[-1] if fn_names else None


def _collect_free_and_unsafe_names(fn: ast.FunctionDef) -> Tuple[Set[str], Set[str]]:
    """Return `(free_names_needed, unsafe_or_dynamic_names)` for a FunctionDef."""
    bound: Set[str] = {
        a.arg for a in (fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs)
    }
    if fn.args.vararg:
        bound.add(fn.args.vararg.arg)
    if fn.args.kwarg:
        bound.add(fn.args.kwarg.arg)

    imported_names: Set[str] = set()
    bad_imports: Set[str] = set()

    for node in ast.walk(fn):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node is not fn:
            bound.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.comprehension):
            for tgt in ast.walk(node.target):
                if isinstance(tgt, ast.Name):
                    bound.add(tgt.id)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in SAFE_STDLIB_MODULES:
                    imported_names.add(alias.asname or root_mod)
                else:
                    bad_imports.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            root_mod = (node.module or "").split(".")[0]
            if root_mod in SAFE_STDLIB_MODULES:
                for alias in node.names:
                    imported_names.add(alias.asname or alias.name)
            else:
                bad_imports.add(node.module or "")

    bound |= imported_names
    free_names: Set[str] = set()
    unsafe_used: Set[str] = set(bad_imports)

    for node in ast.walk(fn):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id in UNSAFE_BUILTINS:
                unsafe_used.add(node.id)
            elif node.id not in bound and node.id not in SAFE_BUILTINS and node.id != fn.name:
                free_names.add(node.id)
        elif isinstance(node, ast.Attribute) and node.attr in {"read_text", "write_text", "open", "unlink", "rmdir", "mkdir", "system", "popen"}:
            unsafe_used.add(f".{node.attr}")

    return free_names, unsafe_used


def _build_self_contained_code(raw_code: str, free_names: Set[str]) -> Tuple[Optional[str], Optional[str]]:
    """Prepend minimal pure stdlib/typing imports if all free_names are safe; else return rejection reason."""
    allowed_set = SAFE_STDLIB_MODULES | set(SAFE_STDLIB_SYMBOLS) | SAFE_TYPING_SYMBOLS
    disallowed = sorted(n for n in free_names if n not in allowed_set)
    if disallowed:
        return None, f"dependency_disallowed:{','.join(disallowed[:4])}"

    import_lines: List[str] = []
    typing_needed = sorted(n for n in free_names if n in SAFE_TYPING_SYMBOLS)
    if typing_needed:
        import_lines.append(f"from typing import {', '.join(typing_needed)}")

    by_mod: Dict[str, List[str]] = {}
    for sym in sorted(n for n in free_names if n in SAFE_STDLIB_SYMBOLS):
        mod, obj = SAFE_STDLIB_SYMBOLS[sym]
        by_mod.setdefault(mod, []).append(obj)
    for mod in sorted(by_mod):
        import_lines.append(f"from {mod} import {', '.join(by_mod[mod])}")

    for mod in sorted(n for n in free_names if n in SAFE_STDLIB_MODULES):
        import_lines.append(f"import {mod}")

    body = raw_code.rstrip() + "\n"
    if import_lines:
        return "\n".join(import_lines) + "\n\n" + body, None
    return body, None


def _collect_protected_eval_signatures() -> Tuple[Dict[str, str], Set[str]]:
    """Collect normalized AST hashes and function names from preserved unseen + val/heldout splits."""
    protected_ast: Dict[str, str] = {}
    protected_fn_names: Set[str] = set()

    for task in PRESERVED_UNSEEN_TASKS:
        protected_ast[normalize_ast_sha256(task.reference_solution)] = task.task_id
        fn_name = _extract_primary_fn_name(task.reference_solution)
        if fn_name:
            protected_fn_names.add(fn_name)

    for mod_name, fn_name in _RUN_V2_TRAIN_BUILDERS:
        if mod_name == "v2.zyrquen_v2_suite":
            continue
        try:
            mod = importlib.import_module(mod_name)
            res = getattr(mod, fn_name)()
        except Exception:
            continue
        if isinstance(res, tuple) and len(res) >= 3:
            for split_items in res[1:]:
                for item in split_items:
                    text = getattr(item, "full_text", "")
                    if not text:
                        continue
                    try:
                        protected_ast.setdefault(
                            normalize_ast_sha256(text),
                            f"{mod_name}:{getattr(item, 'task_id', 'eval')}",
                        )
                        pfn = _extract_primary_fn_name(text)
                        if pfn:
                            protected_fn_names.add(pfn)
                    except SyntaxError:
                        continue
    return protected_ast, protected_fn_names


def _source_group_for_path(rel_path: str) -> str:
    if rel_path.startswith("python_core/v2/run_v2_"):
        return "python_core/v2/run_v2_*.py"
    if rel_path.startswith("python_core/"):
        return "python_core/"
    if rel_path.startswith("apps/core/"):
        return "apps/core/"
    return "other"


def _gather_repo_files(repo_root: Path) -> Dict[str, List[Path]]:
    run_v2_files = sorted((repo_root / "python_core" / "v2").glob("run_v2_*.py"))
    run_v2_set = {p.resolve() for p in run_v2_files}

    def _is_test_or_self(path: Path) -> bool:
        parts = set(path.parts)
        if "tests" in parts or "__pycache__" in parts:
            return True
        if path.name.startswith("test_") or path.name == "repo_corpus_builder.py":
            return True
        return False

    py_core_files = sorted(
        p
        for p in (repo_root / "python_core").rglob("*.py")
        if p.resolve() not in run_v2_set and not _is_test_or_self(p)
    )
    apps_core_files = sorted(
        p
        for p in (repo_root / "apps" / "core").rglob("*.py")
        if not _is_test_or_self(p)
    )
    return {
        "python_core/v2/run_v2_*.py": run_v2_files,
        "python_core/": py_core_files,
        "apps/core/": apps_core_files,
    }


def _extract_raw_candidates(
    repo_root: Path,
    *,
    include_task_builders: bool,
    include_ast_functions: bool,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    candidates: List[Dict[str, Any]] = []
    files_by_group = _gather_repo_files(repo_root)
    file_counts = {k: len(v) for k, v in files_by_group.items()}

    if include_task_builders:
        for mod_name, fn_name in _RUN_V2_TRAIN_BUILDERS:
            mod = importlib.import_module(mod_name)
            res = getattr(mod, fn_name)()
            src_rel = mod.__file__
            rel_path = (
                Path(src_rel).resolve().relative_to(repo_root.resolve()).as_posix()
                if src_rel
                else mod_name
            )
            group = (
                "python_core/v2/run_v2_*.py"
                if "run_v2_" in rel_path
                else _source_group_for_path(rel_path)
            )
            if mod_name == "v2.zyrquen_v2_suite":
                for idx, txt in enumerate(res[0] + res[1]):
                    candidates.append(
                        {
                            "origin_type": "task_builder",
                            "source_group": "python_core/v2/run_v2_*.py",
                            "source_file": rel_path,
                            "symbol": f"suite_item_{idx}",
                            "code": txt,
                            "test_code": None,
                        }
                    )
            else:
                for item in res[0]:
                    candidates.append(
                        {
                            "origin_type": "task_builder",
                            "source_group": group,
                            "source_file": rel_path,
                            "symbol": getattr(item, "task_id", "task"),
                            "code": item.full_text,
                            "test_code": getattr(item, "test_code", None),
                        }
                    )

    if include_ast_functions:
        for group, paths in files_by_group.items():
            for path in paths:
                rel_path = path.resolve().relative_to(repo_root.resolve()).as_posix()
                try:
                    src = path.read_text(encoding="utf-8")
                    tree = ast.parse(src)
                except (OSError, UnicodeDecodeError, SyntaxError) as exc:
                    candidates.append(
                        {
                            "origin_type": "ast_file_error",
                            "source_group": group,
                            "source_file": rel_path,
                            "symbol": "<module>",
                            "code": "",
                            "test_code": None,
                            "pre_error": f"ast_parse_error:{type(exc).__name__}",
                        }
                    )
                    continue

                for node in tree.body:
                    if isinstance(node, ast.AsyncFunctionDef):
                        candidates.append(
                            {
                                "origin_type": "ast_function",
                                "source_group": group,
                                "source_file": rel_path,
                                "symbol": node.name,
                                "code": "",
                                "test_code": None,
                                "pre_error": "async_or_decorated:async_def",
                            }
                        )
                        continue
                    if not isinstance(node, ast.FunctionDef):
                        continue
                    if node.name.startswith("test_"):
                        continue
                    seg = ast.get_source_segment(src, node)
                    if not seg:
                        seg = ast.unparse(node)
                    seg = textwrap.dedent(seg).rstrip() + "\n"
                    candidates.append(
                        {
                            "origin_type": "ast_function",
                            "source_group": group,
                            "source_file": rel_path,
                            "symbol": node.name,
                            "code": seg,
                            "test_code": None,
                            "has_decorators": bool(node.decorator_list),
                        }
                    )

    return candidates, file_counts


def build_repo_corpus_with_report(
    *,
    repo_root: Path | None = None,
    out_dir: Path | None = None,
    max_seq_len: int = 512,
    min_seq_len: int = 16,
    include_task_builders: bool = True,
    include_ast_functions: bool = True,
    run_sandbox: bool = True,
    phase1_ratio: float = 0.5,
    write_artifacts: bool = False,
) -> Dict[str, Any]:
    """Extract, validate, deduplicate, leak-check, and split a new repo-only Python corpus."""
    root = (repo_root or _REPO_ROOT).resolve()
    tok = ByteTokenizer()
    t0 = time.time()

    raw_candidates, file_counts = _extract_raw_candidates(
        root,
        include_task_builders=include_task_builders,
        include_ast_functions=include_ast_functions,
    )
    protected_ast, protected_fn_names = _collect_protected_eval_signatures()
    unseen_list = list(PRESERVED_UNSEEN_TASKS)

    rejection_counts: Counter[str] = Counter()
    source_stats: Dict[str, Dict[str, int]] = {
        k: {"raw": 0, "passed": 0, "rejected": 0}
        for k in ("python_core/v2/run_v2_*.py", "python_core/", "apps/core/")
    }
    rejected_examples: List[Dict[str, Any]] = []
    accepted: List[Dict[str, Any]] = []

    seen_sha256: Set[str] = set()
    seen_norm_ast: Set[str] = set()

    def _reject(cand: Dict[str, Any], category: str, detail: str) -> None:
        grp = cand["source_group"]
        if grp in source_stats:
            source_stats[grp]["rejected"] += 1
        rejection_counts[category] += 1
        if len(rejected_examples) < 50:
            rejected_examples.append(
                {
                    "source_group": grp,
                    "source_file": cand["source_file"],
                    "symbol": cand["symbol"],
                    "reason_category": category,
                    "detail": detail,
                }
            )

    for cand in raw_candidates:
        grp = cand["source_group"]
        if grp in source_stats:
            source_stats[grp]["raw"] += 1

        pre_err = cand.get("pre_error")
        if pre_err:
            cat, _, det = pre_err.partition(":")
            _reject(cand, cat, det or cat)
            continue

        if cand.get("has_decorators"):
            _reject(cand, "async_or_decorated", "decorated_function")
            continue

        code = cand["code"]
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            _reject(cand, "ast_parse_error", f"{exc.msg} (line {exc.lineno})")
            continue

        fn_nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
        if not fn_nodes:
            _reject(cand, "ast_parse_error", "no_top_level_function_def")
            continue

        # Dependency inspection across top-level functions in the candidate
        all_free: Set[str] = set()
        all_unsafe: Set[str] = set()
        defined_top: Set[str] = {n.name for n in fn_nodes}
        for fn in fn_nodes:
            free_n, unsafe_n = _collect_free_and_unsafe_names(fn)
            all_free |= (free_n - defined_top)
            all_unsafe |= unsafe_n

        if all_unsafe:
            _reject(cand, "unsafe_builtin_or_io", ",".join(sorted(all_unsafe)[:4]))
            continue

        self_contained_code, dep_err = _build_self_contained_code(code, all_free)
        if dep_err or self_contained_code is None:
            _reject(cand, "dependency_disallowed", dep_err or "disallowed_dependency")
            continue

        # Re-verify AST after adding minimal imports
        try:
            ast.parse(self_contained_code)
        except SyntaxError as exc:
            _reject(cand, "ast_parse_error", f"post_import:{exc.msg}")
            continue

        token_len = len(tok.encode(self_contained_code, add_eos=True))
        if token_len < min_seq_len:
            _reject(cand, "seq_len_too_short", f"tokens={token_len}<{min_seq_len}")
            continue
        if token_len > max_seq_len:
            _reject(cand, "seq_len_exceeds_max", f"tokens={token_len}>{max_seq_len}")
            continue

        # Leakage checks against the 3 preserved unseen tasks + val/heldout tasks
        fn_name = _extract_primary_fn_name(self_contained_code) or cand["symbol"]
        direct_leaks = detect_task_leakage([self_contained_code], unseen_list)
        if direct_leaks:
            _reject(cand, "leakage_unseen_3_tasks", direct_leaks[0]["reason"])
            continue

        norm_ast = normalize_ast_sha256(self_contained_code)
        if norm_ast in protected_ast:
            target_id = protected_ast[norm_ast]
            cat = (
                "leakage_unseen_3_tasks"
                if target_id.startswith("unseen_")
                else "leakage_val_or_heldout"
            )
            _reject(cand, cat, f"normalized_ast_match:{target_id}")
            continue

        if fn_name in protected_fn_names:
            _reject(cand, "leakage_val_or_heldout", f"function_name_overlap:{fn_name}")
            continue

        # Deduplication via SHA-256 and normalized AST
        raw_sha = _sha256_text(self_contained_code)
        if raw_sha in seen_sha256:
            _reject(cand, "duplicate_sha256", f"sha256:{raw_sha[:12]}")
            continue
        if norm_ast in seen_norm_ast:
            _reject(cand, "duplicate_normalized_ast", f"norm_ast:{norm_ast[:12]}")
            continue

        # Sandbox execution check
        if run_sandbox:
            test_code = cand.get("test_code") or (
                f"import inspect\n"
                f"assert callable({fn_name})\n"
                f"inspect.signature({fn_name})\n"
            )
            ok, msg = run_code_in_sandbox(self_contained_code, test_code, timeout_sec=2.0)
            if not ok:
                _reject(cand, "sandbox_test_failed", msg or "sandbox_execution_failed")
                continue

        seen_sha256.add(raw_sha)
        seen_norm_ast.add(norm_ast)
        if grp in source_stats:
            source_stats[grp]["passed"] += 1

        has_imports = bool(all_free)
        accepted.append(
            {
                "symbol": fn_name,
                "origin_type": cand["origin_type"],
                "source_group": grp,
                "source_file": cand["source_file"],
                "token_len": token_len,
                "has_stdlib_imports": has_imports,
                "has_explicit_test_code": bool(cand.get("test_code")),
                "sha256": raw_sha,
                "normalized_ast_sha256": norm_ast,
                "sandbox_verified": bool(run_sandbox),
                "code": self_contained_code,
            }
        )

    # Deterministic Phase 1 (foundational/shorter/builtin) vs Phase 2 (richer/stdlib) split
    ordered = sorted(
        accepted,
        key=lambda r: (
            1 if r["has_stdlib_imports"] else 0,
            r["token_len"],
            r["sha256"],
        ),
    )
    split_idx = int(round(len(ordered) * phase1_ratio))
    split_idx = max(1, min(split_idx, len(ordered) - 1)) if len(ordered) >= 2 else len(ordered)

    phase1_records = ordered[:split_idx]
    phase2_records = ordered[split_idx:]
    phase1_texts = [r["code"] for r in phase1_records]
    phase2_texts = [r["code"] for r in phase2_records]

    final_leaks = detect_task_leakage(phase1_texts + phase2_texts, unseen_list)
    if final_leaks:
        raise RuntimeError(f"Post-split unseen leakage invariant violated: {final_leaks}")

    p1_sha = _sha256_texts(phase1_texts)
    p2_sha = _sha256_texts(phase2_texts)
    comb_sha = _sha256_texts(phase1_texts + phase2_texts)

    token_lens = [r["token_len"] for r in ordered]
    manifest: Dict[str, Any] = {
        "schema": "zyrquen.v2.repo_corpus_manifest",
        "corpus_origin": "repo_extracted_new_corpus",
        "is_original_step6600_transfer_train": False,
        "original_transfer_train_recovered": False,
        "safe_for_step6600_continual_claim": False,
        "read_only_repo_scan": True,
        "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "elapsed_sec": round(time.time() - t0, 2),
        "config": {
            "tokenizer": "ByteTokenizer",
            "vocab_size": tok.vocab_size,
            "min_seq_len": min_seq_len,
            "max_seq_len": max_seq_len,
            "phase1_ratio": phase1_ratio,
            "sandbox_verified": bool(run_sandbox),
            "include_task_builders": bool(include_task_builders),
            "include_ast_functions": bool(include_ast_functions),
        },
        "sources_scanned_files": file_counts,
        "extraction_summary": {
            "raw_candidates_total": len(raw_candidates),
            "passed_total": len(ordered),
            "rejected_total": len(raw_candidates) - len(ordered),
            "phase1_count": len(phase1_texts),
            "phase2_count": len(phase2_texts),
            "token_len_stats": {
                "min": min(token_lens) if token_lens else 0,
                "max": max(token_lens) if token_lens else 0,
                "mean": round(sum(token_lens) / len(token_lens), 2) if token_lens else 0.0,
            },
            "rejection_breakdown": dict(sorted(rejection_counts.items())),
            "source_breakdown": source_stats,
        },
        "leakage_verification": {
            "unseen_tasks_checked": [t.task_id for t in unseen_list],
            "detect_task_leakage_count": len(final_leaks),
            "ast_clones_of_unseen_rejected": int(rejection_counts.get("leakage_unseen_3_tasks", 0)),
            "val_or_heldout_overlap_rejected": int(rejection_counts.get("leakage_val_or_heldout", 0)),
        },
        "dataset_fingerprints": {
            "phase1_dataset_sha256": p1_sha,
            "phase2_dataset_sha256": p2_sha,
            "combined_dataset_sha256": comb_sha,
        },
    }

    report: Dict[str, Any] = {
        "manifest": manifest,
        "phase1_texts": phase1_texts,
        "phase2_texts": phase2_texts,
        "phase1_records": [
            {k: v for k, v in r.items() if k != "code"} for r in phase1_records
        ],
        "phase2_records": [
            {k: v for k, v in r.items() if k != "code"} for r in phase2_records
        ],
        "rejected_samples_preview": rejected_examples,
    }

    if write_artifacts:
        target_dir = (out_dir or Path("/tmp/zyrquen_v2_repo_corpus")).resolve()
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "phase1_train.jsonl").write_text(
            "".join(json.dumps({"text": r["code"], "symbol": r["symbol"], "source_file": r["source_file"], "sha256": r["sha256"]}, ensure_ascii=False) + "\n" for r in phase1_records),
            encoding="utf-8",
        )
        (target_dir / "phase2_train.jsonl").write_text(
            "".join(json.dumps({"text": r["code"], "symbol": r["symbol"], "source_file": r["source_file"], "sha256": r["sha256"]}, ensure_ascii=False) + "\n" for r in phase2_records),
            encoding="utf-8",
        )
        (target_dir / "corpus_manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        (target_dir / "corpus_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        manifest["artifact_dir"] = str(target_dir)

    return report


def build_diverse_training_corpus(
    *,
    max_seq_len: int = 512,
    min_seq_len: int = 16,
    run_sandbox: bool = True,
) -> Tuple[List[str], List[str]]:
    """Read-only repo-first builder returning `(phase1_texts, phase2_texts)`."""
    report = build_repo_corpus_with_report(
        max_seq_len=max_seq_len,
        min_seq_len=min_seq_len,
        run_sandbox=run_sandbox,
        write_artifacts=False,
    )
    return report["phase1_texts"], report["phase2_texts"]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-Only Repository Corpus Builder for ZYRQUEN V2"
    )
    parser.add_argument("--max-seq-len", type=int, default=512)
    parser.add_argument("--min-seq-len", type=int, default=16)
    parser.add_argument("--no-sandbox", action="store_true")
    parser.add_argument("--write", action="store_true", help="Write JSONL/manifest artifacts to --out-dir")
    parser.add_argument("--out-dir", default="/tmp/zyrquen_v2_repo_corpus")
    args = parser.parse_args(argv)

    rep = build_repo_corpus_with_report(
        out_dir=Path(args.out_dir),
        max_seq_len=args.max_seq_len,
        min_seq_len=args.min_seq_len,
        run_sandbox=not args.no_sandbox,
        write_artifacts=bool(args.write),
    )
    print(json.dumps(rep["manifest"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
