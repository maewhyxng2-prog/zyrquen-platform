import os
import shutil
import subprocess
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from .pair_filter import _is_test_path, filter_pairs
from .repair_pairs import extract_repair_pairs

def _run(cmd, cwd, timeout, env=None):
    start = time.time()
    try:
        proc = subprocess.run(cmd, cwd=cwd, timeout=timeout,
                              capture_output=True, text=True,
                              env=env)
        return {"returncode": proc.returncode,
                "sec": round(time.time() - start, 2),
                "tail": (proc.stdout + proc.stderr)[-1500:]}
    except subprocess.TimeoutExpired:
        return {"returncode": None, "sec": timeout, "tail": "TIMEOUT"}

def _write(root, path, text):
    target = Path(root) / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")

def verify_candidate(repo, source_rows, test_rows, timeout=180):
    """FAIL_BEFORE -> PASS_AFTER in a throwaway git worktree."""
    repo = Path(repo).resolve()
    parent = source_rows[0]["parent"]
    test_paths = [r["path"] for r in test_rows
                  if r["path"].endswith(".py")]
    result = {"commit": source_rows[0]["commit"],
              "subject": source_rows[0]["subject"],
              "source_paths": [r["path"] for r in source_rows],
              "test_paths": test_paths,
              "status": "UNVERIFIED", "reason": ""}
    if not test_paths:
        result["reason"] = "no test files in fix commit"
        return result
    tmp = tempfile.mkdtemp(prefix="zyrquen-verify-")
    worktree = str(Path(tmp) / "wt")
    try:
        add = _run(["git", "-C", str(repo), "worktree", "add",
                    "--detach", worktree, parent], repo, 60)
        if add["returncode"] != 0:
            result["reason"] = "worktree failed: " + add["tail"][-300:]
            return result
        for row in test_rows:
            _write(worktree, row["path"], row["after"])
        cmd = ["python", "-m", "pytest", "-q", "-x",
               "--no-header", "-p", "no:cacheprovider",
               "-o", "addopts=", "-o", "filterwarnings=",
               "-W", "ignore::pytest.PytestConfigWarning"]
        cmd += test_paths
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(
            [worktree, str(Path(worktree) / "src")])
        before = _run(cmd, worktree, timeout, env)
        result["before"] = before
        if before["returncode"] == 0:
            result["reason"] = "tests pass before fix; not a repair proof"
            return result
        if before["returncode"] is None:
            result["reason"] = "timeout before fix"
            return result
        if before["returncode"] in (2, 3, 4, 5):
            result["status"] = "ENVIRONMENT_BLOCKED"
            result["reason"] = (
                "pytest collection error rc="
                + str(before["returncode"]))
            return result
        for row in source_rows:
            _write(worktree, row["path"], row["after"])
        after = _run(cmd, worktree, timeout, env)
        result["after"] = after
        if after["returncode"] in (2, 3, 4, 5):
            result["status"] = "ENVIRONMENT_BLOCKED"
            result["reason"] = (
                "pytest collection error after fix rc="
                + str(after["returncode"]))
        elif after["returncode"] == 0:
            result["status"] = "VERIFIED_REPAIR"
            result["reason"] = "FAIL_BEFORE -> PASS_AFTER"
        else:
            result["reason"] = "tests still fail after fix"
        return result
    finally:
        _run(["git", "-C", str(repo), "worktree", "remove",
              "--force", worktree], repo, 60)
        shutil.rmtree(tmp, ignore_errors=True)

def verify_fix_pairs(repo, max_commits=500, limit=None, timeout=180):
    rows, _ = extract_repair_pairs(repo, max_commits, fix_only=True)
    kept, _ = filter_pairs(rows)
    tests_by_candidate = defaultdict(list)
    for row in rows:
        if _is_test_path(row["path"]):
            tests_by_candidate[row["candidate_id"]].append(row)
    sources_by_candidate = defaultdict(list)
    for row in kept:
        sources_by_candidate[row["candidate_id"]].append(row)
    ordered = sorted(
        sources_by_candidate.items(),
        key=lambda item: not tests_by_candidate.get(item[0]))
    with_tests = sum(1 for cid, _ in ordered
                     if tests_by_candidate.get(cid))
    print('[VERIFY] candidates', len(ordered),
          'with_tests', with_tests, flush=True)
    results = []
    for candidate_id, source_rows in ordered:
        if limit is not None and len(results) >= limit:
            break
        print("[VERIFY]", source_rows[0]["commit"][:8],
              source_rows[0]["subject"][:70], flush=True)
        results.append(verify_candidate(
            repo, source_rows,
            tests_by_candidate.get(candidate_id, []), timeout))
        print("[RESULT]", results[-1]["status"],
              results[-1]["reason"], flush=True)
    return results
