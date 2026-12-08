#!/usr/bin/env python3
"""
ZYRQUEN R1/R3 — Repository Understanding & Cross-File AST Bug Localization Engine.
Pure Python 3.11 Standard Library (zero external LLMs, zero fabricated matches).

Capabilities:
  1. Static cross-file Python repository graph (`build_repository_graph`):
     - Maps repo-relative files, module names, AST symbols (functions/async/classes/methods)
       with exact line spans, intra-function calls, imports, and reverse dependencies.
  2. Multi-signal Bug Localization (`localize_bug`):
     - Parses Python stack tracebacks, exception types/messages, failing test frames,
       cross-file import/call propagation (1-hop & 2-hop), syntax failures, and task tokens.
     - Never invents files or symbols absent from the real repository AST index.
  3. Unseen Evaluation Harness (`evaluate_bug_localization`):
     - Evaluates Top-1 file accuracy, Top-3 file accuracy, and symbol localization accuracy
       against independently labeled unseen multi-file repositories.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

_IGNORED_DIRS = frozenset({
    ".git",
    ".github",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    "data",
    "checkpoints",
    "model_registry",
    "datasets",
})

_TRACE_FRAME_RE = re.compile(r'File "([^"]+)", line (\d+)(?:, in (\S+))?')
_PYTEST_TRACE_FRAME_RE = re.compile(r"^\s*([^\s:\"']+\.py):(\d+):(?:\s*(?:in\s+(\S+))?|$)")
_EXC_LINE_RE = re.compile(r"^\s*(?:E\s+)?([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception))\s*(?::\s*(.*))?$")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,63}")
_STOPWORDS = frozenset({
    "test", "tests", "error", "failed", "failure", "exception", "traceback",
    "most", "recent", "call", "last", "line", "file", "self", "assert",
    "assertequal", "asserttrue", "assertfalse", "assertraises", "true",
    "false", "none", "return", "def", "class", "import", "from", "with",
    "the", "and", "for", "not", "expected", "actual", "value", "module",
})


def _iter_repo_py_files(root: Path, *, max_files: int = 300) -> list[Path]:
    out: list[Path] = []
    if not root.exists():
        return out
    for p in sorted(root.rglob("*.py")):
        if not p.is_file():
            continue
        try:
            parts = p.relative_to(root).parts
        except ValueError:
            continue
        if any(part in _IGNORED_DIRS or part.startswith(".") for part in parts):
            continue
        out.append(p)
        if len(out) >= max_files:
            break
    return out


def _module_name_for_rel(rel: str) -> str:
    p = Path(rel)
    parts = list(p.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _extract_calls_in_node(node: ast.AST) -> list[str]:
    calls: list[str] = []
    seen: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            fn = child.func
            name = None
            if isinstance(fn, ast.Name):
                name = fn.id
            elif isinstance(fn, ast.Attribute):
                name = fn.attr
            if name and name not in seen:
                seen.add(name)
                calls.append(name)
    return calls


def _extract_names_in_node(node: ast.AST) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and child.id not in seen:
            seen.add(child.id)
            names.append(child.id)
        elif isinstance(child, ast.Attribute) and child.attr not in seen:
            seen.add(child.attr)
            names.append(child.attr)
    return names


def build_repository_graph(repo_root: Path, *, max_files: int = 300) -> dict[str, Any]:
    """Inspect real Python files in repo_root and build an AST symbol & cross-file import graph."""
    root = Path(repo_root).resolve()
    py_files = _iter_repo_py_files(root, max_files=max_files)

    files_index: dict[str, dict[str, Any]] = {}
    module_to_file: dict[str, str] = {}
    symbol_index: dict[str, list[dict[str, Any]]] = {}

    for pyf in py_files:
        rel = pyf.relative_to(root).as_posix()
        mod_name = _module_name_for_rel(rel)
        if mod_name:
            module_to_file[mod_name] = rel
            # Also register stem fallback for flat imports when unambiguous
            short = mod_name.split(".")[-1]
            module_to_file.setdefault(short, rel)

    for pyf in py_files:
        rel = pyf.relative_to(root).as_posix()
        mod_name = _module_name_for_rel(rel)
        try:
            src = pyf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        symbols: list[dict[str, Any]] = []
        imports: list[dict[str, Any]] = []
        resolved_deps: set[str] = set()
        imported_symbol_map: dict[str, tuple[str, str]] = {}
        syntax_error: dict[str, Any] | None = None

        try:
            tree = ast.parse(src, filename=rel)
        except SyntaxError as exc:
            syntax_error = {"line": exc.lineno or 1, "message": str(exc.msg or exc)}
            tree = None

        if tree is not None:
            pkg_parts = mod_name.split(".") if mod_name else []
            if not rel.endswith("__init__.py") and pkg_parts:
                pkg_parts = pkg_parts[:-1]

            for node in tree.body:
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        target_rel = module_to_file.get(alias.name)
                        if target_rel and target_rel != rel:
                            resolved_deps.add(target_rel)
                        local_alias = alias.asname or alias.name.split(".")[0]
                        imports.append({"module": alias.name, "name": None, "asname": local_alias, "target_file": target_rel})
                        if target_rel:
                            imported_symbol_map[local_alias] = (target_rel, "*")
                elif isinstance(node, ast.ImportFrom):
                    base_mod = node.module or ""
                    if node.level and node.level > 0:
                        up = node.level - 1
                        prefix = pkg_parts[: max(0, len(pkg_parts) - up)]
                        full_mod = ".".join(prefix + ([base_mod] if base_mod else []))
                    else:
                        full_mod = base_mod
                    target_rel = module_to_file.get(full_mod) or (module_to_file.get(full_mod.split(".")[-1]) if full_mod else None)
                    if target_rel and target_rel != rel:
                        resolved_deps.add(target_rel)
                    for alias in node.names:
                        local_alias = alias.asname or alias.name
                        sub_mod = f"{full_mod}.{alias.name}" if full_mod else alias.name
                        sub_target = target_rel or module_to_file.get(sub_mod)
                        if sub_target and sub_target != rel:
                            resolved_deps.add(sub_target)
                        imports.append({"module": full_mod, "name": alias.name, "asname": local_alias, "target_file": sub_target})
                        if sub_target:
                            imported_symbol_map[local_alias] = (sub_target, alias.name)
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    kind = "async_function" if isinstance(node, ast.AsyncFunctionDef) else "function"
                    entry = {
                        "file": rel,
                        "name": node.name,
                        "qualname": node.name,
                        "kind": kind,
                        "line_start": int(node.lineno),
                        "line_end": int(getattr(node, "end_lineno", node.lineno)),
                        "calls": _extract_calls_in_node(node),
                        "names": _extract_names_in_node(node),
                    }
                    symbols.append(entry)
                    symbol_index.setdefault(node.name, []).append(entry)
                elif isinstance(node, ast.ClassDef):
                    cls_entry = {
                        "file": rel,
                        "name": node.name,
                        "qualname": node.name,
                        "kind": "class",
                        "line_start": int(node.lineno),
                        "line_end": int(getattr(node, "end_lineno", node.lineno)),
                        "calls": _extract_calls_in_node(node),
                        "names": _extract_names_in_node(node),
                    }
                    symbols.append(cls_entry)
                    symbol_index.setdefault(node.name, []).append(cls_entry)
                    for sub in node.body:
                        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            m_entry = {
                                "file": rel,
                                "name": sub.name,
                                "qualname": f"{node.name}.{sub.name}",
                                "kind": "method",
                                "line_start": int(sub.lineno),
                                "line_end": int(getattr(sub, "end_lineno", sub.lineno)),
                                "calls": _extract_calls_in_node(sub),
                                "names": _extract_names_in_node(sub),
                            }
                            symbols.append(m_entry)
                            symbol_index.setdefault(sub.name, []).append(m_entry)

        files_index[rel] = {
            "file": rel,
            "module": mod_name,
            "is_test": pyf.name.startswith("test_") or pyf.name.endswith("_test.py") or "/tests/" in f"/{rel}",
            "lines": src.splitlines(),
            "line_count": len(src.splitlines()),
            "symbols": symbols,
            "imports": imports,
            "depends_on": sorted(resolved_deps),
            "imported_symbol_map": imported_symbol_map,
            "syntax_error": syntax_error,
        }

    reverse_deps: dict[str, list[str]] = {rel: [] for rel in files_index}
    edge_count = 0
    for rel, info in files_index.items():
        for dep in info["depends_on"]:
            if dep in reverse_deps and rel not in reverse_deps[dep]:
                reverse_deps[dep].append(rel)
                edge_count += 1
    for rel in reverse_deps:
        reverse_deps[rel].sort()

    total_symbols = sum(len(info["symbols"]) for info in files_index.values())
    return {
        "repo_root": str(root),
        "files": files_index,
        "module_to_file": module_to_file,
        "symbol_index": symbol_index,
        "reverse_dependencies": reverse_deps,
        "summary": {
            "file_count": len(files_index),
            "symbol_count": total_symbols,
            "edge_count": edge_count,
        },
    }


def _resolve_trace_file(raw_path: str, root: Path, files_index: dict[str, dict[str, Any]]) -> str | None:
    raw = str(raw_path or "").strip()
    if not raw:
        return None
    norm = raw.replace("\\", "/")
    if norm in files_index:
        return norm
    try:
        p = Path(raw)
        if p.is_absolute():
            rel = p.resolve().relative_to(root).as_posix()
            if rel in files_index:
                return rel
    except Exception:
        pass
    # Match suffix from deepest segments
    parts = [seg for seg in norm.split("/") if seg]
    for i in range(len(parts)):
        cand = "/".join(parts[i:])
        if cand in files_index:
            return cand
    return None


def _symbol_for_line(file_info: dict[str, Any], line_no: int) -> dict[str, Any] | None:
    best: dict[str, Any] | None = None
    best_span = 10**9
    for sym in file_info.get("symbols") or []:
        start = int(sym["line_start"])
        end = int(sym["line_end"])
        if start <= line_no <= end:
            span = end - start
            # Prefer innermost method/function over enclosing class
            if span < best_span or (span == best_span and sym.get("kind") == "method"):
                best = sym
                best_span = span
    return best


def localize_bug(
    repo_root: Path,
    *,
    stderr: str = "",
    query: str = "",
    failing_test: str = "",
    graph: dict[str, Any] | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """
    Locate likely buggy files, symbols, and line spans inside repo_root from real
    traceback frames, failing test call graphs, syntax diagnostics, and query tokens.
    """
    root = Path(repo_root).resolve()
    repo_graph = graph if graph is not None else build_repository_graph(root)
    files_index: dict[str, dict[str, Any]] = repo_graph["files"]
    reverse_deps: dict[str, list[str]] = repo_graph["reverse_dependencies"]

    err_text = str(stderr or "")
    q_text = str(query or "")
    combined_text = f"{err_text}\n{q_text}".strip()

    # Candidate accumulation keyed by (file, qualname)
    scores: dict[tuple[str, str], float] = {}
    reasons: dict[tuple[str, str], list[str]] = {}
    meta: dict[tuple[str, str], dict[str, Any]] = {}
    signals_used: list[str] = []

    def add_signal(file_rel: str, sym: dict[str, Any] | None, weight: float, reason: str) -> None:
        f_info = files_index.get(file_rel)
        if f_info is None:
            return
        if sym is not None:
            key = (file_rel, str(sym["qualname"]))
            meta.setdefault(key, {
                "file": file_rel,
                "symbol": sym["qualname"],
                "kind": sym["kind"],
                "line_start": int(sym["line_start"]),
                "line_end": int(sym["line_end"]),
                "is_test": bool(f_info["is_test"]),
            })
        else:
            key = (file_rel, "<module>")
            meta.setdefault(key, {
                "file": file_rel,
                "symbol": "<module>",
                "kind": "module",
                "line_start": 1,
                "line_end": max(1, int(f_info["line_count"])),
                "is_test": bool(f_info["is_test"]),
            })
        scores[key] = scores.get(key, 0.0) + float(weight)
        rlist = reasons.setdefault(key, [])
        if reason not in rlist:
            rlist.append(reason)

    # 1. Syntax errors parsed from repository
    for rel, f_info in files_index.items():
        se = f_info.get("syntax_error")
        if se:
            line_no = int(se.get("line") or 1)
            key = (rel, "<module>")
            meta[key] = {
                "file": rel,
                "symbol": "<module>",
                "kind": "syntax_error",
                "line_start": line_no,
                "line_end": line_no,
                "is_test": bool(f_info["is_test"]),
            }
            boost = 14.0 if ("SyntaxError" in err_text or "IndentationError" in err_text or rel in combined_text) else 6.0
            scores[key] = scores.get(key, 0.0) + boost
            reasons.setdefault(key, []).append(f"AST SyntaxError at line {line_no}: {se.get('message')}")
            signals_used.append("syntax_error")

    # 2. Parse Python stack traceback frames (unittest + pytest) & exception lines
    frames: list[tuple[str, int, str]] = []
    for line in err_text.splitlines():
        m = _TRACE_FRAME_RE.search(line) or _PYTEST_TRACE_FRAME_RE.match(line)
        if m:
            resolved = _resolve_trace_file(m.group(1), root, files_index)
            if resolved:
                frames.append((resolved, int(m.group(2)), m.group(3) or "<module>"))

    exc_type = ""
    exc_msg = ""
    for line in err_text.splitlines():
        m_exc = _EXC_LINE_RE.match(line.strip())
        if m_exc:
            exc_type = m_exc.group(1)
            exc_msg = (m_exc.group(2) or "").strip()

    impl_frames = [(f, ln, fn) for (f, ln, fn) in frames if not files_index[f]["is_test"]]
    test_frames = [(f, ln, fn) for (f, ln, fn) in frames if files_index[f]["is_test"]]

    if impl_frames:
        signals_used.append("traceback_impl_frames")
        n_impl = len(impl_frames)
        for idx, (f_rel, ln, fn_hint) in enumerate(impl_frames):
            f_info = files_index[f_rel]
            sym = _symbol_for_line(f_info, ln)
            # Innermost implementation frame gets highest score
            is_innermost = idx == n_impl - 1
            if is_innermost and f_info["is_test"]:
                weight = 3.0
            elif is_innermost:
                weight = 12.0
            else:
                weight = 7.5 + 0.5 * idx
            add_signal(
                f_rel,
                sym,
                weight,
                f"Traceback frame line {ln} in {sym['qualname'] if sym else fn_hint}"
                + (" (innermost failure frame)" if is_innermost else ""),
            )

    # 3. Cross-file propagation from failing test file / test frames -> implementation targets
    seed_tests: list[tuple[str, int | None, str | None]] = []
    if failing_test:
        ft_rel = _resolve_trace_file(failing_test, root, files_index)
        if ft_rel:
            seed_tests.append((ft_rel, None, None))
    for f_rel, ln, fn_hint in test_frames:
        seed_tests.append((f_rel, ln, fn_hint))

    if seed_tests:
        signals_used.append("cross_file_test_propagation")
        visited_hop2: set[tuple[str, str]] = set()
        for t_rel, t_ln, t_fn in seed_tests:
            t_info = files_index[t_rel]
            t_sym = _symbol_for_line(t_info, t_ln) if t_ln else None
            # Find called symbols inside the failing test function (or entire test file)
            called_names: list[str] = list(t_sym["calls"]) if t_sym else [
                c for s in t_info["symbols"] for c in s["calls"]
            ]
            # Also include imported symbols explicitly referenced
            imp_map: dict[str, tuple[str, str]] = t_info["imported_symbol_map"]

            for cname in called_names:
                if cname in imp_map:
                    dep_file, orig_sym = imp_map[cname]
                    dep_info = files_index.get(dep_file)
                    if dep_info and not dep_info["is_test"]:
                        matched_syms = [s for s in dep_info["symbols"] if s["name"] == orig_sym]
                        for ms in matched_syms or [None]:
                            add_signal(
                                dep_file,
                                ms,
                                6.5,
                                f"Imported & called by failing test {t_rel}:{t_sym['qualname'] if t_sym else t_fn or '<module>'}",
                            )
                            # 2-hop propagation through implementation calls
                            if ms is not None:
                                dep_imp_map = dep_info["imported_symbol_map"]
                                for sub_call in ms["calls"]:
                                    if sub_call in dep_imp_map:
                                        hop2_file, hop2_sym = dep_imp_map[sub_call]
                                        hop2_info = files_index.get(hop2_file)
                                        if hop2_info and not hop2_info["is_test"] and (hop2_file, hop2_sym) not in visited_hop2:
                                            visited_hop2.add((hop2_file, hop2_sym))
                                            h2_syms = [s for s in hop2_info["symbols"] if s["name"] == hop2_sym]
                                            for hs in h2_syms or [None]:
                                                add_signal(
                                                    hop2_file,
                                                    hs,
                                                    4.0,
                                                    f"2-hop callee from {dep_file}:{ms['qualname']} -> {hop2_file}:{hop2_sym}",
                                                )

            # Fallback: if test file imports repo modules without direct name match
            for dep_file in t_info["depends_on"]:
                dep_info = files_index.get(dep_file)
                if dep_info and not dep_info["is_test"]:
                    add_signal(dep_file, None, 2.5, f"Directly imported by failing test {t_rel}")

    # 4. Exception-specific symbol / pattern localization
    if exc_type:
        signals_used.append(f"exception:{exc_type}")
        if exc_type == "NameError":
            m_n = re.search(r"name ['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]", exc_msg)
            if m_n:
                missing_name = m_n.group(1)
                for rel, f_info in files_index.items():
                    if f_info["is_test"]:
                        continue
                    for sym in f_info["symbols"]:
                        if missing_name in (sym.get("names") or []):
                            add_signal(rel, sym, 4.5, f"References undefined identifier '{missing_name}'")
        elif exc_type == "AttributeError":
            m_a = re.search(r"has no attribute ['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]", exc_msg)
            if m_a:
                attr = m_a.group(1)
                for rel, f_info in files_index.items():
                    if f_info["is_test"]:
                        continue
                    for sym in f_info["symbols"]:
                        if attr in (sym.get("names") or []) or sym["name"] == attr:
                            add_signal(rel, sym, 4.0, f"References/defines attribute '{attr}'")
        elif exc_type in {"ImportError", "ModuleNotFoundError"}:
            m_m = re.search(r"No module named ['\"]([A-Za-z_][A-Za-z0-9_.]*)['\"]", exc_msg)
            if m_m:
                missing_mod = m_m.group(1)
                for rel, f_info in files_index.items():
                    for imp in f_info["imports"]:
                        if imp["module"] == missing_mod or missing_mod in (imp["module"] or ""):
                            add_signal(rel, None, 4.5, f"Imports missing module '{missing_mod}'")

    # 5. Token / identifier matching from query & stderr against real symbol names & file stems
    raw_tokens = [t.lower() for t in _IDENT_RE.findall(combined_text)]
    # Split snake_case identifiers into sub-tokens too
    expanded_tokens: list[str] = []
    for tok in raw_tokens:
        if tok not in _STOPWORDS:
            expanded_tokens.append(tok)
        for sub in tok.split("_"):
            if len(sub) >= 3 and sub not in _STOPWORDS and sub not in expanded_tokens:
                expanded_tokens.append(sub)

    exact_idents = {t for t in _IDENT_RE.findall(combined_text) if len(t) >= 3 and t.lower() not in _STOPWORDS}
    token_set = set(expanded_tokens)

    if token_set or exact_idents:
        signals_used.append("identifier_and_token_matching")
        for rel, f_info in files_index.items():
            # Penalize test files unless query specifically asks about a test file
            file_stem = Path(rel).stem.lower()
            stem_parts = {p for p in file_stem.split("_") if len(p) >= 3 and p not in _STOPWORDS}
            stem_overlap = len(token_set & stem_parts)

            for sym in f_info["symbols"]:
                sname = sym["name"]
                sname_l = sname.lower()
                sym_score = 0.0
                sym_reasons: list[str] = []

                if sname in exact_idents:
                    sym_score += 5.5
                    sym_reasons.append(f"Exact identifier match '{sname}'")
                elif sname_l in token_set:
                    sym_score += 4.0
                    sym_reasons.append(f"Identifier token match '{sname}'")
                else:
                    s_parts = {p for p in sname_l.split("_") if len(p) >= 3 and p not in _STOPWORDS}
                    ov = sorted(token_set & s_parts)
                    if ov:
                        sym_score += min(3.5, 1.5 * len(ov))
                        sym_reasons.append(f"Symbol name overlap: {', '.join(ov[:4])}")

                # Check lines in symbol body for exception/query identifiers
                start = max(0, int(sym["line_start"]) - 1)
                end = min(len(f_info["lines"]), int(sym["line_end"]))
                body_text = "\n".join(f_info["lines"][start:end]).lower()
                body_hits = [t for t in sorted(exact_idents) if t.lower() in body_text and t != sname]
                if body_hits and sym_score > 0:
                    sym_score += min(2.5, 0.8 * len(body_hits))
                    sym_reasons.append(f"Body matches: {', '.join(body_hits[:3])}")

                if stem_overlap > 0 and sym_score > 0:
                    sym_score += 1.5
                    sym_reasons.append(f"Module stem '{file_stem}' matches task tokens")

                if sym_score > 0:
                    if f_info["is_test"] and not (rel in combined_text or Path(rel).name in combined_text):
                        sym_score *= 0.35
                    for r in sym_reasons:
                        add_signal(rel, sym, sym_score / len(sym_reasons), r)

    # Compile sorted candidates (prefer non-test implementation modules on ties)
    candidates: list[dict[str, Any]] = []
    for key, score in scores.items():
        if score <= 0:
            continue
        info = dict(meta[key])
        info["score"] = round(score, 3)
        info["reasons"] = reasons[key]
        info["imported_by"] = reverse_deps.get(info["file"], [])
        candidates.append(info)

    candidates.sort(
        key=lambda c: (
            -float(c["score"]),
            1 if c["is_test"] else 0,
            c["file"],
            int(c["line_start"]),
        )
    )
    top_candidates = candidates[: max(1, int(top_k))]
    return {
        "ok": True,
        "status": "LOCALIZED" if top_candidates else "NO_MATCH",
        "candidates": top_candidates,
        "total_candidates": len(candidates),
        "graph_summary": repo_graph["summary"],
        "signals_used": sorted(set(signals_used)),
        "external_models_used": False,
    }


def evaluate_bug_localization(cases: list[dict[str, Any]], *, top_k: int = 3) -> dict[str, Any]:
    """
    Evaluate bug localization accuracy against independently labeled cases.
    Each case provides: id, repo_root, expected_file, optional expected_symbol, stderr/query/failing_test, split.
    """
    results: list[dict[str, Any]] = []
    top1_hits = 0
    top3_hits = 0
    topk_hits = 0
    sym_hits = 0
    sym_total = 0

    for idx, case in enumerate(cases, start=1):
        root = Path(case["repo_root"]).resolve()
        loc = localize_bug(
            root,
            stderr=str(case.get("stderr") or ""),
            query=str(case.get("query") or ""),
            failing_test=str(case.get("failing_test") or ""),
            top_k=max(3, int(top_k)),
        )
        cands = loc.get("candidates") or []
        expected_file = str(case["expected_file"])
        expected_sym = case.get("expected_symbol")

        top1_ok = bool(cands and cands[0]["file"] == expected_file)
        top3_ok = any(c["file"] == expected_file for c in cands[:3])
        topk_ok = any(c["file"] == expected_file for c in cands[:top_k])
        if top1_ok:
            top1_hits += 1
        if top3_ok:
            top3_hits += 1
        if topk_ok:
            topk_hits += 1

        sym_ok: bool | None = None
        if expected_sym:
            sym_total += 1
            sym_ok = any(
                c["file"] == expected_file and c["symbol"] == expected_sym
                for c in cands[:top_k]
            )
            if sym_ok:
                sym_hits += 1

        results.append({
            "case_id": str(case.get("id") or f"case-{idx}"),
            "split": str(case.get("split") or "unseen"),
            "expected_file": expected_file,
            "expected_symbol": expected_sym,
            "predicted_top1": cands[0] if cands else None,
            "top1_file_hit": top1_ok,
            "top3_file_hit": top3_ok,
            "topk_file_hit": topk_ok,
            "symbol_hit": sym_ok,
            "status": loc["status"],
        })

    total = len(cases)
    return {
        "ok": True,
        "total_cases": total,
        "top_k": top_k,
        "top1_file_accuracy": round(top1_hits / total, 4) if total else 0.0,
        "top3_file_accuracy": round(top3_hits / total, 4) if total else 0.0,
        "topk_file_accuracy": round(topk_hits / total, 4) if total else 0.0,
        "symbol_accuracy": round(sym_hits / sym_total, 4) if sym_total else None,
        "results": results,
        "external_models_used": False,
    }
