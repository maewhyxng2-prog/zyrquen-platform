#!/usr/bin/env python3
"""ZYRQUEN Repair Miner v7 (read-only, fail-closed, no auto pip install).

Upgrades over v6 (`v6_real_repair_mining.py`) addressing findings from
Appendices I-O of `evidence_update_20261224.md`:
  1. Preflight check verifies target Python interpreter + pytest BEFORE scanning.
  2. Never treats `No module named pytest`, rc 2-5, or empty JUnit XML as fail-before.
  3. Explicit `failure_kind` (assertion / new_symbol / runtime_error / env_error /
     collection_error / timeout / unknown) — never defaults silently to "assert".
  4. Explicit `change_kind` (likely_bug_fix / likely_feature / refactor_or_docs /
     ambiguous) separating real bug repairs from feature additions.
  5. Strict `VERIFIED_REPAIR` vs `FAIL_TO_PASS_UNCLASSIFIED` vs `ENVIRONMENT_BLOCKED`
     vs `FLAKY_TIMEOUT` vs `FAILED` vs `UNVERIFIED`.
  6. Byte-exact `SEARCH/REPLACE` patch generation with roundtrip verification and
     `fix_in_comment` leakage flag.
  7. Repo-level contamination & locked-heldout tagging (`flask`, `click`, `requests`
     default training overlap check).
  8. Safe read-only `git archive` extraction (no repo mutation, no worktree mess),
     optional `--resume`, and `--require-tests` so commits without test files do not
     exhaust `--limit`.
  9. Honest provenance: always labels `execution_mode: "host_executed_unsandboxed"`
     and `auto_dep_install: false`.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import difflib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

SCHEMA_VERSION = "zyrquen.repair_miner.v7"
EXECUTION_MODE = "host_executed_unsandboxed"

DEFAULT_TRAIN_REPOS: Set[str] = {"flask", "click", "requests"}
DEFAULT_LOCKED_HELDOUT: Set[str] = {"attrs", "pluggy", "jinja", "jinja2", "flask"}

FIX_SUBJECT_RE = re.compile(
    r"\b(fix(?:e[sd]|ing)?|bug(?:fix)?|repair(?:e[sd])?|resolve[sd]?|regression|"
    r"crash(?:e[sd]|ing)?|error|broken|wrong|incorrect|invalid|prevent|avoid|"
    r"off[- ]by[- ]one|race(?: condition)?|deadlock|hang(?:s|ing)?|memory leak)\b",
    re.IGNORECASE,
)
FEATURE_SUBJECT_RE = re.compile(
    r"^\s*(feat(?:ure)?(?:\([^)]*\))?:|add(?:ed|s|ing)?\b|implement(?:ed|s)?\b|"
    r"introduce[sd]?\b|support\b|new\b)",
    re.IGNORECASE,
)
NON_REPAIR_SUBJECT_RE = re.compile(
    r"^\s*(docs?(?:\([^)]*\))?:|style(?:\([^)]*\))?:|chore(?:\([^)]*\))?:|"
    r"refactor(?:\([^)]*\))?:|tests?(?:\([^)]*\))?:|ci(?:\([^)]*\))?:|"
    r"build(?:\([^)]*\))?:|release\b|bump\b|typo[s]?\b|cleanup\b)",
    re.IGNORECASE,
)
TEST_FILE_RE = re.compile(
    r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$)"
)
RUNNABLE_TEST_RE = re.compile(
    r"(^|/)(test_[^/]*|[^/]*_test)\.py$"
)
MISSING_MODULE_RE = re.compile(r"No module named ['\"]?([A-Za-z_][A-Za-z0-9_.]*)['\"]?")
ASSERTION_RE = re.compile(
    r"\bAssertionError\b|^E\s+assert\b|\bassert\s+.+\s*==|\bassert\s+False\b|\bassert\s+None\b",
    re.MULTILINE,
)
NEW_SYMBOL_ERR_RE = re.compile(
    r"cannot import name ['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?|"
    r"has no attribute ['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?|"
    r"name ['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]? is not defined",
    re.IGNORECASE,
)
RUNTIME_EXC_RE = re.compile(
    r"\b(ValueError|TypeError|KeyError|IndexError|RuntimeError|ZeroDivisionError|"
    r"LookupError|OSError|FileNotFoundError|OverflowError|RecursionError|"
    r"StopIteration|NotImplementedError|AttributeError|NameError|UnboundLocalError|"
    r"UnicodeDecodeError|UnicodeEncodeError|JSONDecodeError)\b"
)
DEF_CLASS_RE = re.compile(r"^[+-]\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
ADDED_DEF_CLASS_RE = re.compile(r"^\+\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
REMOVED_DEF_CLASS_RE = re.compile(r"^-\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")

SEARCH_MARKER = "<<<<<<< SEARCH"
DIVIDER_MARKER = "======="
REPLACE_MARKER = ">>>>>>> REPLACE"


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def is_test_path(rel: str) -> bool:
    return bool(TEST_FILE_RE.search(rel))


def is_runnable_test_path(rel: str) -> bool:
    return bool(RUNNABLE_TEST_RE.search(rel)) and "conftest" not in Path(rel).name


def run_cmd(
    cmd: Sequence[str],
    *,
    cwd: Optional[Path] = None,
    timeout: int = 60,
    env: Optional[Dict[str, str]] = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(cmd),
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        env=env,
    )


def git_show_bytes(repo: Path, ref: str, rel_path: str) -> Optional[bytes]:
    res = subprocess.run(
        ["git", "-C", str(repo), "show", f"{ref}:{rel_path}"],
        capture_output=True,
    )
    return res.stdout if res.returncode == 0 else None


def safe_extract_tar(raw_tar: bytes, dest: Path) -> None:
    """Safely extract git archive tarball across Python 3.11 and 3.12+."""
    dest_resolved = dest.resolve()
    with tarfile.open(fileobj=io.BytesIO(raw_tar)) as tf:
        if sys.version_info >= (3, 12):
            tf.extractall(dest_resolved, filter="data")
            return
        for member in tf.getmembers():
            if member.issym() or member.islnk():
                raise ValueError(f"Refusing symlink/hardlink in archive: {member.name}")
            target = (dest_resolved / member.name).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise ValueError(f"Refusing path traversal in archive: {member.name}")
        tf.extractall(dest_resolved)


def extract_commit_tree(repo: Path, ref: str, dest: Path) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(repo), "archive", ref],
        capture_output=True,
    )
    if proc.returncode != 0:
        return False
    try:
        safe_extract_tar(proc.stdout, dest)
    except Exception:
        return False
    return True


def preflight_python(
    python_bin: str,
    runner: str = "pytest",
    required_modules: Sequence[str] = (),
    timeout: int = 20,
) -> Dict[str, Any]:
    """Check Python executable and required test runner modules BEFORE mining."""
    resolved = shutil.which(python_bin) or (python_bin if Path(python_bin).exists() else None)
    if not resolved:
        return {
            "ok": False,
            "status": "ENVIRONMENT_BLOCKED",
            "reason": f"python_not_found:{python_bin}",
            "python_executable": python_bin,
            "python_version": None,
            "pytest_version": None,
            "missing_modules": [],
            "auto_dep_install": False,
        }

    mods_to_check = list(dict.fromkeys(required_modules))
    if runner == "pytest" and "pytest" not in mods_to_check:
        mods_to_check.insert(0, "pytest")

    probe_code = (
        "import importlib, json, sys\n"
        f"mods = {json.dumps(mods_to_check)}\n"
        "missing = []\n"
        "versions = {}\n"
        "for m in mods:\n"
        "    try:\n"
        "        mod = importlib.import_module(m)\n"
        "        versions[m] = getattr(mod, '__version__', 'installed')\n"
        "    except Exception:\n"
        "        missing.append(m)\n"
        "pytest_ver = versions.get('pytest')\n"
        "if pytest_ver is None:\n"
        "    try:\n"
        "        import pytest\n"
        "        pytest_ver = getattr(pytest, '__version__', 'installed')\n"
        "    except Exception:\n"
        "        pytest_ver = None\n"
        "print(json.dumps({\n"
        "    'executable': sys.executable,\n"
        "    'python_version': sys.version.split()[0],\n"
        "    'pytest_version': pytest_ver,\n"
        "    'missing_modules': missing,\n"
        "    'versions': versions,\n"
        "}))\n"
    )
    try:
        proc = run_cmd([resolved, "-c", probe_code], timeout=timeout)
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "status": "ENVIRONMENT_BLOCKED",
            "reason": "preflight_timeout",
            "python_executable": resolved,
            "python_version": None,
            "pytest_version": None,
            "missing_modules": mods_to_check,
            "auto_dep_install": False,
        }

    if proc.returncode != 0:
        return {
            "ok": False,
            "status": "ENVIRONMENT_BLOCKED",
            "reason": f"preflight_failed_rc_{proc.returncode}",
            "python_executable": resolved,
            "python_version": None,
            "pytest_version": None,
            "missing_modules": mods_to_check,
            "stderr_tail": (proc.stderr or proc.stdout)[-800:],
            "auto_dep_install": False,
        }

    try:
        info = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:
        return {
            "ok": False,
            "status": "ENVIRONMENT_BLOCKED",
            "reason": "preflight_invalid_output",
            "python_executable": resolved,
            "python_version": None,
            "pytest_version": None,
            "missing_modules": mods_to_check,
            "stdout_tail": proc.stdout[-800:],
            "auto_dep_install": False,
        }

    missing = info.get("missing_modules", [])
    if missing:
        return {
            "ok": False,
            "status": "ENVIRONMENT_BLOCKED",
            "reason": f"missing_modules:{','.join(missing)}",
            "python_executable": info.get("executable", resolved),
            "python_version": info.get("python_version"),
            "pytest_version": info.get("pytest_version"),
            "missing_modules": missing,
            "versions": info.get("versions", {}),
            "auto_dep_install": False,
        }

    return {
        "ok": True,
        "status": "READY",
        "reason": "preflight_ok",
        "python_executable": info.get("executable", resolved),
        "python_version": info.get("python_version"),
        "pytest_version": info.get("pytest_version"),
        "missing_modules": [],
        "versions": info.get("versions", {}),
        "auto_dep_install": False,
    }


def extract_diff_symbol_info(diff_text: str, src_files: Sequence[str], added_src: Sequence[str]) -> Dict[str, Set[str]]:
    """Separate truly newly introduced symbols from symbols modified in place."""
    added_defs: Set[str] = set()
    removed_defs: Set[str] = set()
    all_defs: Set[str] = set()

    for line in diff_text.splitlines():
        if line.startswith(("+++", "---")):
            continue
        ma = ADDED_DEF_CLASS_RE.match(line)
        if ma:
            added_defs.add(ma.group(1))
            all_defs.add(ma.group(1))
        mr = REMOVED_DEF_CLASS_RE.match(line)
        if mr:
            removed_defs.add(mr.group(1))
            all_defs.add(mr.group(1))

    new_symbols = added_defs - removed_defs
    file_stems = {Path(f).stem for f in src_files if Path(f).stem and Path(f).stem != "__init__"}
    added_file_stems = {Path(f).stem for f in added_src if Path(f).stem and Path(f).stem != "__init__"}
    return {
        "all_symbols": {s for s in (all_defs | file_stems) if len(s) >= 3},
        "new_symbols": {s for s in (new_symbols | added_file_stems) if len(s) >= 3},
        "added_file_stems": added_file_stems,
    }


def parse_junit_xml(xml_path: Path) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, str]]:
    """Parse JUnit XML into (status_by_id, message_by_id, error_type_by_id)."""
    statuses: Dict[str, str] = {}
    messages: Dict[str, str] = {}
    error_types: Dict[str, str] = {}
    if not xml_path.exists():
        return statuses, messages, error_types
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError:
        return statuses, messages, error_types

    for tc in root.iter("testcase"):
        cls = tc.get("classname") or ""
        name = tc.get("name") or ""
        tid = f"{cls}::{name}" if cls else name
        failure = tc.find("failure")
        error = tc.find("error")
        skipped = tc.find("skipped")
        node = failure if failure is not None else error
        if node is not None:
            statuses[tid] = "FAIL"
            etype = node.get("type") or ("failure" if failure is not None else "error")
            msg = ((node.get("message") or "") + "\n" + (node.text or "")).strip()
            messages[tid] = msg
            error_types[tid] = etype
        elif skipped is not None:
            statuses[tid] = "SKIP"
        else:
            statuses[tid] = "PASS"
    return statuses, messages, error_types


def classify_failure_text(
    text: str,
    exc_type_hint: str,
    *,
    new_symbols: Set[str],
    added_file_stems: Set[str],
    repo_top_pkgs: Set[str],
) -> Tuple[str, Optional[str]]:
    """Classify a single test failure accurately — NEVER defaults to 'assertion'."""
    combined = f"{exc_type_hint}\n{text}"

    # 1. Interpreter / missing runner or external env dependency
    missing_mods = MISSING_MODULE_RE.findall(combined)
    for mod in missing_mods:
        top = mod.split(".")[0]
        if top == "pytest":
            return "env_error", f"missing_runner:{mod}"
        if top in added_file_stems or mod in added_file_stems:
            return "new_symbol", f"added_module:{mod}"
        if top not in repo_top_pkgs:
            return "env_error", f"missing_module:{mod}"

    # 2. Missing newly added symbol (common in feature commits masquerading as fixes)
    for m in NEW_SYMBOL_ERR_RE.finditer(combined):
        sym = m.group(1) or m.group(2) or m.group(3)
        if sym and sym in new_symbols:
            return "new_symbol", f"missing_new_symbol:{sym}"
    if "cannot import name" in combined.lower():
        return "new_symbol", "cannot_import_name"

    # 3. Real assertion failure
    if "AssertionError" in exc_type_hint or ASSERTION_RE.search(combined):
        return "assertion", None

    # 4. Known runtime exception (non-new-symbol)
    m_exc = RUNTIME_EXC_RE.search(combined)
    if m_exc:
        return "runtime_error", m_exc.group(1)

    return "unknown", None


def evaluate_test_outcome(
    raw_result: Dict[str, Any],
    *,
    new_symbols: Set[str],
    added_file_stems: Set[str],
    repo_top_pkgs: Set[str],
) -> Dict[str, Any]:
    """Turn a raw runner result into a structured verdict with real failure kinds."""
    if raw_result.get("timeout"):
        return {
            "outcome": "TIMEOUT",
            "failure_kinds": ["timeout"],
            "details": ["execution_timeout"],
            "failing_ids": ["<timeout>"],
            "passing_count": 0,
            "failing_count": 0,
        }

    rc = int(raw_result.get("rc", -1))
    results: Dict[str, str] = raw_result.get("results", {})
    msgs: Dict[str, str] = raw_result.get("msgs", {})
    etypes: Dict[str, str] = raw_result.get("error_types", {})
    log_text = str(raw_result.get("log", ""))

    # Interpreter missing pytest/runner even if rc == 1
    if MISSING_MODULE_RE.search(log_text):
        bad_mods = [
            m for m in MISSING_MODULE_RE.findall(log_text)
            if m.split(".")[0] not in added_file_stems and m.split(".")[0] not in repo_top_pkgs
        ]
        if bad_mods and not results:
            return {
                "outcome": "ENV_BLOCKED",
                "failure_kinds": ["env_error"],
                "details": [f"missing_module:{m}" for m in sorted(set(bad_mods))],
                "failing_ids": [],
                "passing_count": 0,
                "failing_count": 0,
            }

    passing_ids = [k for k, v in results.items() if v == "PASS"]
    failing_ids = [k for k, v in results.items() if v == "FAIL"]

    # Pytest exit codes 2=interrupted/collection error, 3=internal, 4=usage, 5=no tests collected
    if rc in (2, 3, 4, 5) and not failing_ids:
        kind = "collection_error" if rc == 2 else "env_error"
        return {
            "outcome": "ENV_BLOCKED",
            "failure_kinds": [kind],
            "details": [f"pytest_exit_{rc}"],
            "failing_ids": [],
            "passing_count": len(passing_ids),
            "failing_count": 0,
        }

    if rc == 0 and not failing_ids:
        if not passing_ids:
            return {
                "outcome": "ENV_BLOCKED",
                "failure_kinds": ["env_error"],
                "details": ["no_passing_tests_recorded"],
                "failing_ids": [],
                "passing_count": 0,
                "failing_count": 0,
            }
        return {
            "outcome": "PASS",
            "failure_kinds": [],
            "details": [],
            "failing_ids": [],
            "passing_count": len(passing_ids),
            "failing_count": 0,
        }

    if not failing_ids:
        # rc != 0 with ZERO JUnit testcase failures -> DO NOT pretend it was a fail-before!
        kind, detail = classify_failure_text(
            log_text,
            "",
            new_symbols=new_symbols,
            added_file_stems=added_file_stems,
            repo_top_pkgs=repo_top_pkgs,
        )
        if kind == "new_symbol":
            return {
                "outcome": "FAIL_NEW_SYMBOL",
                "failure_kinds": ["new_symbol"],
                "details": [detail] if detail else [],
                "failing_ids": ["<collection>"],
                "passing_count": len(passing_ids),
                "failing_count": 1,
            }
        if kind == "env_error":
            return {
                "outcome": "ENV_BLOCKED",
                "failure_kinds": ["env_error"],
                "details": [detail] if detail else [],
                "failing_ids": [],
                "passing_count": len(passing_ids),
                "failing_count": 0,
            }
        return {
            "outcome": "ENV_BLOCKED",
            "failure_kinds": ["collection_error"],
            "details": [detail or f"nonzero_exit_{rc}_no_junit_failures"],
            "failing_ids": [],
            "passing_count": len(passing_ids),
            "failing_count": 0,
        }

    kinds: Set[str] = set()
    details: Set[str] = set()
    for tid in failing_ids:
        k, d = classify_failure_text(
            msgs.get(tid, ""),
            etypes.get(tid, ""),
            new_symbols=new_symbols,
            added_file_stems=added_file_stems,
            repo_top_pkgs=repo_top_pkgs,
        )
        kinds.add(k)
        if d:
            details.add(d)

    if kinds == {"env_error"}:
        outcome = "ENV_BLOCKED"
    elif kinds == {"new_symbol"}:
        outcome = "FAIL_NEW_SYMBOL"
    else:
        outcome = "TEST_FAIL"

    return {
        "outcome": outcome,
        "failure_kinds": sorted(kinds),
        "details": sorted(details),
        "failing_ids": failing_ids[:30],
        "passing_count": len(passing_ids),
        "failing_count": len(failing_ids),
    }


def classify_change_kind(
    subject: str,
    added_src: Sequence[str],
    modified_src: Sequence[str],
    before_failure_kinds: Sequence[str],
) -> str:
    subj = subject.strip()
    has_fix = bool(FIX_SUBJECT_RE.search(subj))
    has_feat = bool(FEATURE_SUBJECT_RE.search(subj))
    has_non_repair = bool(NON_REPAIR_SUBJECT_RE.search(subj))

    if added_src and not modified_src:
        return "likely_feature"
    if "new_symbol" in before_failure_kinds and not has_fix:
        return "likely_feature"
    if has_feat and not has_fix:
        return "likely_feature"
    if has_non_repair and not has_fix:
        return "refactor_or_docs"
    if has_fix and not has_feat:
        return "likely_bug_fix"
    if has_fix and has_feat:
        return "ambiguous"
    return "ambiguous"


def build_search_replace_blocks(before_text: str, after_text: str, max_context: int = 5) -> List[Dict[str, str]]:
    """Build minimal uniquely anchored SEARCH/REPLACE blocks."""
    before_lines = before_text.splitlines(keepends=True)
    after_lines = after_text.splitlines(keepends=True)
    sm = difflib.SequenceMatcher(a=before_lines, b=after_lines, autojunk=False)
    blocks: List[Dict[str, str]] = []

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        ctx = 0
        search = ""
        replace = ""
        while ctx <= max_context:
            s_i1 = max(0, i1 - ctx)
            s_i2 = min(len(before_lines), i2 + ctx)
            s_j1 = max(0, j1 - ctx)
            s_j2 = min(len(after_lines), j2 + ctx)
            search = "".join(before_lines[s_i1:s_i2])
            replace = "".join(after_lines[s_j1:s_j2])
            if search and before_text.count(search) == 1:
                break
            if s_i1 == 0 and s_i2 == len(before_lines):
                break
            ctx += 1
        blocks.append({
            "search": search,
            "replace": replace,
            "context_lines": str(ctx),
        })
    return blocks


def format_search_replace(blocks: Sequence[Dict[str, str]]) -> str:
    parts: List[str] = []
    for b in blocks:
        search = b["search"]
        replace = b["replace"]
        if search and not search.endswith("\n"):
            search += "\n"
        if replace and not replace.endswith("\n"):
            replace += "\n"
        parts.append(f"{SEARCH_MARKER}\n{search}{DIVIDER_MARKER}\n{replace}{REPLACE_MARKER}")
    return "\n\n".join(parts)


def apply_search_replace_blocks(before_text: str, blocks: Sequence[Dict[str, str]]) -> Tuple[str, bool]:
    text = before_text
    for b in blocks:
        search = b["search"]
        replace = b["replace"]
        if not search or text.count(search) != 1:
            return text, False
        text = text.replace(search, replace, 1)
    return text, True


def detect_fix_in_comment(before_text: str, after_text: str, min_len: int = 8) -> bool:
    """Flag potential shortcut leakage where a buggy line comment contains the fix."""
    b_lines = before_text.splitlines()
    a_lines = after_text.splitlines()
    sm = difflib.SequenceMatcher(a=b_lines, b=a_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag not in ("replace", "delete"):
            continue
        added_joined = "\n".join(a_lines[j1:j2])
        for line in b_lines[i1:i2]:
            if "#" not in line:
                continue
            comment = line.split("#", 1)[1].strip()
            if len(comment) >= min_len and comment in added_joined:
                return True
    return False


def detect_repo_top_packages(repo: Path, ref: str) -> Set[str]:
    proc = run_cmd(["git", "-C", str(repo), "ls-tree", "--name-only", ref], timeout=30)
    pkgs: Set[str] = set()
    if proc.returncode == 0:
        for name in proc.stdout.splitlines():
            clean = name.strip()
            if clean.endswith(".py"):
                pkgs.add(Path(clean).stem)
            elif clean and "." not in clean:
                pkgs.add(clean)
    src_proc = run_cmd(["git", "-C", str(repo), "ls-tree", "--name-only", f"{ref}:src"], timeout=30)
    if src_proc.returncode == 0:
        for name in src_proc.stdout.splitlines():
            clean = name.strip()
            if clean.endswith(".py"):
                pkgs.add(Path(clean).stem)
            elif clean and "." not in clean:
                pkgs.add(clean)
    return pkgs


def execute_pytest_isolated(
    python_bin: str,
    ws: Path,
    test_files: Sequence[str],
    timeout: int,
) -> Dict[str, Any]:
    xml_path = ws / "_zyrquen_junit.xml"
    if xml_path.exists():
        xml_path.unlink()
    extra_paths = [str(ws / "src"), str(ws)]
    extra_paths.extend(sorted({str((ws / f).parent) for f in test_files}))
    existing_pp = os.environ.get("PYTHONPATH", "")
    pp = os.pathsep.join(extra_paths + ([existing_pp] if existing_pp else []))
    env = dict(
        os.environ,
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH=pp,
        PYTHONNOUSERSITE="0",
    )
    cmd = [
        python_bin,
        "-B",
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        f"--junitxml={xml_path}",
        *test_files,
    ]
    t0 = time.monotonic()
    try:
        proc = run_cmd(cmd, cwd=ws, timeout=timeout, env=env)
        elapsed = round(time.monotonic() - t0, 3)
    except subprocess.TimeoutExpired:
        return {
            "timeout": True,
            "rc": -1,
            "elapsed_sec": timeout,
            "results": {},
            "msgs": {},
            "error_types": {},
            "log": "TIMEOUT",
        }

    statuses, msgs, etypes = parse_junit_xml(xml_path)
    return {
        "timeout": False,
        "rc": proc.returncode,
        "elapsed_sec": elapsed,
        "results": statuses,
        "msgs": msgs,
        "error_types": etypes,
        "log": (proc.stdout + "\n" + proc.stderr)[-4000:],
    }


def iter_candidates(
    repo: Path,
    *,
    max_commits: int,
    min_src: int,
    max_src: int,
    require_tests: bool,
    require_fix_subject: bool,
    since: Optional[str] = None,
) -> Iterable[Dict[str, Any]]:
    cmd = [
        "git",
        "-C",
        str(repo),
        "log",
        "--no-merges",
        f"-n{max_commits}",
        "--date=iso-strict",
        "--format=%H%x09%P%x09%ad%x09%s",
    ]
    if since:
        cmd.append(f"--since={since}")
    proc = run_cmd(cmd, timeout=120)
    if proc.returncode != 0:
        return

    for line in proc.stdout.splitlines():
        parts = line.split("\t", 3)
        if len(parts) < 4:
            continue
        sha, parents_raw, date_str, subject = parts
        parents = [p for p in parents_raw.strip().split() if p]
        if len(parents) != 1:
            continue
        parent = parents[0]
        if require_fix_subject and not FIX_SUBJECT_RE.search(subject):
            continue
        dt_proc = run_cmd(
            ["git", "-C", str(repo), "diff-tree", "--no-commit-id", "--name-status", "-r", sha],
            timeout=60,
        )
        if dt_proc.returncode != 0:
            continue
        entries: List[Tuple[str, str]] = []
        for entry in dt_proc.stdout.splitlines():
            cols = entry.split("\t")
            if len(cols) >= 2:
                entries.append((cols[0][0], cols[-1]))

        modified_src = sorted(p for st, p in entries if p.endswith(".py") and not is_test_path(p) and st == "M")
        added_src = sorted(p for st, p in entries if p.endswith(".py") and not is_test_path(p) and st == "A")
        src_files = sorted(modified_src + added_src)
        tst_files = sorted(p for st, p in entries if p.endswith(".py") and is_test_path(p) and st in ("A", "M"))
        runnable_tests = [p for p in tst_files if is_runnable_test_path(p)]

        if not (min_src <= len(src_files) <= max_src):
            continue
        if require_tests and not runnable_tests:
            continue

        yield {
            "commit_sha": sha,
            "short_sha": sha[:8],
            "parent_sha": parent,
            "short_parent": parent[:8],
            "date": date_str,
            "subject": subject,
            "modified_source_files": modified_src,
            "added_source_files": added_src,
            "source_files": src_files,
            "test_files": tst_files,
            "runnable_tests": runnable_tests,
        }


def verify_candidate(
    repo: Path,
    cand: Dict[str, Any],
    *,
    python_bin: str,
    timeout: int,
    skip_regression: bool,
    train_repos: Set[str],
    locked_heldout: Set[str],
    parallel_pairs: bool = False,
) -> Dict[str, Any]:
    repo_name = repo.name.lower()
    sha = cand["commit_sha"]
    parent = cand["parent_sha"]
    subject = cand["subject"]
    modified_src: List[str] = cand["modified_source_files"]
    added_src: List[str] = cand["added_source_files"]
    src_files: List[str] = cand["source_files"]
    tst_files: List[str] = cand["test_files"]
    runnable_tests: List[str] = cand["runnable_tests"]

    contamination = {
        "repo": repo_name,
        "overlaps_train_repos": repo_name in train_repos,
        "is_locked_heldout": repo_name in locked_heldout,
    }

    base_rec: Dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "execution_mode": EXECUTION_MODE,
        "auto_dep_install": False,
        "repo": repo.name,
        "commit_sha": sha,
        "short_sha": cand["short_sha"],
        "parent_sha": parent,
        "date": cand["date"],
        "subject": subject,
        "source_files": src_files,
        "modified_source_files": modified_src,
        "added_source_files": added_src,
        "test_files": tst_files,
        "runnable_tests": runnable_tests,
        "contamination": contamination,
        "fix_in_comment": False,
        "roundtrip_ok": False,
        "failure_kind": [],
        "change_kind": "ambiguous",
    }

    if not runnable_tests:
        base_rec["change_kind"] = classify_change_kind(subject, added_src, modified_src, [])
        base_rec.update(status="UNVERIFIED", reason="no_runnable_test_files")
        return base_rec

    diff_proc = run_cmd(["git", "-C", str(repo), "diff", parent, sha, "--", *src_files], timeout=60)
    src_diff = diff_proc.stdout if diff_proc.returncode == 0 else ""
    sym_info = extract_diff_symbol_info(src_diff, src_files, added_src)
    repo_top_pkgs = detect_repo_top_packages(repo, sha) | detect_repo_top_packages(repo, parent)

    dir_a = Path(tempfile.mkdtemp(prefix="zyrq_v7_A_"))
    dir_b = Path(tempfile.mkdtemp(prefix="zyrq_v7_B_"))
    try:
        if not (extract_commit_tree(repo, parent, dir_a) and extract_commit_tree(repo, sha, dir_b)):
            base_rec.update(status="ENVIRONMENT_BLOCKED", reason="git_archive_failed")
            return base_rec

        # Overlay commit's test files onto parent tree (dir_a)
        for rel in tst_files:
            src_fp = dir_b / rel
            if src_fp.exists():
                dst_fp = dir_a / rel
                dst_fp.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_fp, dst_fp)

        if parallel_pairs:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pair_pool:
                fut_a = pair_pool.submit(execute_pytest_isolated, python_bin, dir_a, runnable_tests, timeout)
                fut_b = pair_pool.submit(execute_pytest_isolated, python_bin, dir_b, runnable_tests, timeout)
                raw_a = fut_a.result()
                raw_b = fut_b.result()
        else:
            raw_a = execute_pytest_isolated(python_bin, dir_a, runnable_tests, timeout)
            raw_b = execute_pytest_isolated(python_bin, dir_b, runnable_tests, timeout)

        eval_a = evaluate_test_outcome(
            raw_a,
            new_symbols=sym_info["new_symbols"],
            added_file_stems=sym_info["added_file_stems"],
            repo_top_pkgs=repo_top_pkgs,
        )
        eval_b = evaluate_test_outcome(
            raw_b,
            new_symbols=set(),
            added_file_stems=set(),
            repo_top_pkgs=repo_top_pkgs,
        )

        base_rec["evidence"] = {
            "before_rc": raw_a["rc"],
            "after_rc": raw_b["rc"],
            "before_outcome": eval_a["outcome"],
            "after_outcome": eval_b["outcome"],
            "before_failure_kinds": eval_a["failure_kinds"],
            "before_failure_details": eval_a["details"],
            "before_failing_ids": eval_a["failing_ids"],
            "after_passing_count": eval_b["passing_count"],
            "after_failing_count": eval_b["failing_count"],
            "before_log_tail": raw_a["log"][-1500:],
            "after_log_tail": raw_b["log"][-1500:],
        }
        base_rec["failure_kind"] = eval_a["failure_kinds"]
        base_rec["change_kind"] = classify_change_kind(subject, added_src, modified_src, eval_a["failure_kinds"])

        # Handle timeouts first
        if eval_a["outcome"] == "TIMEOUT" or eval_b["outcome"] == "TIMEOUT":
            base_rec.update(status="FLAKY_TIMEOUT", reason="test_execution_timeout")
            return base_rec

        # Handle environment blockers honestly
        if eval_b["outcome"] == "ENV_BLOCKED":
            base_rec.update(
                status="ENVIRONMENT_BLOCKED",
                reason="after_env_blocked:" + ",".join(eval_b["details"] or eval_b["failure_kinds"]),
            )
            return base_rec
        if eval_a["outcome"] == "ENV_BLOCKED":
            base_rec.update(
                status="ENVIRONMENT_BLOCKED",
                reason="before_env_blocked:" + ",".join(eval_a["details"] or eval_a["failure_kinds"]),
            )
            return base_rec

        # After-fix must pass cleanly
        if eval_b["outcome"] != "PASS":
            base_rec.update(status="FAILED", reason="tests_still_fail_after_fix")
            return base_rec

        # Before-fix must actually fail
        if eval_a["outcome"] == "PASS":
            base_rec.update(status="UNVERIFIED", reason="tests_already_pass_before_fix")
            return base_rec

        # Link failure text to diff symbols
        before_text = raw_a["log"] + "\n" + "\n".join(raw_a.get("msgs", {}).values())
        linked_symbols = sorted(s for s in sym_info["all_symbols"] if s in before_text)
        base_rec["evidence"]["linked_symbols"] = linked_symbols

        if not linked_symbols:
            base_rec.update(status="UNVERIFIED", reason="failure_not_linked_to_diff")
            return base_rec

        # Sibling regression check (same test directories)
        reg = {"checked": not skip_regression, "files": [], "newly_failing": []}
        if not skip_regression:
            sibs: Set[str] = set()
            for t in runnable_tests:
                d = (dir_b / t).parent
                if not d.exists():
                    continue
                for p in sorted(d.glob("test_*.py"))[:6]:
                    rp = str(p.relative_to(dir_b))
                    if rp not in tst_files:
                        sibs.add(rp)
            sib_list = sorted(sibs)[:6]
            reg["files"] = sib_list
            if sib_list:
                if parallel_pairs:
                    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as reg_pool:
                        fut_sa = reg_pool.submit(execute_pytest_isolated, python_bin, dir_a, sib_list, timeout)
                        fut_sb = reg_pool.submit(execute_pytest_isolated, python_bin, dir_b, sib_list, timeout)
                        sa = fut_sa.result()
                        sb = fut_sb.result()
                else:
                    sa = execute_pytest_isolated(python_bin, dir_a, sib_list, timeout)
                    sb = execute_pytest_isolated(python_bin, dir_b, sib_list, timeout)
                if sa["timeout"] or sb["timeout"]:
                    base_rec["regression"] = reg
                    base_rec.update(status="FLAKY_TIMEOUT", reason="regression_timeout")
                    return base_rec
                newly_failing = [
                    k for k, v in sa["results"].items()
                    if v == "PASS" and sb["results"].get(k) != "PASS"
                ]
                reg["newly_failing"] = newly_failing
                if newly_failing:
                    base_rec["regression"] = reg
                    base_rec.update(status="FAILED", reason="regression_in_sibling_tests")
                    return base_rec
        base_rec["regression"] = reg

        # Build SEARCH/REPLACE patches + byte-exact roundtrip verification + fix_in_comment check
        patches: List[Dict[str, Any]] = []
        any_comment_leak = False
        all_roundtrip_ok = bool(modified_src)
        for rel in modified_src:
            b_bytes = git_show_bytes(repo, parent, rel)
            a_bytes = git_show_bytes(repo, sha, rel)
            if b_bytes is None or a_bytes is None:
                all_roundtrip_ok = False
                continue
            try:
                bt = b_bytes.decode("utf-8")
                at = a_bytes.decode("utf-8")
            except UnicodeDecodeError:
                all_roundtrip_ok = False
                continue
            blocks = build_search_replace_blocks(bt, at)
            reconstructed, rt_ok = apply_search_replace_blocks(bt, blocks)
            rt_exact = rt_ok and (reconstructed == at)
            if not rt_exact:
                all_roundtrip_ok = False
            leak = detect_fix_in_comment(bt, at)
            if leak:
                any_comment_leak = True
            patches.append({
                "path": rel,
                "buggy_sha256": sha256_bytes(b_bytes),
                "fixed_sha256": sha256_bytes(a_bytes),
                "search_replace": format_search_replace(blocks),
                "block_count": len(blocks),
                "roundtrip_ok": rt_exact,
                "fix_in_comment": leak,
            })

        base_rec["patches"] = patches
        base_rec["roundtrip_ok"] = all_roundtrip_ok
        base_rec["fix_in_comment"] = any_comment_leak

        # Decide final strict verdict
        if eval_a["outcome"] == "FAIL_NEW_SYMBOL" or base_rec["change_kind"] in ("likely_feature", "refactor_or_docs"):
            base_rec.update(
                status="FAIL_TO_PASS_UNCLASSIFIED",
                reason=f"f2p_non_bug_kind:{base_rec['change_kind']}",
            )
            return base_rec

        if not any(k in ("assertion", "runtime_error") for k in eval_a["failure_kinds"]):
            base_rec.update(
                status="FAIL_TO_PASS_UNCLASSIFIED",
                reason="f2p_unknown_failure_kind",
            )
            return base_rec

        base_rec.update(status="VERIFIED_REPAIR", reason="verified_fail_before_pass_after_linked")
        return base_rec
    finally:
        shutil.rmtree(dir_a, ignore_errors=True)
        shutil.rmtree(dir_b, ignore_errors=True)


def load_resume_records(jsonl_path: Path) -> Dict[str, Dict[str, Any]]:
    records: Dict[str, Dict[str, Any]] = {}
    if not jsonl_path.exists():
        return records
    for line in jsonl_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            sha = obj.get("commit_sha")
            if sha:
                records[sha] = obj
        except json.JSONDecodeError:
            continue
    return records


def write_manifest_and_summary(
    *,
    out_jsonl: Path,
    manifest_path: Path,
    preflight: Dict[str, Any],
    repo: Path,
    head_sha: str,
    records: Sequence[Dict[str, Any]],
    elapsed_sec: float,
) -> Dict[str, Any]:
    counts: Dict[str, int] = {}
    failure_kinds: Dict[str, int] = {}
    change_kinds: Dict[str, int] = {}
    for r in records:
        st = str(r.get("status", "UNKNOWN"))
        counts[st] = counts.get(st, 0) + 1
        ck = str(r.get("change_kind", "ambiguous"))
        change_kinds[ck] = change_kinds.get(ck, 0) + 1
        for fk in r.get("failure_kind", []):
            failure_kinds[fk] = failure_kinds.get(fk, 0) + 1

    verified_count = counts.get("VERIFIED_REPAIR", 0)
    contaminated_verified = sum(
        1 for r in records
        if r.get("status") == "VERIFIED_REPAIR" and r.get("contamination", {}).get("overlaps_train_repos")
    )
    comment_leaks = sum(
        1 for r in records
        if r.get("status") == "VERIFIED_REPAIR" and r.get("fix_in_comment")
    )
    dataset_sha = sha256_file(out_jsonl) if out_jsonl.exists() else ""
    manifest = {
        "schema": SCHEMA_VERSION,
        "generated_utc": utc_now(),
        "script_sha256": sha256_file(Path(__file__)),
        "repo": str(repo),
        "repo_head_sha": head_sha,
        "execution_mode": EXECUTION_MODE,
        "verification_level": "FAIL_BEFORE_TO_PASS_AFTER_STRICT",
        "elapsed_sec": round(elapsed_sec, 2),
        "preflight": preflight,
        "total_evaluated": len(records),
        "counts": counts,
        "failure_kinds": failure_kinds,
        "change_kinds": change_kinds,
        "quality_flags": {
            "verified_repair_count": verified_count,
            "verified_contaminated_with_train_repos": contaminated_verified,
            "verified_fix_in_comment": comment_leaks,
        },
        "output": str(out_jsonl),
        "output_sha256": dataset_sha,
        "constraints": {
            "read_only_repo": True,
            "auto_dep_install": False,
            "training_executed": False,
            "checkpoint_modified": False,
            "git_push_executed": False,
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {
        "status": "REPAIR_VERIFICATION_COMPLETE",
        "verification_level": manifest["verification_level"],
        "execution_mode": EXECUTION_MODE,
        "counts": counts,
        "failure_kinds": failure_kinds,
        "change_kinds": change_kinds,
        "quality_flags": manifest["quality_flags"],
        "output": str(out_jsonl),
        "output_sha256": dataset_sha,
        "manifest": str(manifest_path),
    }


def cmd_preflight(args: argparse.Namespace) -> int:
    mods = [m.strip() for m in args.require_module.split(",") if m.strip()] if args.require_module else []
    res = preflight_python(args.python, runner="pytest", required_modules=mods)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["ok"] else 2


def cmd_verify_repairs(args: argparse.Namespace) -> int:
    repo = args.repo.resolve()
    if not (repo / ".git").exists():
        print(json.dumps({"status": "ENVIRONMENT_BLOCKED", "reason": f"not_a_git_repo:{repo}"}))
        return 2

    mods = [m.strip() for m in args.require_module.split(",") if m.strip()] if args.require_module else []
    pf = preflight_python(args.python, runner="pytest", required_modules=mods)
    if not pf["ok"]:
        print(json.dumps(pf, indent=2, ensure_ascii=False))
        return 2

    out_jsonl = args.output.resolve()
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    manifest_path = out_jsonl.with_suffix(".manifest.json")

    head_proc = run_cmd(["git", "-C", str(repo), "rev-parse", "HEAD"], timeout=20)
    head_sha = head_proc.stdout.strip() if head_proc.returncode == 0 else "unknown"

    train_repos = {x.strip().lower() for x in args.train_repos.split(",") if x.strip()}
    locked_heldout = {x.strip().lower() for x in args.locked_heldout.split(",") if x.strip()}

    existing: Dict[str, Dict[str, Any]] = load_resume_records(out_jsonl) if args.resume else {}
    if not args.resume and out_jsonl.exists():
        out_jsonl.unlink()

    t0 = time.monotonic()
    records: List[Dict[str, Any]] = list(existing.values())
    evaluated_new = 0
    workers = max(1, min(8, int(getattr(args, "workers", 1))))
    parallel_pairs = bool(getattr(args, "parallel_pairs", False)) or workers >= 2
    io_lock = threading.Lock()

    pending_cands: List[Dict[str, Any]] = []
    for cand in iter_candidates(
        repo,
        max_commits=args.max_commits,
        min_src=args.min_src,
        max_src=args.max_src,
        require_tests=not args.allow_no_tests,
        require_fix_subject=not args.all_subjects,
        since=args.since,
    ):
        if args.limit and (len(records) + len(pending_cands)) >= args.limit:
            break
        sha = cand["commit_sha"]
        if sha in existing:
            print(f"[RESUME] {cand['short_sha']} {existing[sha]['status']}", flush=True)
            continue
        pending_cands.append(cand)

    def _run_one(cand: Dict[str, Any]) -> Dict[str, Any]:
        with io_lock:
            print(f"[VERIFY] {cand['short_sha']} {cand['subject'][:80]}", flush=True)
        rec = verify_candidate(
            repo,
            cand,
            python_bin=pf["python_executable"],
            timeout=args.timeout_seconds,
            skip_regression=args.skip_regression,
            train_repos=train_repos,
            locked_heldout=locked_heldout,
            parallel_pairs=parallel_pairs,
        )
        with io_lock:
            print(
                f"[RESULT] {rec['status']} ({rec['reason']}) "
                f"kind={rec['change_kind']} fail={','.join(rec['failure_kind']) or '-'}",
                flush=True,
            )
            with out_jsonl.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            records.append(rec)
        return rec

    if workers == 1:
        for cand in pending_cands:
            _run_one(cand)
            evaluated_new += 1
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_run_one, cand) for cand in pending_cands]
            for fut in concurrent.futures.as_completed(futures):
                fut.result()
                evaluated_new += 1

    # Ensure output file exists even if 0 candidates matched
    if not out_jsonl.exists():
        out_jsonl.write_text("", encoding="utf-8")

    summary = write_manifest_and_summary(
        out_jsonl=out_jsonl,
        manifest_path=manifest_path,
        preflight=pf,
        repo=repo,
        head_sha=head_sha,
        records=records,
        elapsed_sec=time.monotonic() - t0,
    )
    summary["evaluated_new"] = evaluated_new
    summary["workers"] = workers
    summary["parallel_pairs"] = parallel_pairs
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ZYRQUEN Repair Miner v7 (read-only, fail-closed)")
    sub = parser.add_subparsers(dest="command", required=True)

    pf = sub.add_parser("preflight", help="Verify Python interpreter and pytest before mining")
    pf.add_argument("--python", default=sys.executable)
    pf.add_argument("--require-module", default="", help="Comma-separated extra modules to verify")
    pf.set_defaults(func=cmd_preflight)

    vr = sub.add_parser("verify-repairs", help="Mine & strictly verify real repair commits from git history")
    vr.add_argument("--repo", type=Path, required=True)
    vr.add_argument("--output", type=Path, required=True)
    vr.add_argument("--python", default=sys.executable)
    vr.add_argument("--require-module", default="", help="Comma-separated extra modules to verify in preflight")
    vr.add_argument("--max-commits", type=int, default=500)
    vr.add_argument("--limit", type=int, default=40)
    vr.add_argument("--timeout-seconds", type=int, default=180)
    vr.add_argument("--min-src", type=int, default=1)
    vr.add_argument("--max-src", type=int, default=5)
    vr.add_argument("--since", default=None)
    vr.add_argument("--allow-no-tests", action="store_true", help="Include commits without test files")
    vr.add_argument("--all-subjects", action="store_true", help="Do not pre-filter by fix-like commit subject")
    vr.add_argument("--skip-regression", action="store_true", help="Skip sibling regression test check")
    vr.add_argument("--resume", action="store_true", help="Resume from existing JSONL output")
    vr.add_argument("--workers", type=int, default=1, help="Parallel commit workers (1-8; default 1)")
    vr.add_argument("--parallel-pairs", action="store_true", help="Run BEFORE and AFTER pytest concurrently")
    vr.add_argument("--train-repos", default=",".join(sorted(DEFAULT_TRAIN_REPOS)))
    vr.add_argument("--locked-heldout", default=",".join(sorted(DEFAULT_LOCKED_HELDOUT)))
    vr.set_defaults(func=cmd_verify_repairs)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
