#!/usr/bin/env python3
"""ZYRQUEN Omega - Repository Dependency Graph (isolated module stage).

READ-ONLY repository inspection. No file writes, no Git, no training,
no changes to intelligence_workflow.py / native_patch_generator.py / repo_repair.py.
Uses AST only for parsing.
"""
from __future__ import annotations
import ast
from pathlib import Path, PurePosixPath
from typing import Any

PROTECTED_TOP_DIRS = frozenset({".git", "data", "checkpoints", "node_modules", ".venv", "venv", "dist", "build", "__pycache__", ".pytest_cache"})
PROTECTED_SUFFIXES = (".pyc", ".pyo", ".so", ".dll", ".exe", ".db", ".sqlite", ".sqlite3", ".lock")
DEFAULT_MAX_FILES = 500
DEFAULT_MAX_BYTES = 1_000_000

def _is_protected(rel_posix: str) -> bool:
    parts = PurePosixPath(rel_posix).parts
    if any(p in PROTECTED_TOP_DIRS for p in parts):
        return True
    name = PurePosixPath(rel_posix).name
    if name.startswith(".env") or name.lower().endswith(PROTECTED_SUFFIXES):
        return True
    return False

def _resolve_scope_root(repo_root: Path, scope_rel: str) -> tuple[Path, str | None]:
    root = repo_root.resolve()
    s = (scope_rel or ".").strip() or "."
    if s in {".", ""}:
        return root, None
    # reject absolute / traversal
    if "\x00" in s or "\\" in s or s.startswith("/"):
        return root, f"Invalid scope '{s}'"
    if ".." in PurePosixPath(s).parts:
        return root, f"Scope '{s}' traverses outside repository."
    scope = (root / s).resolve()
    if scope != root and not scope.is_relative_to(root):
        return root, f"Scope '{s}' escapes repository root."
    return scope, None

def _module_candidates(repo_root: Path, base_dir: Path, mod: str) -> list[Path]:
    parts = mod.split(".") if mod else []
    cands = []
    if parts:
        p = base_dir.joinpath(*parts)
        cands.append(p.with_suffix(".py"))
        cands.append(p / "__init__.py")
    return cands

def _resolve_import(repo_root: Path, scope_root: Path, cur_file: Path, module: str | None, level: int, alias_name: str | None) -> tuple[str | None, str | None]:
    """Return (rel_posix or None, reason). reason in None|unresolved|out_of_scope|protected."""
    root = repo_root.resolve()
    cur_dir = cur_file.parent
    # Determine base package for relative imports
    if level and level > 0:
        # level 1 = current package (dir of file, or dir of __init__'s parent)
        # Compute package dir: if file is __init__.py, package is its dir, else parent dir.
        if cur_file.name == "__init__.py":
            pkg_dir = cur_dir
        else:
            pkg_dir = cur_dir
        # level-1 stays, level-2 goes up one, etc.
        base = pkg_dir
        for _ in range(level - 1):
            base = base.parent
        if module:
            mod_path = base.joinpath(*module.split("."))
        else:
            mod_path = base
        # For `from . import foo` alias_name is the submodule
        if not module and alias_name:
            mod_path = base / alias_name
    else:
        if not module and not alias_name:
            return None, "unresolved"
        full = module or alias_name
        # absolute: try from repo root and from scope root? Prefer repo root.
        mod_path = root.joinpath(*full.split("."))
        # Also try relative to cur_dir for implicit local imports? No - absolute only.
    # Try mod_path.py and mod_path/__init__.py
    for cand in (mod_path.with_suffix(".py"), mod_path / "__init__.py"):
        try:
            r = cand.resolve()
        except Exception:
            continue
        if r.is_file():
            # scope check
            if not r.is_relative_to(scope_root):
                return None, "out_of_scope"
            rel = r.relative_to(root).as_posix()
            if _is_protected(rel):
                return None, "protected"
            return rel, None
    return None, "unresolved"

def _iter_py_files(scope_root: Path, repo_root: Path, max_files: int):
    files = sorted([p for p in scope_root.rglob("*.py") if p.is_file()], key=lambda p: p.relative_to(repo_root).as_posix())
    truncated = False
    excluded: list[dict[str, Any]] = []
    kept: list[Path] = []
    for p in files:
        rel = p.relative_to(repo_root).as_posix()
        if _is_protected(rel):
            excluded.append({"path": rel, "reason": "protected"})
            continue
        # skip symlinks
        if p.is_symlink():
            excluded.append({"path": rel, "reason": "symlink"})
            continue
        kept.append(p)
    if len(kept) > max_files:
        truncated = True
        kept = kept[:max_files]
    return kept, excluded, truncated, len(files)

def build_dependency_graph(repo_root: str | Path, scope_rel: str = ".", max_files: int = DEFAULT_MAX_FILES, max_bytes: int = DEFAULT_MAX_BYTES) -> dict[str, Any]:
    root = Path(repo_root).resolve()
    scope_root, scope_err = _resolve_scope_root(root, scope_rel)
    if scope_err:
        return {"ok": False, "error": scope_err, "nodes": [], "edges": {}, "unresolved_imports": [], "truncated": False, "complete": False, "scope": scope_rel}
    if not root.is_dir():
        return {"ok": False, "error": f"Repository root not found: {root}", "nodes": [], "edges": {}, "unresolved_imports": [], "truncated": False, "complete": False, "scope": scope_rel}
    files, excluded, truncated, scanned_total = _iter_py_files(scope_root, root, max_files)
    nodes: list[str] = []
    edges: dict[str, list[str]] = {}
    unresolved: list[dict[str, Any]] = []
    parse_errors: list[dict[str, Any]] = []
    truncated_files: list[str] = []
    if truncated:
        # files beyond limit are truncated - report deterministically
        all_sorted = sorted([p.relative_to(root).as_posix() for p in scope_root.rglob("*.py") if p.is_file() and not _is_protected(p.relative_to(root).as_posix())])
        truncated_files = all_sorted[max_files:]
    for p in files:
        rel = p.relative_to(root).as_posix()
        nodes.append(rel)
        edges[rel] = []
        try:
            size = p.stat().st_size
            if size > max_bytes:
                excluded.append({"path": rel, "reason": "exceeds_max_bytes"})
                parse_errors.append({"path": rel, "error": "exceeds_max_bytes"})
                continue
            text = p.read_text(encoding="utf-8", errors="surrogateescape")
            tree = ast.parse(text, filename=rel)
        except Exception as e:
            parse_errors.append({"path": rel, "error": f"{type(e).__name__}: {e}"})
            continue
        deps: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    target, reason = _resolve_import(root, scope_root, p, a.name, 0, None)
                    if target:
                        deps.add(target)
                    else:
                        unresolved.append({"from": rel, "import": a.name, "reason": reason, "line": getattr(node, "lineno", None)})
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                level = node.level or 0
                # from X import Y : X is module, Y may be submodule or name
                # Try X first, then X.Y for each alias if X resolution fails
                if mod or level:
                    if mod:
                        target, reason = _resolve_import(root, scope_root, p, mod, level, None)
                        if target:
                            deps.add(target)
                        else:
                            found_any = False
                            for a in node.names:
                                if a.name == "*":
                                    continue
                                t2, r2 = _resolve_import(root, scope_root, p, mod, level, a.name)
                                if t2:
                                    deps.add(t2)
                                    found_any = True
                            if not found_any:
                                unresolved.append({"from": rel, "import": ("."*level + mod), "reason": reason, "line": getattr(node, "lineno", None)})
                    else:
                        # from . import b  -> each alias is a submodule of current package
                        found_any = False
                        for a in node.names:
                            if a.name == "*":
                                continue
                            t2, r2 = _resolve_import(root, scope_root, p, None, level, a.name)
                            if t2:
                                deps.add(t2)
                                found_any = True
                        if not found_any:
                            unresolved.append({"from": rel, "import": "."*level, "reason": "unresolved", "line": getattr(node, "lineno", None)})
                else:
                    for a in node.names:
                        target, reason = _resolve_import(root, scope_root, p, a.name, 0, None)
                        if target:
                            deps.add(target)
                        else:
                            unresolved.append({"from": rel, "import": a.name, "reason": reason, "line": getattr(node, "lineno", None)})
        # remove self
        deps.discard(rel)
        edges[rel] = sorted(deps)
    nodes = sorted(nodes)
    # dedup unresolved deterministically
    seen = set()
    uniq_unresolved = []
    for u in sorted(unresolved, key=lambda x: (x["from"], x["import"], str(x.get("reason")))):
        k = (u["from"], u["import"], u.get("reason"))
        if k not in seen:
            seen.add(k)
            uniq_unresolved.append(u)
    complete = (not truncated) and (not parse_errors) and (not truncated_files)
    # If excluded due to max_bytes, not complete
    if any(e.get("reason") == "exceeds_max_bytes" for e in excluded):
        complete = False
    sccs = strongly_connected_components(nodes, edges)
    topo = topological_order(nodes, edges, sccs)
    return {
        "ok": True,
        "scope": scope_rel,
        "nodes": nodes,
        "edges": {k: edges[k] for k in sorted(edges)},
        "unresolved_imports": uniq_unresolved,
        "excluded": sorted(excluded, key=lambda x: x["path"]),
        "parse_errors": sorted(parse_errors, key=lambda x: x["path"]),
        "truncated": truncated,
        "truncated_files": sorted(truncated_files),
        "complete": complete,
        "sccs": sccs,
        "topological_order": topo,
        "cycles": [sorted(c) for c in sccs if len(c) > 1],
    }

def strongly_connected_components(nodes: list[str], edges: dict[str, list[str]]) -> list[list[str]]:
    # Tarjan deterministic (nodes sorted, neighbours sorted)
    index_counter = [0]
    stack: list[str] = []
    lowlink: dict[str, int] = {}
    index: dict[str, int] = {}
    on_stack: set[str] = set()
    result: list[list[str]] = []
    import sys
    sys.setrecursionlimit(max(10000, len(nodes)*2+100))
    def strongconnect(v: str):
        index[v] = index_counter[0]
        lowlink[v] = index_counter[0]
        index_counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(edges.get(v, [])):
            if w not in index:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], index[w])
        if lowlink[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                comp.append(w)
                if w == v:
                    break
            result.append(sorted(comp))
    for v in sorted(nodes):
        if v not in index:
            strongconnect(v)
    # Self-loop counts as cycle: check separately - handled by caller via edges
    # Add self-loop SCCs as cycles if node has self edge (already removed, so not needed)
    return sorted(result, key=lambda c: c[0] if c else "")

def topological_order(nodes: list[str], edges: dict[str, list[str]], sccs: list[list[str]] | None = None) -> list[str]:
    # Condense SCCs, Kahn deterministic. Returns order of SCC representatives flattened.
    # For acyclic components, this is a true topo order. For cyclic SCCs, SCC appears as block.
    if sccs is None:
        sccs = strongly_connected_components(nodes, edges)
    comp_of: dict[str, int] = {}
    for i, c in enumerate(sccs):
        for n in c:
            comp_of[n] = i
    # Build condensed DAG: edge comp_u -> comp_v if u depends on v? For topo, dependencies first.
    # We define order where dependencies come before dependents: edge dep -> dependent in condensed graph.
    from collections import defaultdict, deque
    indeg: dict[int, int] = {i: 0 for i in range(len(sccs))}
    adj: dict[int, set[int]] = defaultdict(set)
    for u in nodes:
        for v in edges.get(u, []):
            cu, cv = comp_of[u], comp_of[v]
            if cu != cv:
                # v must come before u, so edge cv -> cu
                if cu not in adj[cv]:
                    adj[cv].add(cu)
                    indeg[cu] += 1
    # Kahn with sorted queue
    avail = sorted([i for i, d in indeg.items() if d == 0], key=lambda i: sccs[i][0])
    order_comps: list[int] = []
    import heapq
    heap = [(sccs[i][0], i) for i in avail]
    heapq.heapify(heap)
    while heap:
        _, ci = heapq.heappop(heap)
        order_comps.append(ci)
        for nb in sorted(adj.get(ci, []), key=lambda x: sccs[x][0]):
            indeg[nb] -= 1
            if indeg[nb] == 0:
                heapq.heappush(heap, (sccs[nb][0], nb))
    out: list[str] = []
    for ci in order_comps:
        out.extend(sorted(sccs[ci]))
    # Any remaining (should not happen) append sorted
    if len(out) < len(nodes):
        remaining = sorted(set(nodes) - set(out))
        out.extend(remaining)
    return out

def detect_conflicting_edits(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # candidates: each has edits dict, origin, etc.
    owner: dict[str, list[int]] = {}
    for i, c in enumerate(candidates):
        edits = c.get("edits") or {}
        for path in edits:
            owner.setdefault(str(path), []).append(i)
    conflicts = []
    for path in sorted(owner):
        idxs = owner[path]
        if len(idxs) > 1:
            vals = set()
            for i in idxs:
                vals.add(str((candidates[i].get("edits") or {}).get(path)))
            conflicts.append({"path": path, "candidate_indices": idxs, "distinct_values": len(vals), "is_real_conflict": len(vals) > 1})
    return conflicts

def order_candidates_by_depgraph(candidates: list[dict[str, Any]], graph: dict[str, Any]) -> dict[str, Any]:
    topo = graph.get("topological_order") or []
    rank = {n: i for i, n in enumerate(topo)}
    # SCC map
    scc_of: dict[str, int] = {}
    for si, comp in enumerate(graph.get("sccs") or []):
        for n in comp:
            scc_of[n] = si
    def cand_key(idx_c):
        idx, c = idx_c
        edits = c.get("edits") or {}
        files = sorted(str(k) for k in edits.keys())
        # FIX #1: topological_order is the sole primary key. SCC index (name-sorted)
        # must NEVER override dependency order.
        r = min([rank.get(f, len(topo)+1000) for f in files], default=len(topo)+1000)
        return (r, idx)
    indexed = list(enumerate(candidates))
    ordered_idx = [i for i, _ in sorted(indexed, key=cand_key)]
    ordered = [candidates[i] for i in ordered_idx]
    return {"ok": True, "ordered_candidates": ordered, "ordered_indices": ordered_idx, "topological_order": topo, "conflicts": detect_conflicting_edits(candidates)}

def group_candidates_by_component(candidates: list[dict[str, Any]], graph: dict[str, Any]) -> dict[str, Any]:
    sccs = graph.get("sccs") or []
    scc_of: dict[str, int] = {}
    for si, comp in enumerate(sccs):
        for n in comp:
            scc_of[n] = si
    groups: dict[int, list[int]] = {}
    ungrouped: list[int] = []
    for i, c in enumerate(candidates):
        edits = c.get("edits") or {}
        files = [str(k) for k in edits.keys()]
        comp_ids = set(scc_of.get(f) for f in files if f in scc_of)
        # If candidate touches multiple SCCs, assign to first sorted comp
        if len(comp_ids) == 1:
            groups.setdefault(next(iter(comp_ids)), []).append(i)
        elif len(comp_ids) > 1:
            # multi-component candidate stays as its own group (do not merge SCCs silently)
            ungrouped.append(i)
        else:
            ungrouped.append(i)
    result_groups = []
    for si in sorted(groups):
        idxs = groups[si]
        combined, conflicts = _combine_group([candidates[i] for i in idxs])
        result_groups.append({"scc": sorted(sccs[si]), "candidate_indices": idxs, "combined_edits": combined, "conflicts": conflicts})
    for i in ungrouped:
        c = candidates[i]
        result_groups.append({"scc": None, "candidate_indices": [i], "combined_edits": dict(c.get("edits") or {}), "conflicts": []})
    return {"ok": True, "groups": result_groups, "conflicts": detect_conflicting_edits(candidates)}

def _combine_group(cands: list[dict[str, Any]]) -> tuple[dict[str, str], list[dict[str, Any]]]:
    # FIX #2: real conflict -> reject the WHOLE composite, no partial patch.
    conflicts = detect_conflicting_edits(cands)
    if any(c["is_real_conflict"] for c in conflicts):
        return {}, conflicts
    combined: dict[str, str] = {}
    for c in cands:
        for k, v in (c.get("edits") or {}).items():
            if str(k) not in combined:
                combined[str(k)] = str(v)
    return combined, conflicts

def combine_candidates(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    combined, conflicts = _combine_group(candidates)
    # Preserve provenance
    provenance = [{"index": i, "origin": c.get("origin"), "root_cause": c.get("root_cause"), "files": sorted(str(k) for k in (c.get("edits") or {}).keys())} for i, c in enumerate(candidates)]
    return {"ok": True, "combined_edits": combined, "conflicts": conflicts, "has_conflict": any(c["is_real_conflict"] for c in conflicts), "provenance": provenance}

def analyze_circular_imports(graph: dict[str, Any], failure_text: str | None = None, reported_files: list[str] | None = None) -> dict[str, Any]:
    cycles = [c for c in (graph.get("sccs") or []) if len(c) > 1]
    # Self-loops would be in edges but we removed self edges; check edges for self-loop not present
    diagnostics = []
    for c in cycles:
        evidence: list[str] = []
        related = False
        if reported_files:
            if any(f in c for f in reported_files):
                related = True
                evidence.append("reported_file_in_cycle")
        if failure_text:
            for f in c:
                # basename match in failure text
                if Path(f).name in failure_text or f in failure_text:
                    related = True
                    evidence.append(f"failure_mentions:{f}")
                    break
            if "circular import" in failure_text.lower() or "partially initialized" in failure_text.lower():
                # Only associate if a cycle file is also mentioned, otherwise not enough evidence
                if related:
                    evidence.append("failure_mentions_circular_import")
        diagnostics.append({"cycle": sorted(c), "is_cycle": True, "repairable": None, "related_to_failure": related, "evidence": evidence, "blocks_workflow": False, "note": "Cycle alone does not prove repairability; files in same SCC must be repaired together and verified, not assumed repairable."})
    return {"ok": True, "cycles": diagnostics, "has_cycle": len(diagnostics) > 0, "blocks_workflow": False}


def build_composite_candidate(candidates: list[dict[str, Any]], graph: dict[str, Any] | None, *, evidence_multi_file_related: bool = False) -> dict[str, Any]:
    """FIX #3/#4: only combine when there is evidence candidates are related multi-file fixes.
    Evidence = same SCC, or dependency edge between edited files, or explicit caller evidence flag.
    Without evidence, alternatives / unrelated files are NOT combined. Provenance always preserved.
    """
    provenance = [{"index": i, "origin": c.get("origin"), "root_cause": c.get("root_cause"), "files": sorted(str(k) for k in (c.get("edits") or {}).keys())} for i, c in enumerate(candidates)]
    if len(candidates) <= 1:
        return {"ok": True, "combined": False, "reason": "single_candidate", "combined_edits": {}, "conflicts": [], "provenance": provenance}
    conflicts = detect_conflicting_edits(candidates)
    if any(c["is_real_conflict"] for c in conflicts):
        return {"ok": False, "combined": False, "reason": "real_conflict_rejects_composite", "combined_edits": {}, "conflicts": conflicts, "provenance": provenance}
    if graph is None:
        return {"ok": False, "combined": False, "reason": "no_graph_no_evidence", "combined_edits": {}, "conflicts": conflicts, "provenance": provenance}
    # Relatedness check
    files_all: list[str] = []
    for c in candidates:
        files_all.extend(str(k) for k in (c.get("edits") or {}).keys())
    files_all = sorted(set(files_all))
    sccs = graph.get("sccs") or []
    same_scc = any(set(files_all) <= set(comp) for comp in sccs if len(comp) > 1)
    edges = graph.get("edges") or {}
    # dependency edge between any two edited files (either direction)
    connected = False
    for a in files_all:
        for b in files_all:
            if a != b and (b in edges.get(a, []) or a in edges.get(b, [])):
                connected = True
    if not (same_scc or connected or evidence_multi_file_related):
        return {"ok": False, "combined": False, "reason": "no_evidence_files_unrelated", "combined_edits": {}, "conflicts": conflicts, "provenance": provenance}
    combined, _ = _combine_group(candidates)
    return {"ok": True, "combined": True, "reason": "related_multi_file", "combined_edits": combined, "conflicts": conflicts, "provenance": provenance}

def prepare_candidates_for_verification(candidates: list[dict[str, Any]], graph: dict[str, Any] | None, *, scope_rel: str = ".") -> dict[str, Any]:
    """FIX #6 + integration helper used by BOTH workflow points.
    If graph is None / not ok / incomplete -> FALLBACK to original candidates, never fake PASS/BLOCKED.
    Returns ordered candidates, optional composite (only with evidence), conflicts, cycle diagnostics, evidence.
    Caller MUST still send result to verify_and_refine_in_isolated_workspace(); this function never verifies.
    """
    provenance = [{"index": i, "origin": c.get("origin"), "root_cause": c.get("root_cause"), "files": sorted(str(k) for k in (c.get("edits") or {}).keys())} for i, c in enumerate(candidates)]
    if graph is None or not graph.get("ok"):
        return {"ok": True, "status": "FALLBACK_NO_GRAPH", "ordered_candidates": list(candidates), "ordered_indices": list(range(len(candidates))), "composite": {"ok": False, "combined": False, "reason": "graph_unavailable", "combined_edits": {}, "conflicts": [], "provenance": provenance}, "conflicts": detect_conflicting_edits(candidates), "cycles": [], "graph_summary": {"ok": False, "complete": False, "error": (graph or {}).get("error", "graph_unavailable")}, "provenance": provenance}
    if not graph.get("complete"):
        # Incomplete graph: still order by what we have, but mark fallback + do NOT claim complete. Ordering uses available topo.
        ordered = order_candidates_by_depgraph(candidates, graph)
        return {"ok": True, "status": "FALLBACK_INCOMPLETE_GRAPH", "ordered_candidates": ordered["ordered_candidates"], "ordered_indices": ordered["ordered_indices"], "composite": {"ok": False, "combined": False, "reason": "graph_incomplete", "combined_edits": {}, "conflicts": ordered["conflicts"], "provenance": provenance}, "conflicts": ordered["conflicts"], "cycles": analyze_circular_imports(graph).get("cycles", []), "graph_summary": {"ok": True, "complete": False, "truncated": graph.get("truncated"), "unresolved": graph.get("unresolved_imports", []), "parse_errors": graph.get("parse_errors", [])}, "provenance": provenance}
    ordered = order_candidates_by_depgraph(candidates, graph)
    # Grouping: only same-SCC group gets a composite attempt
    grouped = group_candidates_by_component(candidates, graph)
    composite = {"ok": False, "combined": False, "reason": "no_related_group", "combined_edits": {}, "conflicts": [], "provenance": provenance}
    for gr in grouped.get("groups", []):
        if gr.get("scc") is not None and len(gr.get("candidate_indices", [])) > 1:
            idxs = gr["candidate_indices"]
            comp = build_composite_candidate([candidates[i] for i in idxs], graph)
            if comp.get("combined"):
                composite = comp
                break
    return {"ok": True, "status": "DEPGRAPH_OK", "ordered_candidates": ordered["ordered_candidates"], "ordered_indices": ordered["ordered_indices"], "composite": composite, "conflicts": ordered["conflicts"], "cycles": analyze_circular_imports(graph).get("cycles", []), "graph_summary": {"ok": True, "complete": True, "nodes": graph.get("nodes", []), "topological_order": graph.get("topological_order", []), "cycles": graph.get("cycles", [])}, "provenance": provenance}

# Alias required by some callers
detect_circular_import_blocker = analyze_circular_imports
