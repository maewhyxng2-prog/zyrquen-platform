#!/usr/bin/env python3
"""ZYRQUEN Ω∞ Self-Repair Training Pack.

This module is intentionally fail-closed. It mines only evidence-backed repair
pairs from real git history, isolates per-repository virtual environments and
PYTHONPATH (`src/` + package roots), filters test-only commits during candidate
selection while preserving the full test suite during post-repair verification,
and enforces the 6-state verification contract:
  TEST_BEFORE, TEST_AFTER, PASS, FAIL, BLOCKED, UNVERIFIED.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import venv
from pathlib import Path
from typing import Any, Iterable

SCHEMA = "zyrquen.omega.self-repair-training.v1"
MAX_CONTEXT = 256

_IGNORED_WALK_DIRS = frozenset({
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "dist",
    "build",
    ".eggs",
})

_TEST_DIR_NAMES = frozenset({"test", "tests", "__tests__"})


def canonical_sha(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(
    args: list[str],
    cwd: Path | None = None,
    timeout: int = 60,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
    )


def _git(repo: Path, *args: str, timeout: int = 60) -> str:
    p = _run(["git", *args], cwd=repo, timeout=timeout)
    if p.returncode:
        raise RuntimeError(f"git failed in {repo}: {p.stderr.strip()[:500]}")
    return p.stdout.strip()


def _is_test_file(rel_path: str) -> bool:
    """Identify test files strictly without misclassifying library files like src/click/testing.py."""
    norm = str(rel_path or "").replace("\\", "/").strip("/")
    if not norm:
        return False
    parts = [p.lower() for p in norm.split("/") if p]
    name = parts[-1]
    if not name.endswith(".py"):
        return False
    if any(seg in _TEST_DIR_NAMES for seg in parts[:-1]):
        return True
    if name == "conftest.py" or name.startswith("test_") or name.endswith("_test.py"):
        return True
    return False


def detect_python_paths(snapshot_dir: str | Path) -> list[str]:
    """Auto-detect src/ and package roots inside a repository snapshot for PYTHONPATH."""
    root = Path(snapshot_dir).resolve()
    paths: list[str] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        if p.is_dir():
            s = str(p.resolve())
            if s not in seen:
                seen.add(s)
                paths.append(s)

    for candidate in (root / "src", root / "lib", root / "python", root):
        _add(candidate)

    # Check immediate subdirs containing an __init__.py package inside src/ or root
    for base in (root / "src", root):
        if not base.is_dir():
            continue
        try:
            for child in sorted(base.iterdir()):
                if child.is_dir() and child.name not in _IGNORED_WALK_DIRS and (child / "__init__.py").is_file():
                    _add(base)
        except OSError:
            pass
    return paths


def discover_test_targets(snapshot_dir: str | Path) -> dict[str, Any]:
    root = Path(snapshot_dir).resolve()
    test_files: list[str] = []
    impl_files: list[str] = []
    for cur_root, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _IGNORED_WALK_DIRS and not d.endswith(".egg-info"))
        for fname in sorted(files):
            if not fname.endswith(".py"):
                continue
            fpath = Path(cur_root) / fname
            rel = str(fpath.relative_to(root)).replace("\\", "/")
            if _is_test_file(rel):
                test_files.append(rel)
            else:
                impl_files.append(rel)
    return {
        "test_files": test_files,
        "impl_files": impl_files,
        "test_files_count": len(test_files),
        "impl_files_count": len(impl_files),
    }


def inspect_repo_environment(repo_path: str | Path) -> dict[str, Any]:
    """Read-only environment inspection for a repository (venv, PYTHONPATH, tests, package layout)."""
    root = Path(repo_path).resolve()
    if not root.exists():
        return {"ok": False, "ready": False, "error": f"Repository path does not exist: {root}"}

    py_paths = detect_python_paths(root)
    src_detected = (root / "src").is_dir()
    discovered = discover_test_targets(root)

    venv_candidates = [root / ".venv", root / "venv"]
    venv_path = next((str(v) for v in venv_candidates if (v / "bin" / "python").exists() or (v / "Scripts" / "python.exe").exists()), None)

    req_files = sorted(
        str(p.name)
        for p in root.glob("requirements*.txt")
        if p.is_file()
    )
    pyproject_present = (root / "pyproject.toml").is_file()
    setup_py_present = (root / "setup.py").is_file()

    rel_py_paths: list[str] = []
    for p in py_paths:
        try:
            rel = str(Path(p).relative_to(root))
            rel_py_paths.append("." if rel == "." else rel)
        except ValueError:
            rel_py_paths.append(p)

    return {
        "ok": True,
        "ready": bool(discovered["test_files_count"] > 0 and py_paths),
        "repo_path": str(root),
        "src_detected": src_detected,
        "pythonpath_entries": rel_py_paths,
        "venv_detected": venv_path is not None,
        "venv_path": venv_path,
        "pyproject_present": pyproject_present,
        "setup_py_present": setup_py_present,
        "requirements_files": req_files,
        "test_files_count": discovered["test_files_count"],
        "impl_files_count": discovered["impl_files_count"],
        "sample_test_files": discovered["test_files"][:12],
    }


def _venv_python_path(venv_dir: Path) -> Path:
    unix_py = venv_dir / "bin" / "python"
    if unix_py.exists():
        return unix_py
    win_py = venv_dir / "Scripts" / "python.exe"
    if win_py.exists():
        return win_py
    return unix_py


def prepare_repo_environment(
    repo: Path,
    *,
    venv_dir: Path | None = None,
    isolate_venv: bool = True,
    install_deps: bool = False,
    setup_command: str | None = None,
    timeout: int = 300,
) -> dict[str, Any]:
    """Prepare isolated per-repo venv + PYTHONPATH + dependencies (fail-closed if setup fails)."""
    py_paths = detect_python_paths(repo)
    discovered = discover_test_targets(repo)
    base_info = {
        "repo": str(repo),
        "python_paths": py_paths,
        "src_detected": (repo / "src").is_dir(),
        "test_files_count": discovered["test_files_count"],
        "impl_files_count": discovered["impl_files_count"],
        "isolate_venv": bool(isolate_venv),
    }

    if not isolate_venv:
        return {
            **base_info,
            "ok": True,
            "env_status": "READY",
            "python_executable": sys.executable,
            "venv_dir": None,
        }

    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", repo.name or "repo")[:48]
    target_venv = Path(venv_dir).resolve() if venv_dir else (Path(tempfile.gettempdir()) / "zyrquen_repo_venvs" / f"{slug}_{canonical_sha(str(repo))[:8]}")
    try:
        target_venv.parent.mkdir(parents=True, exist_ok=True)
        py_bin = _venv_python_path(target_venv)
        if not py_bin.exists():
            builder = venv.EnvBuilder(with_pip=install_deps or bool(setup_command), clear=False, symlinks=True)
            builder.create(str(target_venv))
            py_bin = _venv_python_path(target_venv)
        if not py_bin.exists():
            return {
                **base_info,
                "ok": False,
                "env_status": "BLOCKED",
                "reason": "VENV_PYTHON_MISSING",
                "venv_dir": str(target_venv),
                "error": f"Virtual environment created at {target_venv} but python binary missing.",
            }

        if setup_command:
            cmd = shlex.split(setup_command)
            p = _run(cmd, cwd=repo, timeout=timeout, env={**os.environ, "VIRTUAL_ENV": str(target_venv), "PATH": f"{py_bin.parent}{os.pathsep}{os.environ.get('PATH', '')}"})
            if p.returncode != 0:
                return {
                    **base_info,
                    "ok": False,
                    "env_status": "BLOCKED",
                    "reason": "SETUP_COMMAND_FAILED",
                    "venv_dir": str(target_venv),
                    "error": f"Setup command failed (exit {p.returncode}): {(p.stderr or p.stdout)[-600:]}",
                }
        elif install_deps:
            env = {**os.environ, "VIRTUAL_ENV": str(target_venv), "PATH": f"{py_bin.parent}{os.pathsep}{os.environ.get('PATH', '')}"}
            if (repo / "pyproject.toml").is_file() or (repo / "setup.py").is_file():
                p = _run([str(py_bin), "-m", "pip", "install", "--no-build-isolation", "-e", "."], cwd=repo, timeout=timeout, env=env)
                if p.returncode != 0:
                    return {
                        **base_info,
                        "ok": False,
                        "env_status": "BLOCKED",
                        "reason": "PIP_INSTALL_FAILED",
                        "venv_dir": str(target_venv),
                        "error": f"Editable install failed: {(p.stderr or p.stdout)[-600:]}",
                    }
            for req in sorted(repo.glob("requirements*.txt")):
                p = _run([str(py_bin), "-m", "pip", "install", "-r", str(req)], cwd=repo, timeout=timeout, env=env)
                if p.returncode != 0:
                    return {
                        **base_info,
                        "ok": False,
                        "env_status": "BLOCKED",
                        "reason": "REQUIREMENTS_INSTALL_FAILED",
                        "venv_dir": str(target_venv),
                        "error": f"Requirements install failed for {req.name}: {(p.stderr or p.stdout)[-600:]}",
                    }

        return {
            **base_info,
            "ok": True,
            "env_status": "READY",
            "python_executable": str(py_bin),
            "venv_dir": str(target_venv),
        }
    except Exception as exc:
        return {
            **base_info,
            "ok": False,
            "env_status": "BLOCKED",
            "reason": "VENV_PREPARATION_ERROR",
            "venv_dir": str(target_venv),
            "error": str(exc),
        }


def _rewrite_command_for_env(command: list[str], python_executable: str | None) -> list[str]:
    if not command or not python_executable:
        return list(command)
    head = Path(command[0]).name.lower()
    if head in {"python", "python3", "python3.11"}:
        return [python_executable, *command[1:]]
    if head in {"pytest", "py.test"}:
        return [python_executable, "-m", "pytest", *command[1:]]
    return list(command)


def _parse_test_counts(stdout: str, stderr: str) -> dict[str, int]:
    """Extract executed/passed/failed/error/skipped test counts from pytest or unittest output."""
    text = f"{stdout or ''}\n{stderr or ''}"
    counts = {"tests_ran": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0}

    # Unittest format: "Ran 12 tests in 0.015s"
    m_uni = re.search(r"Ran\s+(\d+)\s+tests?\s+in\s+[\d.]+s", text)
    if m_uni:
        ran = int(m_uni.group(1))
        counts["tests_ran"] = ran
        m_fail = re.search(r"failures=(\d+)", text)
        m_err = re.search(r"errors=(\d+)", text)
        m_skip = re.search(r"skipped=(\d+)", text)
        fails = int(m_fail.group(1)) if m_fail else 0
        errs = int(m_err.group(1)) if m_err else 0
        skips = int(m_skip.group(1)) if m_skip else 0
        counts["failed"] = fails
        counts["errors"] = errs
        counts["skipped"] = skips
        counts["passed"] = max(0, ran - fails - errs - skips)
        return counts

    # Pytest summary counters
    for key, pat in (
        ("passed", r"(\d+)\s+passed\b"),
        ("failed", r"(\d+)\s+failed\b"),
        ("errors", r"(\d+)\s+errors?\b"),
        ("skipped", r"(\d+)\s+skipped\b"),
    ):
        matches = re.findall(pat, text)
        if matches:
            counts[key] = int(matches[-1])

    executed = counts["passed"] + counts["failed"] + counts["errors"]
    if executed > 0:
        counts["tests_ran"] = executed
        return counts

    # Pytest collection fallback: "collected N items" (0 ran -> stays 0 if none executed)
    if re.search(r"no tests ran|collected 0 items", text, re.IGNORECASE):
        counts["tests_ran"] = 0
    return counts


def authorization_snapshot(*, requested_context: int, require_gpu: bool = True, env: dict[str, str] | None = None) -> dict[str, Any]:
    e = env or os.environ
    ticket = str(e.get("ZYRQUEN_TRAINING_TICKET", "")).strip()
    admin = str(e.get("ZYRQUEN_ADMIN_APPROVED", "")).strip().lower() == "true"
    merged = str(e.get("ZYRQUEN_PR_MERGED", "")).strip().lower() == "true"
    context_ok = int(requested_context) <= MAX_CONTEXT
    gpu_available = False
    gpu_detail = "not checked"
    if require_gpu:
        try:
            import torch  # type: ignore
            gpu_available = bool(torch.cuda.is_available())
            gpu_detail = str(torch.cuda.get_device_name(0)) if gpu_available else "CUDA unavailable"
        except Exception as exc:
            gpu_detail = f"GPU check unavailable: {exc}"
    else:
        gpu_available, gpu_detail = True, "GPU not required (explicit CPU)"
    checks = {
        "pr_merged": merged,
        "training_ticket_present": bool(ticket),
        "admin_approved": admin,
        "context_within_governance": context_ok,
        "gpu_available": gpu_available,
    }
    return {
        "status": "AUTHORIZED" if all(checks.values()) else "BLOCKED",
        "checks": checks,
        "ticket": ticket or None,
        "requested_context": int(requested_context),
        "max_context": MAX_CONTEXT,
        "gpu_detail": gpu_detail,
    }


def _archive(repo: Path, commit: str, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    p1 = subprocess.Popen(["git", "archive", "--format=tar", commit], cwd=repo, stdout=subprocess.PIPE)
    p2 = subprocess.Popen(["tar", "-xf", "-", "-C", str(target)], stdin=p1.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert p1.stdout is not None
    p1.stdout.close()
    _, err = p2.communicate(timeout=120)
    rc = p1.wait()
    if rc or p2.returncode:
        raise RuntimeError(f"could not archive {commit}: {err[:400]}")


def verify_commit_pair(
    repo: Path,
    parent: str,
    child: str,
    test_command: str,
    timeout: int = 120,
    *,
    python_executable: str | None = None,
    venv_dir: Path | None = None,
) -> dict[str, Any]:
    raw_command = shlex.split(test_command)
    if not raw_command:
        return {
            "verified": False,
            "status": "BLOCKED",
            "reason": "missing_test_command",
            "test_before_count": 0,
            "test_after_count": 0,
            "regression_detected": False,
            "results": {},
        }
    command = _rewrite_command_for_env(raw_command, python_executable)

    with tempfile.TemporaryDirectory(prefix="zyrquen_pair_") as td:
        root = Path(td)
        before, after = root / "before", root / "after"
        _archive(repo, parent, before)
        _archive(repo, child, after)
        results: dict[str, Any] = {}
        for label, cwd in (("before", before), ("after", after)):
            py_paths = detect_python_paths(cwd)
            sub_env = dict(os.environ)
            existing_pp = sub_env.get("PYTHONPATH", "")
            sub_env["PYTHONPATH"] = os.pathsep.join(py_paths + ([existing_pp] if existing_pp else []))
            if venv_dir is not None:
                sub_env["VIRTUAL_ENV"] = str(venv_dir)
                bin_dir = (venv_dir / "bin") if (venv_dir / "bin").exists() else (venv_dir / "Scripts")
                sub_env["PATH"] = f"{bin_dir}{os.pathsep}{sub_env.get('PATH', '')}"
            try:
                p = _run(command, cwd=cwd, timeout=timeout, env=sub_env)
                parsed = _parse_test_counts(p.stdout, p.stderr)
                results[label] = {
                    "returncode": p.returncode,
                    "passed": p.returncode == 0 and parsed["tests_ran"] > 0 and parsed["failed"] == 0 and parsed["errors"] == 0,
                    "tests_ran": parsed["tests_ran"],
                    "tests_passed": parsed["passed"],
                    "tests_failed": parsed["failed"],
                    "tests_errors": parsed["errors"],
                    "tests_skipped": parsed["skipped"],
                    "pythonpath": py_paths,
                    "stdout": p.stdout[-4000:],
                    "stderr": p.stderr[-4000:],
                }
            except subprocess.TimeoutExpired:
                results[label] = {
                    "returncode": None,
                    "passed": False,
                    "timed_out": True,
                    "tests_ran": 0,
                    "tests_passed": 0,
                    "tests_failed": 0,
                    "tests_errors": 0,
                    "tests_skipped": 0,
                    "pythonpath": py_paths,
                }
            except FileNotFoundError as exc:
                results[label] = {
                    "returncode": None,
                    "passed": False,
                    "blocked_error": str(exc),
                    "tests_ran": 0,
                    "tests_passed": 0,
                    "tests_failed": 0,
                    "tests_errors": 0,
                    "tests_skipped": 0,
                    "pythonpath": py_paths,
                }

        b = results["before"]
        a = results["after"]
        test_before = int(b.get("tests_ran") or 0)
        test_after = int(a.get("tests_ran") or 0)
        before_blocked = bool(b.get("timed_out") or b.get("blocked_error") or b.get("returncode") in {2, 3, 4, 127})
        after_blocked = bool(a.get("timed_out") or a.get("blocked_error") or a.get("returncode") in {2, 3, 4, 127})

        # Determine regression carefully: after still has failed/error tests, or passes fewer tests than before ran
        regression_detected = bool(a.get("tests_failed", 0) > 0 or a.get("tests_errors", 0) > 0 or (test_before > 0 and test_after < test_before))

        if before_blocked or after_blocked:
            status = "BLOCKED"
            verified = False
            reason = "test_collection_or_environment_blocked"
        elif test_after == 0 or test_before == 0:
            status = "UNVERIFIED"
            verified = False
            reason = "no_tests_executed_after_edit" if test_after == 0 else "no_tests_executed_before_edit"
        elif (not b["passed"]) and a["passed"] and not regression_detected:
            status = "PASS"
            verified = True
            reason = "before_failed_and_after_passed_zero_regression"
        else:
            status = "FAIL"
            verified = False
            if b["passed"]:
                reason = "before_already_passed_not_a_bug_fix"
            elif regression_detected:
                reason = "after_has_failing_tests_or_regression"
            else:
                reason = "after_did_not_pass"

        return {
            "verified": verified,
            "status": status,
            "reason": reason,
            "test_before_count": test_before,
            "test_after_count": test_after,
            "before_passed": bool(b.get("passed")),
            "after_passed": bool(a.get("passed")),
            "regression_detected": regression_detected,
            "test_command": command,
            "results": results,
        }


def mine_repository(
    repo_path: str | Path,
    *,
    test_command: str,
    max_commits: int = 50,
    timeout: int = 120,
    isolate_venv: bool = False,
    venv_dir: str | Path | None = None,
    install_deps: bool = False,
    setup_command: str | None = None,
) -> dict[str, Any]:
    repo = Path(repo_path).resolve()
    if not (repo / ".git").exists():
        raise ValueError(f"not a git repository: {repo}")

    env_prep = prepare_repo_environment(
        repo,
        venv_dir=Path(venv_dir) if venv_dir else None,
        isolate_venv=isolate_venv,
        install_deps=install_deps,
        setup_command=setup_command,
        timeout=max(timeout, 120),
    )
    if not env_prep.get("ok"):
        return {
            "repo": str(repo),
            "status": "BLOCKED",
            "commits_seen": 0,
            "candidate_commits": 0,
            "filtered_test_only_commits": 0,
            "test_before_total": 0,
            "test_after_total": 0,
            "verified_pairs": [],
            "verification_attempts": [],
            "environment": env_prep,
        }

    commits = _git(repo, "rev-list", "--max-count", str(max_commits), "--all").splitlines()
    pairs: list[dict[str, Any]] = []
    attempts: list[dict[str, Any]] = []
    examined = 0
    filtered_test_only = 0
    test_before_total = 0
    test_after_total = 0

    py_exec = env_prep.get("python_executable")
    prepared_venv = Path(env_prep["venv_dir"]) if env_prep.get("venv_dir") else None

    for child in commits:
        parents = _git(repo, "rev-list", "--parents", "-n", "1", child).split()
        if len(parents) < 2:
            continue
        parent = parents[1]
        changed = _git(repo, "diff", "--name-only", parent, child).splitlines()
        py_changed = [p for p in changed if p.endswith(".py")]
        if not py_changed:
            continue
        # Candidate filter: ignore test-only commits so we mine real implementation fixes,
        # while verify_commit_pair still archives and runs the FULL test suite!
        impl_changed = [p for p in py_changed if not _is_test_file(p)]
        if not impl_changed:
            filtered_test_only += 1
            continue

        examined += 1
        verification = verify_commit_pair(
            repo,
            parent,
            child,
            test_command,
            timeout,
            python_executable=py_exec,
            venv_dir=prepared_venv,
        )
        test_before_total += int(verification.get("test_before_count") or 0)
        test_after_total += int(verification.get("test_after_count") or 0)
        attempts.append({
            "parent_commit": parent,
            "child_commit": child,
            "changed_files": impl_changed,
            "all_py_changed": py_changed,
            "verification": verification,
        })
        if not verification.get("verified"):
            continue
        diff = _git(repo, "diff", "--binary", parent, child, "--", *impl_changed)
        pair = {
            "schema": "zyrquen.verified-repair-pair.v1",
            "repo": str(repo),
            "parent_commit": parent,
            "child_commit": child,
            "changed_files": impl_changed,
            "all_py_changed": py_changed,
            "diff": diff,
            "diff_sha256": hashlib.sha256(diff.encode()).hexdigest(),
            "verification": verification,
        }
        pair["pair_sha256"] = canonical_sha({k: pair[k] for k in ("repo", "parent_commit", "child_commit", "changed_files", "diff_sha256")})
        pairs.append(pair)

    overall_status = (
        "PASS"
        if pairs
        else ("BLOCKED" if any(a["verification"].get("status") == "BLOCKED" for a in attempts)
              else ("UNVERIFIED" if not attempts or any(a["verification"].get("status") == "UNVERIFIED" for a in attempts) else "FAIL"))
    )

    return {
        "repo": str(repo),
        "status": overall_status,
        "commits_seen": len(commits),
        "candidate_commits": examined,
        "filtered_test_only_commits": filtered_test_only,
        "test_before_total": test_before_total,
        "test_after_total": test_after_total,
        "verified_pairs": pairs,
        "verification_attempts": attempts,
        "environment": env_prep,
    }


def split_pairs(pairs: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out = {"train": [], "validation": [], "unseen": []}
    seen: set[str] = set()
    for pair in sorted(pairs, key=lambda x: x["pair_sha256"]):
        signature = canonical_sha({"changed_files": pair["changed_files"], "diff": pair["diff"]})
        if signature in seen:
            continue
        seen.add(signature)
        bucket = int(signature[:8], 16) % 10
        split = "unseen" if bucket == 0 else "validation" if bucket in (1, 2) else "train"
        item = dict(pair)
        item["split"] = split
        item["leakage_key"] = signature
        out[split].append(item)
    return out


def write_dataset(splits: dict[str, list[dict[str, Any]]], output_dir: str | Path, source_manifests: list[dict[str, Any]]) -> dict[str, Any]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, Any]] = {}
    for split, rows in splits.items():
        path = out / f"{split}.jsonl"
        with path.open("w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        files[path.name] = {"records": len(rows), "sha256": file_sha256(path)}
    leakage = len(set(r["leakage_key"] for rows in splits.values() for r in rows)) != sum(len(v) for v in splits.values())
    manifest = {
        "schema": "zyrquen.verified-repair-dataset.v1",
        "created_at": int(time.time()),
        "files": files,
        "source_manifests": source_manifests,
        "counts": {k: len(v) for k, v in splits.items()},
        "leakage_detected": leakage,
    }
    manifest["manifest_sha256"] = canonical_sha(manifest)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def verify_dataset_manifest(manifest_path: str | Path) -> dict[str, Any]:
    """Verify manifest_sha256 and per-split JSONL sha256 + record counts."""
    mpath = Path(manifest_path).resolve()
    if not mpath.is_file():
        return {"ok": False, "status": "BLOCKED", "reason": "MANIFEST_MISSING", "error": f"Manifest not found: {mpath}"}
    raw = json.loads(mpath.read_text(encoding="utf-8"))
    recorded_sha = str(raw.get("manifest_sha256") or "")
    body = {k: v for k, v in raw.items() if k != "manifest_sha256"}
    actual_sha = canonical_sha(body)
    if not recorded_sha or recorded_sha != actual_sha:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "MANIFEST_SHA256_MISMATCH",
            "expected_sha256": recorded_sha,
            "actual_sha256": actual_sha,
            "error": "Manifest SHA-256 verification failed.",
        }

    file_checks: dict[str, Any] = {}
    for split_name in ("train.jsonl", "validation.jsonl", "unseen.jsonl"):
        meta = (raw.get("files") or {}).get(split_name)
        fpath = mpath.parent / split_name
        if not meta or not fpath.is_file():
            return {"ok": False, "status": "BLOCKED", "reason": "SPLIT_FILE_MISSING", "error": f"Missing split file: {split_name}"}
        actual_file_sha = file_sha256(fpath)
        if actual_file_sha != meta.get("sha256"):
            return {
                "ok": False,
                "status": "BLOCKED",
                "reason": "SPLIT_SHA256_MISMATCH",
                "file": split_name,
                "expected_sha256": meta.get("sha256"),
                "actual_sha256": actual_file_sha,
                "error": f"SHA-256 mismatch on {split_name}",
            }
        line_count = sum(1 for ln in fpath.read_text(encoding="utf-8").splitlines() if ln.strip())
        if line_count != int(meta.get("records", -1)):
            return {
                "ok": False,
                "status": "BLOCKED",
                "reason": "SPLIT_RECORD_COUNT_MISMATCH",
                "file": split_name,
                "expected_records": meta.get("records"),
                "actual_records": line_count,
                "error": f"Record count mismatch on {split_name}",
            }
        file_checks[split_name] = {"records": line_count, "sha256": actual_file_sha, "verified": True}

    if raw.get("leakage_detected"):
        return {"ok": False, "status": "BLOCKED", "reason": "LEAKAGE_DETECTED", "error": "Dataset manifest reports split leakage."}

    return {
        "ok": True,
        "status": "VERIFIED",
        "manifest": raw,
        "manifest_sha256": actual_sha,
        "file_checks": file_checks,
    }


def run_training(*, dataset_manifest: str | Path, requested_context: int, require_gpu: bool = True) -> dict[str, Any]:
    auth = authorization_snapshot(requested_context=requested_context, require_gpu=require_gpu)
    if auth["status"] != "AUTHORIZED":
        return {"status": "BLOCKED", "training_executed": False, "authorization": auth}
    verified = verify_dataset_manifest(dataset_manifest)
    if not verified.get("ok"):
        return {"status": "BLOCKED", "training_executed": False, "reason": verified.get("reason"), "verification": verified}
    manifest = verified["manifest"]
    if manifest.get("leakage_detected") or not manifest.get("counts", {}).get("train") or not manifest.get("counts", {}).get("unseen"):
        return {"status": "BLOCKED", "training_executed": False, "reason": "verified non-leaking train and unseen pairs are required", "manifest": manifest}

    from tools.self_repair_training.native_training_adapter import execute_adapter_training

    return execute_adapter_training(
        manifest_path=Path(dataset_manifest),
        requested_context=requested_context,
        allow_cpu=not require_gpu,
        dry_run=False,
    )


def readiness(*, repos: list[dict[str, str]], requested_context: int, require_gpu: bool = True) -> dict[str, Any]:
    auth = authorization_snapshot(requested_context=requested_context, require_gpu=require_gpu)
    repo_checks = [
        {
            "path": str(Path(r["path"]).resolve()),
            "test_command": r.get("test_command", ""),
            "exists": Path(r["path"]).exists(),
            "environment": inspect_repo_environment(r["path"]) if Path(r["path"]).exists() else None,
        }
        for r in repos
    ]
    return {
        "schema": SCHEMA,
        "status": "READY" if auth["status"] == "AUTHORIZED" and all(x["exists"] for x in repo_checks) else "NOT_READY",
        "authorization": auth,
        "repositories": repo_checks,
        "training_execution": "NOT_RUN",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("readiness")
    p.add_argument("--context", type=int, default=256)
    p.add_argument("--cpu", action="store_true")
    p.add_argument("--repo", action="append", default=[], help="PATH::TEST_COMMAND")
    m = sub.add_parser("mine")
    m.add_argument("repo")
    m.add_argument("--test-command", required=True)
    m.add_argument("--max-commits", type=int, default=50)
    m.add_argument("--output", required=True)
    m.add_argument("--isolate-venv", action="store_true")
    m.add_argument("--venv-dir", default="")
    m.add_argument("--install-deps", action="store_true")
    m.add_argument("--setup-command", default="")
    m.add_argument("--record-db", action="store_true")
    args = ap.parse_args()
    if args.command == "readiness":
        repos = [{"path": x.split("::", 1)[0], "test_command": x.split("::", 1)[1] if "::" in x else ""} for x in args.repo]
        print(json.dumps(readiness(repos=repos, requested_context=args.context, require_gpu=not args.cpu), indent=2, ensure_ascii=False))
        return 0
    result = mine_repository(
        args.repo,
        test_command=args.test_command,
        max_commits=args.max_commits,
        isolate_venv=bool(args.isolate_venv),
        venv_dir=args.venv_dir or None,
        install_deps=bool(args.install_deps),
        setup_command=args.setup_command or None,
    )
    splits = split_pairs(result["verified_pairs"])
    manifest = write_dataset(
        splits,
        args.output,
        [
            {
                "repo": result["repo"],
                "commits_seen": result["commits_seen"],
                "candidate_commits": result["candidate_commits"],
                "filtered_test_only_commits": result["filtered_test_only_commits"],
                "test_before_total": result["test_before_total"],
                "test_after_total": result["test_after_total"],
                "verified_pairs": len(result["verified_pairs"]),
            }
        ],
    )
    if args.record_db:
        repo_root = Path(__file__).resolve().parents[2]
        for p_dir in (str(repo_root), str(repo_root / "python_core")):
            if p_dir not in sys.path:
                sys.path.insert(0, p_dir)
        from zyrquen_core import get_db, init_db
        from intelligence_workflow import record_self_repair_pipeline_run

        init_db()
        conn = get_db()
        try:
            record_self_repair_pipeline_run(
                conn,
                {
                    "repo_path": result["repo"],
                    "repo_name": Path(result["repo"]).name,
                    "lifecycle_stage": "EVALUATION",
                    "commits_seen": result["commits_seen"],
                    "candidate_commits": result["candidate_commits"],
                    "filtered_test_only_commits": result["filtered_test_only_commits"],
                    "test_before_count": result["test_before_total"],
                    "test_after_count": result["test_after_total"],
                    "verified_pairs_count": len(result["verified_pairs"]),
                    "verification_status": result["status"],
                    "manifest_sha256": manifest.get("manifest_sha256"),
                    "environment": result.get("environment") or {},
                    "attempts": result.get("verification_attempts") or [],
                },
            )
        finally:
            conn.close()
    print(json.dumps({"mining": result, "dataset": manifest}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
