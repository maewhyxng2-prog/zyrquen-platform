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
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any

MAX_FILES = 20
MAX_FILE_BYTES = 512 * 1024
TEST_TIMEOUT_S = 180

# Never writable through the agent, whatever the approval says.
PROTECTED_TOP_DIRS = frozenset({
    ".git", ".github", "node_modules", "data", "checkpoints", "model_registry",
    "datasets", "__pycache__",
})
PROTECTED_SUFFIXES = (".gz", ".pt", ".pth", ".ckpt", ".safetensors", ".db", ".sqlite", ".sqlite3", ".pem", ".key")
PROTECTED_NAMES = frozenset({"package-lock.json", "bun.lock"})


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
            "command": f"python3 stdlib-runner {' '.join(test_paths)}",
            "tail": f"TIMEOUT after {TEST_TIMEOUT_S}s",
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "BLOCKED",
            "returncode": None,
            "command": f"python3 stdlib-runner {' '.join(test_paths)}",
            "tail": f"runner error: {exc}",
        }
    out = (proc.stdout or "") + (proc.stderr or "")
    status = "PASS" if proc.returncode == 0 else ("BLOCKED" if proc.returncode in (4, 5) else "FAIL")
    return {
        "status": status,
        "returncode": proc.returncode,
        "command": f"python3 stdlib-runner {' '.join(test_paths)}",
        "tail": "\n".join(out.strip().splitlines()[-35:]),
    }


def _pytest_queue_safe_bootstrap() -> str:
    return (
        _queue_safe_bootstrap_prefix()
        + "import pytest\n"
        + "os.chdir(_repo)\n"
        + "sys.path[:] = _orig_sys_path\n"
        + "if _repo not in sys.path:\n"
        + "    sys.path.insert(0, _repo)\n"
        + "raise SystemExit(pytest.main(['-q', '-x', '--no-header', '-p', 'no:cacheprovider', *sys.argv[2:]]))\n"
    )


def run_repo_tests(repo_root: Path, test_paths: list[str]) -> dict[str, Any]:
    """Run the named tests with pytest (or Python 3.11 stdlib runner if pytest is unavailable). Never fakes PASS."""
    if importlib.util.find_spec("pytest") is None:
        return _run_repo_tests_stdlib(repo_root, test_paths)
    resolved_root = repo_root.resolve()
    display_cmd = ["pytest", "-q", "-x", "--no-header", "-p", "no:cacheprovider", *test_paths]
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
        return {"status": "FAIL", "returncode": None, "command": " ".join(display_cmd), "tail": f"TIMEOUT after {TEST_TIMEOUT_S}s"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "BLOCKED", "returncode": None, "command": " ".join(display_cmd), "tail": f"runner error: {exc}"}
    out = (proc.stdout or "") + (proc.stderr or "")
    # pytest exit codes: 0 ok, 5 = no tests collected (not a pass)
    status = "PASS" if proc.returncode == 0 else ("BLOCKED" if proc.returncode in (4, 5) else "FAIL")
    return {
        "status": status,
        "returncode": proc.returncode,
        "command": " ".join(display_cmd),
        "tail": "\n".join(out.strip().splitlines()[-35:]),
    }
