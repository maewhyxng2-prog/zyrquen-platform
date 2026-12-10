"""Multi-file repair rounds, import-name interface repair and circular-import blocking.

Complements repo_depgraph (graph/ordering/composite). Everything here is deterministic and is only
a *candidate* source: every edit is applied in an isolated copy and must pass the repository tests.
The original repository is never written.
"""
from __future__ import annotations

import ast
import difflib
import re
import tempfile
from pathlib import Path
from typing import Any, Callable

import repo_repair

_SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache", ".mypy_cache"}


def _py_files(root: Path) -> list[str]:
    out: list[str] = []
    for p in sorted(Path(root).rglob("*.py")):
        rel = p.relative_to(root)
        if any(part in _SKIP_DIRS for part in rel.parts):
            continue
        out.append(rel.as_posix())
        if len(out) >= 400:
            break
    return out


def circular_import_blocker(graph: dict[str, Any], stderr: str) -> str | None:
    """Observed circular-import failure + a multi-file SCC in the graph that contains a file named in the failure."""
    text = stderr or ""
    if "circular import" not in text.lower() and "partially initialized" not in text.lower():
        return None
    for comp in graph.get("sccs") or []:
        if len(comp) > 1 and any(Path(f).name in text or f in text for f in comp):
            return (
                "DEPENDENCY_CYCLE: circular import confirmed by dependency graph (" + " <-> ".join(sorted(comp)) + "). "
                "No patch generated: breaking a cycle needs a design decision (move shared code or defer an import)."
            )
    return None


_IMPORT_ERR = re.compile(r"cannot import name '([A-Za-z_]\w*)' from '([\w.]+)'")


def interface_mismatch_candidates(root: Path, stderr: str) -> list[dict[str, Any]]:
    return _import_name_candidates(root, stderr)


def _import_name_candidates(root: Path, stderr: str) -> list[dict[str, Any]]:
    """ImportError 'cannot import name X from M' where M defines exactly one close, same-arity function.

    The edit renames X -> existing name only inside the importing file(s); it is a hypothesis
    that must still pass the repository tests before it is trusted.
    """
    root = Path(root).resolve()
    m = _IMPORT_ERR.search(stderr or "")
    if not m:
        return []
    wanted, module = m.group(1), m.group(2)
    mod_file = root / (module.replace(".", "/") + ".py")
    if not mod_file.is_file():
        mod_file = root / module.replace(".", "/") / "__init__.py"
    if not mod_file.is_file():
        return []
    try:
        tree = ast.parse(mod_file.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return []
    defs = {n.name: len(n.args.args) for n in tree.body if isinstance(n, ast.FunctionDef)}
    close = difflib.get_close_matches(wanted, list(defs), n=2, cutoff=0.5)
    if len(close) != 1:
        return []
    actual = close[0]
    out: list[dict[str, Any]] = []
    for rel in _py_files(root):
        if Path(rel).name.startswith("test_"):
            continue
        p = root / rel
        text = p.read_text(encoding="utf-8", errors="replace")
        if not re.search(rf"from\s+{re.escape(module)}\s+import\s+[^\n]*\b{re.escape(wanted)}\b", text):
            continue
        new = re.sub(rf"\b{re.escape(wanted)}\b", actual, text)
        if new != text:
            out.append({
                "origin": "interface_mismatch_rename",
                "root_cause": "interface_mismatch",
                "edits": {rel: new},
                "detail": f"{rel} imports '{wanted}' but {module} defines '{actual}'.",
            })
    return out


def iterative_multifile_repair(
    ws: Path,
    tests: list[str],
    stderr: str,
    *,
    scope_rel: str,
    diagnose: Callable[..., dict[str, Any]],
    conn: Any = None,
    command: str = "",
    max_rounds: int = 4,
) -> dict[str, Any]:
    """Apply one top candidate per round in an isolated copy, re-run tests, and follow the new failure."""
    from native_patch_generator import _copy_repo_to_isolated_temp

    rounds: list[dict[str, Any]] = []
    accumulated: dict[str, str] = {}
    cur_err = stderr
    with tempfile.TemporaryDirectory(prefix="zyrquen_mf_iso_") as tmp:
        tmp_ws = Path(tmp)
        _copy_repo_to_isolated_temp(Path(ws), tmp_ws)
        for r in range(1, max_rounds + 1):
            diag = diagnose(cur_err, tmp_ws, scope_rel=scope_rel, conn=conn, command=command)
            cands = list(diag.get("candidate_patches") or [])
            if not cands and isinstance(diag.get("patch"), dict):
                cands = [{"origin": "diagnosis_patch", "edits": diag["patch"], "root_cause": diag.get("root_cause")}]
            cands += interface_mismatch_candidates(tmp_ws, cur_err)
            cand = next((c for c in cands if _changes_something(tmp_ws, c.get("edits") or {})), None)
            if cand is None:
                rounds.append({"round": r, "status": "NO_CANDIDATE", "error_tail": cur_err[-300:]})
                break
            for rel, body in (cand.get("edits") or {}).items():
                tp, norm, terr = repo_repair._resolve_scoped(tmp_ws, scope_rel, str(rel))
                if terr or tp is None:
                    rounds.append({"round": r, "status": "BLOCKED", "error": terr})
                    return {"ok": False, "edits": accumulated, "rounds": rounds}
                tp.parent.mkdir(parents=True, exist_ok=True)
                tp.write_text(str(body), encoding="utf-8")
                accumulated[norm] = str(body)
            ast_res = repo_repair.check_python_ast(tmp_ws, sorted(accumulated))
            if ast_res["status"] == "FAIL":
                rounds.append({"round": r, "origin": cand.get("origin"), "files": sorted(cand["edits"]), "status": "AST_FAIL"})
                break
            res = repo_repair.run_repo_tests(tmp_ws, tests)
            new_err = f"{res.get('stdout') or ''}\n{res.get('stderr') or ''}".strip()
            rounds.append({
                "round": r, "origin": cand.get("origin"), "root_cause": cand.get("root_cause"),
                "files": sorted(cand["edits"]), "test_status": res.get("status"),
            })
            if res.get("status") == "PASS":
                return {"ok": True, "edits": accumulated, "rounds": rounds, "test_evidence": res}
            if new_err == cur_err:
                rounds[-1]["note"] = "no progress (identical failure)"
                break
            cur_err = new_err
    return {"ok": False, "edits": accumulated, "rounds": rounds}


def _changes_something(root: Path, edits: dict[str, Any]) -> bool:
    for rel, body in edits.items():
        p = Path(root) / str(rel)
        before = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
        if str(body) != before:
            return True
    return False
