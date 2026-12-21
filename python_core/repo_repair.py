"""Approval-gated repository patching for the Intelligence Workflow.

Pure helpers (no DB, no network). The workflow engine decides *when* these run:
  * plan_repo_patch()  -> validate scope, build real unified diffs + base hashes (no writes)
  * apply_repo_patch() -> after Admin approval: stale-check, write with backups
  * rollback_repo_patch() -> restore the exact pre-patch state
  * run_repo_tests()   -> run the caller-named test files for real (no synthetic PASS)

Fail-closed: any validation problem returns ok=False and nothing is written.
"""
from __future__ import annotations

import ast
import difflib
import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any, Iterator

MAX_FILES = 20
MAX_FILE_BYTES = 512 * 1024
TEST_TIMEOUT_S = 180

FORBIDDEN_SYSTEM_ROOTS = (
    "/etc", "/proc", "/sys", "/dev", "/boot", "/bin", "/sbin",
    "/usr", "/root", "/lib", "/lib64",
)

# Never writable through the agent, whatever the approval says.
PROTECTED_TOP_DIRS = frozenset({
    ".git", ".github", "node_modules", "data", "checkpoints", "model_registry",
    "datasets", "__pycache__",
})
PROTECTED_SUFFIXES = (".gz", ".pt", ".pth", ".ckpt", ".safetensors", ".db", ".sqlite", ".sqlite3", ".pem", ".key")
PROTECTED_NAMES = frozenset({"package-lock.json", "bun.lock"})


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _unified_diff(rel: str, before: str, after: str) -> str:
    return "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
        )
    )


def validate_repository_path(raw_path: str | Path | None) -> tuple[Path | None, str | None]:
    """Validate an explicit local repository path fail-closed without modifying it."""
    raw = str(raw_path or "").strip()
    if not raw or "\x00" in raw:
        return None, "Repository path is empty or contains invalid characters."
    try:
        candidate = Path(raw).expanduser()
        if not candidate.exists():
            return None, f"Repository path does not exist: '{raw}'."
        if candidate.is_symlink() and not candidate.resolve().exists():
            return None, f"Repository symlink is broken: '{raw}'."
        resolved = candidate.resolve()
    except OSError as exc:
        return None, f"Cannot access repository path '{raw}': {exc}"

    if not resolved.is_dir():
        return None, f"Repository path is not a directory: '{resolved}'."
    resolved_str = str(resolved)
    if resolved_str == "/" or any(
        resolved_str == sys_root or resolved_str.startswith(sys_root + "/")
        for sys_root in FORBIDDEN_SYSTEM_ROOTS
    ):
        return None, f"System directory '{resolved_str}' is forbidden as a repair repository."
    if not os.access(resolved, os.R_OK | os.X_OK):
        return None, f"Repository directory is not readable: '{resolved_str}'."

    has_git = (resolved / ".git").exists()
    if not has_git:
        try:
            has_entries = any(
                p.name not in PROTECTED_TOP_DIRS
                for p in resolved.iterdir()
            )
        except OSError as exc:
            return None, f"Cannot list repository directory '{resolved_str}': {exc}"
        if not has_entries:
            return None, f"Directory '{resolved_str}' is empty and is not a valid repository."

    return resolved, None


def _run_git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except Exception:
        return None


def capture_repo_context(raw_path: str | Path | None) -> dict[str, Any]:
    """Capture branch, HEAD, working-tree status, and canonical repository identity read-only."""
    repo_root, err = validate_repository_path(raw_path)
    if err or repo_root is None:
        return {"ok": False, "error": err or "Invalid repository path."}

    has_git = (repo_root / ".git").exists()
    branch = "NO_GIT_REPO"
    head = "NO_GIT_HEAD"
    working_tree_status = "NO_GIT_METADATA"
    dirty = False
    dirty_files: list[str] = []
    remote_url = None

    if has_git:
        br_proc = _run_git(repo_root, "rev-parse", "--abbrev-ref", "HEAD")
        if br_proc is not None and br_proc.returncode == 0:
            branch = br_proc.stdout.strip() or "HEAD"
        else:
            sym_proc = _run_git(repo_root, "symbolic-ref", "--short", "HEAD")
            branch = (sym_proc.stdout.strip() if sym_proc and sym_proc.returncode == 0 else "UNBORN_HEAD")

        hd_proc = _run_git(repo_root, "rev-parse", "HEAD")
        if hd_proc is not None and hd_proc.returncode == 0:
            head = hd_proc.stdout.strip()
        else:
            head = "UNBORN_HEAD"

        st_proc = _run_git(repo_root, "status", "--porcelain")
        if st_proc is not None and st_proc.returncode == 0:
            lines = [ln for ln in st_proc.stdout.splitlines() if ln.strip()]
            dirty = len(lines) > 0
            working_tree_status = "DIRTY" if dirty else "CLEAN"
            dirty_files = [ln[3:].strip() if len(ln) > 3 else ln.strip() for ln in lines[:50]]
        else:
            working_tree_status = "GIT_STATUS_UNAVAILABLE"

        rem_proc = _run_git(repo_root, "config", "--get", "remote.origin.url")
        if rem_proc is not None and rem_proc.returncode == 0:
            raw_rem = rem_proc.stdout.strip()
            if "@" in raw_rem and "://" in raw_rem:
                scheme, rest = raw_rem.split("://", 1)
                raw_rem = f"{scheme}://{rest.split('@', 1)[1]}"
            remote_url = raw_rem or None

    # Compute deterministic tree fingerprint across inspectable source files (read-only)
    file_entries: list[str] = []
    try:
        for p in sorted(repo_root.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(repo_root)
            if any(part in PROTECTED_TOP_DIRS or part == ".venv" or part == "venv" for part in rel.parts):
                continue
            try:
                file_sha = hashlib.sha256(p.read_bytes()).hexdigest()
            except OSError:
                continue
            file_entries.append(f"{rel.as_posix()}:{file_sha}")
            if len(file_entries) >= 500:
                break
    except OSError:
        pass
    tree_fingerprint = hashlib.sha256("\n".join(file_entries).encode("utf-8")).hexdigest()
    identity_seed = "|".join([
        str(repo_root),
        str(remote_url or ""),
        head if has_git else tree_fingerprint,
    ])
    repo_identity = hashlib.sha256(identity_seed.encode("utf-8")).hexdigest()

    return {
        "ok": True,
        "repo_path": str(repo_root),
        "repo_identity": repo_identity,
        "has_git": has_git,
        "branch": branch,
        "head": head,
        "working_tree_status": working_tree_status,
        "dirty": dirty,
        "dirty_files": dirty_files,
        "remote_url": remote_url,
        "tree_fingerprint": tree_fingerprint,
        "file_count_sampled": len(file_entries),
        "captured_at": _now_iso(),
    }


def repository_preflight(
    raw_path: str | Path | None,
    *,
    require_git: bool = True,
    require_clean: bool = True,
    allow_detached: bool = False,
    expected_branch: str | None = None,
) -> dict[str, Any]:
    """Return one fail-closed contract before planning or applying a patch."""
    repo_root, path_error = validate_repository_path(raw_path)
    if path_error or repo_root is None:
        return {
            "ok": False,
            "status": "BLOCKED",
            "blockers": [path_error or "Invalid repository path."],
            "context": {"ok": False, "error": path_error or "Invalid repository path."},
        }

    context = capture_repo_context(repo_root)
    blockers: list[str] = []
    if not context.get("ok"):
        blockers.append(str(context.get("error") or "Unable to capture repository context."))
    if require_git and not context.get("has_git"):
        blockers.append("GIT_REQUIRED: repository is not a Git working tree.")
    if require_git and context.get("head") in {None, "NO_GIT_HEAD", "UNBORN_HEAD"}:
        blockers.append("GIT_HEAD_REQUIRED: repository has no committed HEAD.")
    if require_git and not allow_detached and context.get("branch") == "HEAD":
        blockers.append("DETACHED_HEAD: a named branch is required by policy.")
    if require_clean and context.get("dirty"):
        dirty_files = ", ".join(context.get("dirty_files") or [])
        blockers.append(f"DIRTY_WORKTREE: working tree contains uncommitted changes ({dirty_files}).")
    if expected_branch and context.get("branch") != expected_branch:
        blockers.append(
            f"BRANCH_MISMATCH: expected '{expected_branch}', got '{context.get('branch')}'."
        )

    return {
        "ok": not blockers,
        "status": "PASS" if not blockers else "BLOCKED",
        "blockers": blockers,
        "context": context,
        "policy": {
            "require_git": require_git,
            "require_clean": require_clean,
            "allow_detached": allow_detached,
            "expected_branch": expected_branch,
        },
    }


@contextmanager
def isolated_repo_worktree(
    raw_path: str | Path | None,
    *,
    parent_dir: str | Path | None = None,
    require_clean: bool = True,
    allow_detached: bool = False,
) -> Iterator[dict[str, Any]]:
    """Create and remove a disposable detached worktree around a repair run."""
    preflight = repository_preflight(
        raw_path,
        require_git=True,
        require_clean=require_clean,
        allow_detached=allow_detached,
    )
    if not preflight["ok"]:
        yield {"ok": False, "status": "BLOCKED", "preflight": preflight}
        return

    source = Path(preflight["context"]["repo_path"]).resolve()
    worktree = Path(tempfile.mkdtemp(prefix="zyrquen-repair-wt-", dir=str(parent_dir) if parent_dir else None))
    worktree.rmdir()
    added = False
    try:
        proc = _run_git(source, "worktree", "add", "--detach", str(worktree), preflight["context"]["head"])
        if proc is None or proc.returncode != 0:
            message = (proc.stderr if proc is not None else "git command failed").strip()
            yield {
                "ok": False,
                "status": "BLOCKED",
                "preflight": preflight,
                "error": f"ISOLATED_WORKTREE_CREATE_FAILED: {message}",
            }
            return
        added = True
        yield {
            "ok": True,
            "status": "READY",
            "path": str(worktree),
            "source_context": preflight["context"],
            "context": capture_repo_context(worktree),
        }
    finally:
        if added:
            _run_git(source, "worktree", "remove", "--force", str(worktree))
        if worktree.exists():
            shutil.rmtree(worktree, ignore_errors=True)


def verify_repo_patch_in_isolated_worktree(
    raw_path: str | Path | None,
    scope_rel: str,
    plan: dict[str, Any],
    *,
    require_clean: bool = True,
) -> dict[str, Any]:
    """Apply and test a planned patch without writing the source repository."""
    preflight = repository_preflight(raw_path, require_git=True, require_clean=require_clean)
    if not preflight["ok"]:
        return {"ok": False, "status": "BLOCKED", "preflight": preflight}

    with isolated_repo_worktree(raw_path, require_clean=require_clean) as isolated:
        if not isolated.get("ok"):
            return {"ok": False, "status": "BLOCKED", "preflight": preflight, "isolated": isolated}
        worktree = Path(isolated["path"])
        applied = apply_repo_patch(worktree, scope_rel, plan)
        if not applied.get("ok"):
            return {
                "ok": False,
                "status": "BLOCKED" if applied.get("stale") else "FAIL",
                "preflight": preflight,
                "isolated": isolated,
                "patch": applied,
                "ast": {"status": "NOT RUN"},
                "tests": {"status": "NOT RUN"},
            }
        ast_result = check_python_ast(worktree, applied.get("changed_files", []))
        if ast_result.get("status") == "FAIL":
            return {
                "ok": False,
                "status": "FAIL",
                "preflight": preflight,
                "isolated": isolated,
                "patch": applied,
                "ast": ast_result,
                "tests": {"status": "NOT RUN"},
            }
        tests = run_repo_tests(worktree, list(plan.get("test_paths") or []))
        passed = tests.get("status") == "PASS"
        return {
            "ok": passed,
            "status": "PASS" if passed else tests.get("status", "FAIL"),
            "preflight": preflight,
            "isolated": isolated,
            "patch": applied,
            "ast": ast_result,
            "tests": tests,
        }


def compute_diff_summary(diffs: dict[str, str]) -> dict[str, Any]:
    """Compute canonical unified diff bytes, server-side SHA-256, and additions/deletions counts."""
    clean_diffs = {str(k): str(v) for k, v in sorted((diffs or {}).items()) if str(v)}
    chunks: list[str] = []
    additions = 0
    deletions = 0
    files_stats: list[dict[str, Any]] = []

    for rel, diff_text in clean_diffs.items():
        chunk = diff_text if diff_text.endswith("\n") else (diff_text + "\n")
        chunks.append(chunk)
        file_add = 0
        file_del = 0
        for line in chunk.splitlines():
            if line.startswith(("+++", "---", "@@")):
                continue
            if line.startswith("+"):
                file_add += 1
            elif line.startswith("-"):
                file_del += 1
        additions += file_add
        deletions += file_del
        files_stats.append({
            "file": rel,
            "additions": file_add,
            "deletions": file_del,
            "diff_sha256": hashlib.sha256(chunk.encode("utf-8")).hexdigest(),
        })

    unified_diff = "".join(chunks)
    is_empty = not bool(unified_diff)
    diff_sha256 = None if is_empty else hashlib.sha256(unified_diff.encode("utf-8")).hexdigest()

    return {
        "changed_files": list(clean_diffs.keys()),
        "additions": additions,
        "deletions": deletions,
        "files_stats": files_stats,
        "diffs": clean_diffs,
        "unified_diff": unified_diff,
        "diff_sha256": diff_sha256,
        "diff_bytes": len(unified_diff.encode("utf-8")),
        "is_empty": is_empty,
    }


def _resolve_scoped(repo_root: Path, scope_rel: str, raw: str) -> tuple[Path | None, str, str | None]:
    rel = str(raw or "").strip()
    if not rel or "\x00" in rel or "\\" in rel or rel.startswith("/"):
        return None, rel, f"Invalid path '{rel}': absolute, empty or backslash paths are forbidden."
    parts = PurePosixPath(rel).parts
    if ".." in parts:
        return None, rel, f"Path '{rel}' traverses outside the repository."
    root = repo_root.resolve()
    target = (root / rel).resolve()
    if target == root or not target.is_relative_to(root):
        return None, rel, f"Path '{rel}' escapes the repository root."
    norm = target.relative_to(root).as_posix()
    top = norm.split("/", 1)[0]
    if top in PROTECTED_TOP_DIRS or any(p in PROTECTED_TOP_DIRS for p in PurePosixPath(norm).parts):
        return None, norm, f"Path '{norm}' is in a protected location (data/checkpoints/.git/node_modules)."
    name = PurePosixPath(norm).name
    if name.startswith(".env") or name in PROTECTED_NAMES or name.lower().endswith(PROTECTED_SUFFIXES):
        return None, norm, f"Path '{norm}' is a protected file type (secrets, checkpoints, lockfiles, databases)."
    if scope_rel not in {".", ""}:
        scope = (root / scope_rel).resolve()
        if not (target == scope or target.is_relative_to(scope)):
            return None, norm, f"Path '{norm}' is outside the approved target scope '{scope_rel}'."
    return target, norm, None


def plan_repo_patch(
    repo_root: Path, scope_rel: str, edits: dict[str, Any], test_paths: list[str] | None
) -> dict[str, Any]:
    """Validate and preview. Writes nothing."""
    if not isinstance(edits, dict) or not edits:
        return {"ok": False, "error": "repo_edits must be a non-empty object {relative_path: new_content}."}
    if len(edits) > MAX_FILES:
        return {"ok": False, "error": f"Too many files ({len(edits)} > {MAX_FILES})."}
    tests = [str(t) for t in (test_paths or [])]
    if not tests:
        return {
            "ok": False,
            "error": "repo_verify_tests is required: name at least one test file so the patch can be verified for real.",
        }
    clean_tests: list[str] = []
    for t in tests:
        tp, tn, terr = _resolve_scoped(repo_root, ".", t)
        if terr or tp is None:
            return {"ok": False, "error": terr or f"Invalid test path '{t}'."}
        if not tn.endswith(".py") or not tp.is_file():
            return {"ok": False, "error": f"Test file '{tn}' does not exist or is not a .py file."}
        clean_tests.append(tn)

    diffs: dict[str, str] = {}
    base_hashes: dict[str, str | None] = {}
    contents: dict[str, str] = {}
    for raw, body in edits.items():
        target, norm, err = _resolve_scoped(repo_root, scope_rel, str(raw))
        if err or target is None:
            return {"ok": False, "error": err}
        if not isinstance(body, str):
            return {"ok": False, "error": f"Content for '{norm}' must be text."}
        if len(body.encode("utf-8")) > MAX_FILE_BYTES:
            return {"ok": False, "error": f"Content for '{norm}' exceeds {MAX_FILE_BYTES} bytes."}
        if target.exists() and not target.is_file():
            return {"ok": False, "error": f"'{norm}' is not a regular file."}
        before = target.read_text(encoding="utf-8", errors="replace") if target.exists() else ""
        base_hashes[norm] = sha256_text(before) if target.exists() else None
        contents[norm] = body
        diffs[norm] = _unified_diff(norm, before, body)
    if not any(diffs.values()):
        return {"ok": False, "error": "Patch makes no changes (identical to current files)."}
    return {
        "ok": True,
        "files": sorted(contents),
        "diffs": diffs,
        "base_sha256": base_hashes,
        "edits": contents,
        "test_paths": clean_tests,
        "scope": scope_rel,
    }


def apply_repo_patch(repo_root: Path, scope_rel: str, plan: dict[str, Any]) -> dict[str, Any]:
    """Apply a previously planned patch. Refuses (writes nothing) if any file changed since preview."""
    edits: dict[str, str] = plan.get("edits") or {}
    base: dict[str, str | None] = plan.get("base_sha256") or {}
    resolved: dict[str, Path] = {}
    for norm in edits:
        target, n2, err = _resolve_scoped(repo_root, scope_rel, norm)
        if err or target is None:
            return {"ok": False, "stale": False, "error": err}
        resolved[norm] = target
        current = sha256_text(target.read_text(encoding="utf-8", errors="replace")) if target.exists() else None
        if current != base.get(norm):
            return {
                "ok": False,
                "stale": True,
                "error": f"STALE_PATCH: '{norm}' changed after the diff was previewed; nothing was written. Re-submit.",
            }
    backups: dict[str, str | None] = {}
    written: list[str] = []
    try:
        for norm, target in resolved.items():
            backups[norm] = target.read_text(encoding="utf-8", errors="surrogateescape") if target.exists() else None
        for norm, target in resolved.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(edits[norm], encoding="utf-8")
            written.append(norm)
    except Exception as exc:  # noqa: BLE001 - restore then report
        rollback_repo_patch(repo_root, {"backups": backups, "files": written})
        return {"ok": False, "stale": False, "error": f"Write failed and was rolled back: {exc}"}
    return {
        "ok": True,
        "changed_files": sorted(written),
        "backups": backups,
        "after_sha256": {n: sha256_text(edits[n]) for n in written},
    }


def rollback_repo_patch(repo_root: Path, applied: dict[str, Any]) -> dict[str, Any]:
    root = repo_root.resolve()
    restored: list[str] = []
    for norm, old in (applied.get("backups") or {}).items():
        target = (root / norm).resolve()
        if not target.is_relative_to(root):
            continue
        if old is None:
            if target.exists():
                target.unlink()
        else:
            target.write_text(old, encoding="utf-8", errors="surrogateescape")
        restored.append(norm)
    return {"restored": sorted(restored)}


def check_python_ast(repo_root: Path, files: list[str]) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    checked: list[str] = []
    for norm in files:
        if not norm.endswith(".py"):
            continue
        checked.append(norm)
        try:
            ast.parse((repo_root / norm).read_text(encoding="utf-8"), filename=norm)
        except SyntaxError as exc:
            errors.append({"file": norm, "line": exc.lineno, "error": str(exc.msg)})
    if not checked:
        return {"status": "NOT RUN", "checked": [], "errors": []}
    return {"status": "FAIL" if errors else "PASS", "checked": checked, "errors": errors}


def _queue_safe_bootstrap_prefix() -> str:
    return (
        "import os, sys\n"
        "_repo = os.path.abspath(sys.argv[1])\n"
        "_parent = os.path.dirname(_repo)\n"
        "_orig_sys_path = list(sys.path)\n"
        "sys.path[:] = [p for p in _orig_sys_path if p not in ('', '.') and os.path.abspath(p) not in (_repo, _parent)]\n"
        "import queue as _stdlib_queue\n"
        "_q_dir = os.path.join(_repo, 'queue')\n"
        "if os.path.isdir(_q_dir):\n"
        "    _q_paths = list(getattr(_stdlib_queue, '__path__', []))\n"
        "    if _q_dir not in _q_paths:\n"
        "        _q_paths.append(_q_dir)\n"
        "    _stdlib_queue.__path__ = _q_paths\n"
        "    _stdlib_queue.__package__ = 'queue'\n"
    )


def _run_repo_tests_stdlib(repo_root: Path, test_paths: list[str]) -> dict[str, Any]:
    """Run unittest.TestCase subclasses and standalone test_* functions via pure Python 3.11 stdlib."""
    runner_code = (
        _queue_safe_bootstrap_prefix()
        + "import importlib.util, inspect, traceback, unittest\n"
        + "from pathlib import Path\n"
        + "os.chdir(_repo)\n"
        + "sys.path[:] = _orig_sys_path\n"
        + "if _repo not in sys.path:\n"
        + "    sys.path.insert(0, _repo)\n"
        + "root = Path(_repo)\n"
        + "tests_run = 0\n"
        + "failures = []\n"
        + "loader = unittest.TestLoader()\n"
        + "for rel in sys.argv[2:]:\n"
        + "    fpath = (root / rel).resolve()\n"
        + "    mod_name = '_zyrquen_repo_test_' + str(abs(hash(rel)))\n"
        + "    spec = importlib.util.spec_from_file_location(mod_name, fpath)\n"
        + "    if spec is None or spec.loader is None:\n"
        + "        failures.append(f'Cannot load {rel}')\n"
        + "        continue\n"
        + "    mod = importlib.util.module_from_spec(spec)\n"
        + "    try:\n"
        + "        spec.loader.exec_module(mod)\n"
        + "    except Exception:\n"
        + "        failures.append(traceback.format_exc())\n"
        + "        continue\n"
        + "    suite = loader.loadTestsFromModule(mod)\n"
        + "    if suite.countTestCases() > 0:\n"
        + "        res = unittest.TextTestRunner(verbosity=0).run(suite)\n"
        + "        tests_run += res.testsRun\n"
        + "        for tc, tb in res.failures + res.errors:\n"
        + "            failures.append(f'{tc}: {tb}')\n"
        + "    for name, fn in inspect.getmembers(mod, inspect.isfunction):\n"
        + "        if not name.startswith('test_') or fn.__module__ != mod.__name__:\n"
        + "            continue\n"
        + "        tests_run += 1\n"
        + "        try:\n"
        + "            fn()\n"
        + "        except Exception:\n"
        + "            failures.append(f'{rel}::{name}\\n' + traceback.format_exc())\n"
        + "print(f'ZYRQUEN_STDLIB_TESTS_RUN={tests_run} FAILURES={len(failures)}')\n"
        + "for f in failures:\n"
        + "    print(f, file=sys.stderr)\n"
        + "if failures:\n"
        + "    sys.exit(1)\n"
        + "if tests_run == 0:\n"
        + "    sys.exit(5)\n"
    )
    resolved_root = repo_root.resolve()
    cmd = [sys.executable, "-B", "-c", runner_code, str(resolved_root), *test_paths]
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(resolved_root.parent),
            capture_output=True,
            text=True,
            timeout=TEST_TIMEOUT_S,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "FAIL",
            "returncode": None,
            "exit_code": None,
            "command": f"python3 stdlib-runner {' '.join(test_paths)}",
            "stdout": "",
            "stderr": f"TIMEOUT after {TEST_TIMEOUT_S}s",
            "tail": f"TIMEOUT after {TEST_TIMEOUT_S}s",
            "timestamp": _now_iso(),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "BLOCKED",
            "returncode": None,
            "exit_code": None,
            "command": f"python3 stdlib-runner {' '.join(test_paths)}",
            "stdout": "",
            "stderr": f"runner error: {exc}",
            "tail": f"runner error: {exc}",
            "timestamp": _now_iso(),
        }
    out = (proc.stdout or "") + (proc.stderr or "")
    status = "PASS" if proc.returncode == 0 else ("BLOCKED" if proc.returncode in (4, 5) else "FAIL")
    return {
        "status": status,
        "returncode": proc.returncode,
        "exit_code": proc.returncode,
        "command": f"python3 stdlib-runner {' '.join(test_paths)}",
        "stdout": (proc.stdout or "")[-4000:],
        "stderr": (proc.stderr or "")[-4000:],
        "tail": "\n".join(out.strip().splitlines()[-35:]),
        "timestamp": _now_iso(),
    }


def _pytest_queue_safe_bootstrap() -> str:
    return (
        _queue_safe_bootstrap_prefix()
        + "import pytest\n"
        + "os.chdir(_repo)\n"
        + "sys.path[:] = _orig_sys_path\n"
        + "if _repo not in sys.path:\n"
        + "    sys.path.insert(0, _repo)\n"
        + "raise SystemExit(pytest.main(['-q', '--no-header', '-p', 'no:cacheprovider', *sys.argv[2:]]))\n"
    )


def discover_repo_tests(repo_root: Path, scope_rel: str = ".") -> list[str]:
    """Discover real Python test files in repository without mutating anything."""
    root = repo_root.resolve()
    base = root if scope_rel in {".", ""} else (root / scope_rel).resolve()
    if not base.exists() or not base.is_relative_to(root):
        base = root
    found: list[str] = []
    search_bases = [base]
    if base != root:
        search_bases.append(root)
    seen: set[str] = set()
    for sb in search_bases:
        for p in sorted(sb.rglob("*.py")):
            rel = p.relative_to(root)
            if any(part in PROTECTED_TOP_DIRS or part in {".venv", "venv", "dist", "build"} for part in rel.parts):
                continue
            name = p.name
            if name.startswith("test_") or name.endswith("_test.py"):
                pos = rel.as_posix()
                if pos not in seen:
                    seen.add(pos)
                    found.append(pos)
                    if len(found) >= 25:
                        return found
    return found


def run_repo_tests(repo_root: Path, test_paths: list[str]) -> dict[str, Any]:
    """Run the named tests with pytest (or Python 3.11 stdlib runner if pytest is unavailable). Never fakes PASS."""
    if not test_paths:
        return {
            "status": "NOT RUN",
            "returncode": None,
            "exit_code": None,
            "command": "",
            "stdout": "",
            "stderr": "No test paths provided.",
            "tail": "No test paths provided.",
            "timestamp": _now_iso(),
        }
    if importlib.util.find_spec("pytest") is None:
        return _run_repo_tests_stdlib(repo_root, test_paths)
    resolved_root = repo_root.resolve()
    display_cmd = ["pytest", "-q", "--no-header", "-p", "no:cacheprovider", *test_paths]
    cmd = [sys.executable, "-B", "-c", _pytest_queue_safe_bootstrap(), str(resolved_root), *test_paths]
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    # Prevent external global pytest11 plugins (e.g. langsmith/urllib3) from importing stdlib
    # modules before test collection and colliding with local workspace package names.
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(resolved_root.parent),
            capture_output=True,
            text=True,
            timeout=TEST_TIMEOUT_S,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "FAIL",
            "returncode": None,
            "exit_code": None,
            "command": " ".join(display_cmd),
            "stdout": "",
            "stderr": f"TIMEOUT after {TEST_TIMEOUT_S}s",
            "tail": f"TIMEOUT after {TEST_TIMEOUT_S}s",
            "timestamp": _now_iso(),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "BLOCKED",
            "returncode": None,
            "exit_code": None,
            "command": " ".join(display_cmd),
            "stdout": "",
            "stderr": f"runner error: {exc}",
            "tail": f"runner error: {exc}",
            "timestamp": _now_iso(),
        }
    out = (proc.stdout or "") + (proc.stderr or "")
    # pytest exit codes: 0 ok, 5 = no tests collected (not a pass)
    status = "PASS" if proc.returncode == 0 else ("BLOCKED" if proc.returncode in (4, 5) else "FAIL")
    return {
        "status": status,
        "returncode": proc.returncode,
        "exit_code": proc.returncode,
        "command": " ".join(display_cmd),
        "stdout": (proc.stdout or "")[-4000:],
        "stderr": (proc.stderr or "")[-4000:],
        "tail": "\n".join(out.strip().splitlines()[-35:]),
        "timestamp": _now_iso(),
    }

def repository_preflight(
    raw_path: str | Path | None,
    *,
    require_git: bool = True,
    require_clean: bool = True,
    allow_detached: bool = False,
    expected_branch: str | None = None,
) -> dict[str, Any]:
    """Return one fail-closed contract before planning or applying a patch."""
    repo_root, path_error = validate_repository_path(raw_path)
    if path_error or repo_root is None:
        return {
            "ok": False,
            "status": "BLOCKED",
            "blockers": [path_error or "Invalid repository path."],
            "context": {"ok": False, "error": path_error or "Invalid repository path."},
        }

    context = capture_repo_context(repo_root)
    blockers: list[str] = []
    if not context.get("ok"):
        blockers.append(str(context.get("error") or "Unable to capture repository context."))
    if require_git and not context.get("has_git"):
        blockers.append("GIT_REQUIRED: repository is not a Git working tree.")
    if require_git and context.get("head") in {None, "NO_GIT_HEAD", "UNBORN_HEAD"}:
        blockers.append("GIT_HEAD_REQUIRED: repository has no committed HEAD.")
    if require_git and not allow_detached and context.get("branch") == "HEAD":
        blockers.append("DETACHED_HEAD: a named branch is required by policy.")
    if require_clean and context.get("dirty"):
        dirty_files = ", ".join(context.get("dirty_files") or [])
        blockers.append(f"DIRTY_WORKTREE: working tree contains uncommitted changes ({dirty_files}).")
    if expected_branch and context.get("branch") != expected_branch:
        blockers.append(
            f"BRANCH_MISMATCH: expected '{expected_branch}', got '{context.get('branch')}'."
        )

    return {
        "ok": not blockers,
        "status": "PASS" if not blockers else "BLOCKED",
        "blockers": blockers,
        "context": context,
        "policy": {
            "require_git": require_git,
            "require_clean": require_clean,
            "allow_detached": allow_detached,
            "expected_branch": expected_branch,
        },
    }


@contextmanager
def isolated_repo_worktree(
    raw_path: str | Path | None,
    *,
    parent_dir: str | Path | None = None,
    require_clean: bool = True,
    allow_detached: bool = False,
) -> Iterator[dict[str, Any]]:
    """Create and remove a disposable detached worktree around a repair run."""
    preflight = repository_preflight(
        raw_path,
        require_git=True,
        require_clean=require_clean,
        allow_detached=allow_detached,
    )
    if not preflight["ok"]:
        yield {"ok": False, "status": "BLOCKED", "preflight": preflight}
        return

    source = Path(preflight["context"]["repo_path"]).resolve()
    worktree = Path(tempfile.mkdtemp(prefix="zyrquen-repair-wt-", dir=str(parent_dir) if parent_dir else None))
    worktree.rmdir()
    added = False
    try:
        proc = _run_git(source, "worktree", "add", "--detach", str(worktree), preflight["context"]["head"])
        if proc is None or proc.returncode != 0:
            message = (proc.stderr if proc is not None else "git command failed").strip()
            yield {
                "ok": False,
                "status": "BLOCKED",
                "preflight": preflight,
                "error": f"ISOLATED_WORKTREE_CREATE_FAILED: {message}",
            }
            return
        added = True
        yield {
            "ok": True,
            "status": "READY",
            "path": str(worktree),
            "source_context": preflight["context"],
            "context": capture_repo_context(worktree),
        }
    finally:
        if added:
            _run_git(source, "worktree", "remove", "--force", str(worktree))
        if worktree.exists():
            shutil.rmtree(worktree, ignore_errors=True)


def verify_repo_patch_in_isolated_worktree(
    raw_path: str | Path | None,
    scope_rel: str,
    plan: dict[str, Any],
    *,
    require_clean: bool = True,
) -> dict[str, Any]:
    """Apply and test a planned patch without writing the source repository."""
    preflight = repository_preflight(raw_path, require_git=True, require_clean=require_clean)
    if not preflight["ok"]:
        return {"ok": False, "status": "BLOCKED", "preflight": preflight}

    with isolated_repo_worktree(raw_path, require_clean=require_clean) as isolated:
        if not isolated.get("ok"):
            return {"ok": False, "status": "BLOCKED", "preflight": preflight, "isolated": isolated}
        worktree = Path(isolated["path"])
        applied = apply_repo_patch(worktree, scope_rel, plan)
        if not applied.get("ok"):
            return {
                "ok": False,
                "status": "BLOCKED" if applied.get("stale") else "FAIL",
                "preflight": preflight,
                "isolated": isolated,
                "patch": applied,
                "ast": {"status": "NOT RUN"},
                "tests": {"status": "NOT RUN"},
            }
        ast_result = check_python_ast(worktree, applied.get("changed_files", []))
        if ast_result.get("status") == "FAIL":
            return {
                "ok": False,
                "status": "FAIL",
                "preflight": preflight,
                "isolated": isolated,
                "patch": applied,
                "ast": ast_result,
                "tests": {"status": "NOT RUN"},
            }
        tests = run_repo_tests(worktree, list(plan.get("test_paths") or []))
        passed = tests.get("status") == "PASS"
        return {
            "ok": passed,
            "status": "PASS" if passed else tests.get("status", "FAIL"),
            "preflight": preflight,
            "isolated": isolated,
            "patch": applied,
            "ast": ast_result,
            "tests": tests,
        }
