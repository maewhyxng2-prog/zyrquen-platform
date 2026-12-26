"""Canonical Real Python Repair Task builder, deduplication, and leakage-proof
train/validation/unseen splitter.
"""

from __future__ import annotations

import ast
import hashlib
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

DEFAULT_LOCKED_HELDOUT: Set[str] = {"attrs", "pluggy", "jinja", "jinja2", "flask"}
HUNK_HEADER_RE = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@(.*)$", re.MULTILINE)


def _sha256_str(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_patch_text(diff_text: str) -> str:
    """Normalize unified diff to focus on actual changed lines (ignores index/line offsets)."""
    lines: List[str] = []
    for raw in diff_text.splitlines():
        if raw.startswith(("diff --git ", "index ", "--- ", "+++ ", "@@ ")):
            continue
        if raw.startswith(("+", "-")):
            lines.append(raw.rstrip())
    return "\n".join(lines).strip()


def extract_target_functions(source_text: str, diff_text: str) -> List[str]:
    """Identify enclosing Python function/class names touched by a unified diff via AST."""
    touched_lines: Set[int] = set()
    for m in HUNK_HEADER_RE.finditer(diff_text):
        start_old = int(m.group(1))
        count_old = int(m.group(2) or "1")
        for ln in range(start_old, start_old + max(1, count_old)):
            touched_lines.add(ln)

    found: Set[str] = set()
    if source_text and touched_lines:
        try:
            tree = ast.parse(source_text)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    end_ln = getattr(node, "end_lineno", node.lineno)
                    if any(node.lineno <= ln <= end_ln for ln in touched_lines):
                        found.add(node.name)
        except SyntaxError:
            pass

    if not found:
        # Fallback: inspect hunk headers and +/- def/class lines
        for line in diff_text.splitlines():
            m_ctx = re.search(r"@@[^@]*@@\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", line)
            if m_ctx:
                found.add(m_ctx.group(1))
            if line.startswith(("+", "-")) and not line.startswith(("+++", "---")):
                m_def = re.match(r"^[+-]\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", line)
                if m_def:
                    found.add(m_def.group(1))

    return sorted(found) if found else ["<module>"]


def build_repair_task(
    *,
    repo: str,
    commit_sha: str,
    parent_sha: str,
    date: str,
    subject: str,
    source_path: str,
    original_code: str,
    repair_code: str,
    unified_diff: str,
    search_replace: str,
    roundtrip_ok: bool,
    fix_in_comment: bool,
    expected_behavior: Dict[str, Any],
    regression_tests: Dict[str, Any],
    sandbox_evidence: Dict[str, Any],
    mutation_spec: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Construct a complete, verifiable Real Python Repair Task record."""
    target_funcs = extract_target_functions(original_code, unified_diff)
    primary_fn = target_funcs[0]
    norm_patch = normalize_patch_text(unified_diff)
    patch_sha = _sha256_str(norm_patch or unified_diff)
    orig_sha = _sha256_str(original_code)
    rep_sha = _sha256_str(repair_code)
    mutation_tag = _sha256_str(str(mutation_spec or "real_bug_commit"))[:16]
    dedup_key = _sha256_str(f"{repo.lower()}|{commit_sha}|{primary_fn}|{mutation_tag}|{patch_sha}")
    content_sha = _sha256_str(f"{orig_sha}|{rep_sha}|{patch_sha}")
    task_id = f"zyrq_task_{commit_sha[:8]}_{content_sha[:10]}"

    return {
        "task_id": task_id,
        "provenance": {
            "repo": repo,
            "commit_sha": commit_sha,
            "parent_sha": parent_sha,
            "date": date,
            "subject": subject,
            "source_path": source_path,
            "source_mode": "real_git_commit" if not mutation_spec else "mutation_based",
        },
        "target_function": primary_fn,
        "target_functions": target_funcs,
        "original_code": original_code,
        "bug_or_mutation": {
            "kind": "real_bug_fix" if not mutation_spec else "mutation",
            "unified_diff": unified_diff,
            "search_replace": search_replace,
            "mutation_spec": mutation_spec,
        },
        "expected_behavior": expected_behavior,
        "repair_code": {
            "fixed_source": repair_code,
            "search_replace": search_replace,
            "roundtrip_ok": bool(roundtrip_ok),
        },
        "regression_tests": regression_tests,
        "sandbox_evidence": sandbox_evidence,
        "quality": {
            "fix_in_comment": bool(fix_in_comment),
            "roundtrip_ok": bool(roundtrip_ok),
        },
        "hashes": {
            "original_sha256": orig_sha,
            "repair_sha256": rep_sha,
            "patch_sha256": patch_sha,
            "dedup_key": dedup_key,
            "content_sha256": content_sha,
        },
    }


def deduplicate_tasks(tasks: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Deduplicate by (repo, commit, target_function, mutation/patch, SHA-256)."""
    seen_dedup: Set[str] = set()
    seen_content: Set[str] = set()
    seen_patch: Set[str] = set()
    unique: List[Dict[str, Any]] = []
    dropped_dedup = 0
    dropped_content = 0
    dropped_patch = 0

    for task in tasks:
        hashes = task.get("hashes") or {}
        dk = str(hashes.get("dedup_key") or "")
        ck = str(hashes.get("content_sha256") or "")
        pk = str(hashes.get("patch_sha256") or "")
        if dk and dk in seen_dedup:
            dropped_dedup += 1
            continue
        if ck and ck in seen_content:
            dropped_content += 1
            continue
        if pk and pk in seen_patch:
            dropped_patch += 1
            continue
        if dk:
            seen_dedup.add(dk)
        if ck:
            seen_content.add(ck)
        if pk:
            seen_patch.add(pk)
        unique.append(task)

    return unique, {
        "input_count": len(tasks),
        "unique_count": len(unique),
        "dropped_dedup_key": dropped_dedup,
        "dropped_content_sha256": dropped_content,
        "dropped_patch_sha256": dropped_patch,
    }


def _bucket_for_key(key: str) -> str:
    h = int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16) % 100
    if h < 70:
        return "train"
    if h < 85:
        return "validation"
    return "unseen"


def split_tasks_no_leakage(
    tasks: Sequence[Dict[str, Any]],
    *,
    locked_heldout: Optional[Set[str]] = None,
) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Any]]:
    """Split into train / validation / unseen with hard leakage checks."""
    locked = {r.lower() for r in (locked_heldout if locked_heldout is not None else DEFAULT_LOCKED_HELDOUT)}
    repos = sorted({str((t.get("provenance") or {}).get("repo", "")).lower() for t in tasks if (t.get("provenance") or {}).get("repo")})
    split_scope = "group_by_repo" if len(repos) >= 3 else "group_by_function_not_repo"

    splits: Dict[str, List[Dict[str, Any]]] = {"train": [], "validation": [], "unseen": []}
    excluded_comment_leak = 0

    for task in tasks:
        if (task.get("quality") or {}).get("fix_in_comment"):
            excluded_comment_leak += 1
            continue
        prov = task.get("provenance") or {}
        repo = str(prov.get("repo", "")).lower()
        src_path = str(prov.get("source_path", ""))
        fn = str(task.get("target_function", "<module>"))

        if repo in locked:
            target = "unseen"
        elif split_scope == "group_by_repo":
            target = _bucket_for_key(f"repo:{repo}")
        else:
            target = _bucket_for_key(f"fn:{repo}|{src_path}|{fn}")
        splits[target].append(task)

    # Assert zero patch_sha256 & content_sha256 overlap across splits
    split_names = ("train", "validation", "unseen")
    patch_sets = {
        s: {str((t.get("hashes") or {}).get("patch_sha256", "")) for t in splits[s] if (t.get("hashes") or {}).get("patch_sha256")}
        for s in split_names
    }
    group_sets = {
        s: {
            f"{(t.get('provenance') or {}).get('repo', '').lower()}|{(t.get('provenance') or {}).get('source_path', '')}|{t.get('target_function', '')}"
            for t in splits[s]
        }
        for s in split_names
    }
    leak_report = {
        "split_scope": split_scope,
        "distinct_repos": repos,
        "excluded_fix_in_comment": excluded_comment_leak,
        "counts": {s: len(splits[s]) for s in split_names},
        "patch_overlap": {
            "train_validation": len(patch_sets["train"] & patch_sets["validation"]),
            "train_unseen": len(patch_sets["train"] & patch_sets["unseen"]),
            "validation_unseen": len(patch_sets["validation"] & patch_sets["unseen"]),
        },
        "group_overlap": {
            "train_validation": len(group_sets["train"] & group_sets["validation"]),
            "train_unseen": len(group_sets["train"] & group_sets["unseen"]),
            "validation_unseen": len(group_sets["validation"] & group_sets["unseen"]),
        },
        "locked_heldout_applied": sorted(locked),
    }
    if any(v > 0 for v in leak_report["patch_overlap"].values()) or any(v > 0 for v in leak_report["group_overlap"].values()):
        raise RuntimeError(f"Data leakage detected during split: {leak_report}")
    return splits, leak_report
