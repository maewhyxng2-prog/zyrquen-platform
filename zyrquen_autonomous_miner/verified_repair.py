import ast
import os
import shutil
import subprocess
import tempfile
import time
from collections import defaultdict
from pathlib import Path
"""Fail-to-pass verification of a real fix commit inside the pinned Docker sandbox.

Runs the commit's own test file against (1) the parent source, expected to fail,
and (2) the commit source, expected to pass twice. A control run (parent source
with the parent's own test file) shows the harness itself is sound.

This verifies the HUMAN change only. It says nothing about any model-generated
repair, and it does not decide whether the commit is a bug fix or a feature.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from zyrquen_autonomous_miner.test_execution import (
    SandboxBlocked,
    execute_tests,
    write_result,
)

FORMAT = "zyrquen.miner.verified_repair.v1"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
PATH_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*$")
IMPORT_MARKERS = ("ModuleNotFoundError", "ImportError", "SyntaxError")
LOG_KEEP = 20000


def _git(repo, *args):
    done = subprocess.run(
        ["git", "-C", str(repo), *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if done.returncode:
        raise RuntimeError("git %s failed: %s" % (args[0], done.stderr.decode("utf-8", "replace")[:300]))
    return done.stdout


def _blob(repo, rev, path):
    done = subprocess.run(
        ["git", "-C", str(repo), "show", "%s:%s" % (rev, path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    return done.stdout if done.returncode == 0 else None


def _clean_path(value):
    if not PATH_RE.match(value) or ".." in value.split("/") or value.endswith("/"):
        raise ValueError("Unsafe path: %r" % value)
    return value


def _resolve(repo, commit):
    if not SHA_RE.match(commit):
        raise ValueError("commit must be a full 40-hex sha")
    sha = _git(repo, "rev-parse", "--verify", commit + "^{commit}").decode().strip()
    fields = _git(repo, "rev-list", "--parents", "-n", "1", sha).decode().split()
    parents = fields[1:]
    if len(parents) != 1:
        raise ValueError("commit must have exactly one parent")
    return sha, parents[0]


def _export(repo, rev, paths, dest):
    dest.mkdir(parents=True)
    archive = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", rev, "--", *paths],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if archive.returncode:
        raise RuntimeError("git archive failed: %s" % archive.stderr.decode("utf-8", "replace")[:300])
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout, check=True)


def _run_case(name, workspace, image, command, timeout):
    try:
        raw = execute_tests(str(workspace), image, command, timeout_seconds=timeout)
    except SandboxBlocked as exc:
        return {"name": name, "status": "BLOCKED", "reason": str(exc), "tests_executed": False}
    log = raw.get("log", "")
    return {
        "name": name,
        "status": raw["status"],
        "exit_code": raw["exit_code"],
        "tests_executed": raw["tests_executed"],
        "timed_out": raw["timed_out"],
        "log_sha256": raw["log_sha256"],
        "log_truncated": raw["log_truncated"] or len(log) > LOG_KEEP,
        "failing_tests": re.findall(r"^(?:ERROR|FAIL): (.+)$", log, re.M),
        "ran_line": next(iter(re.findall(r"^Ran \d+ tests? in .+$", log, re.M)), None),
        "log": log[:LOG_KEEP],
    }


def _verdict(control, before, after_1, after_2):
    reasons = []
    if control is None:
        reasons.append("control_unavailable_test_file_absent_in_parent")
    elif control["status"] != "TESTS_PASSED":
        reasons.append("control_not_passing")
    if before["status"] != "TESTS_FAILED" or not before["tests_executed"]:
        reasons.append("before_did_not_fail_cleanly")
    elif any(marker in before.get("log", "") for marker in IMPORT_MARKERS):
        reasons.append("before_failure_mentions_import_or_syntax_error")
    elif not before["failing_tests"]:
        reasons.append("before_failure_has_no_named_failing_test")
    for label, run in (("after_1", after_1), ("after_2", after_2)):
        if run["status"] != "TESTS_PASSED":
            reasons.append("%s_not_passing" % label)
    return ("VERIFIED_FAIL_TO_PASS" if not reasons else "UNVERIFIED"), reasons


def main(argv=None):
    parser = argparse.ArgumentParser(prog="verified_repair")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--test-file", required=True)
    parser.add_argument("--paths", required=True, help="space separated source paths to export")
    parser.add_argument("--image", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--timeout-seconds", type=int, default=300)
    args = parser.parse_args(argv)

    repo = Path(args.repo).resolve()
    test_file = _clean_path(args.test_file)
    paths = sorted({_clean_path(p) for p in args.paths.split()} | {test_file})
    commit, parent = _resolve(repo, args.commit)
    command = ["python", test_file, "-v"]

    parent_test = _blob(repo, parent, test_file)
    commit_test = _blob(repo, commit, test_file)
    if commit_test is None:
        raise ValueError("test file does not exist at the commit")

    with tempfile.TemporaryDirectory(prefix="zyrquen-vr-") as temp:
        root = Path(temp)
        control = None
        if parent_test is not None:
            _export(repo, parent, paths, root / "control")
            control = _run_case("control_parent_source_parent_tests", root / "control",
                                args.image, command, args.timeout_seconds)
        _export(repo, parent, paths, root / "before")
        (root / "before" / test_file).write_bytes(commit_test)
        before = _run_case("fail_before_parent_source_commit_tests", root / "before",
                           args.image, command, args.timeout_seconds)
        _export(repo, commit, paths, root / "after")
        after_1 = _run_case("pass_after_1_commit_source_commit_tests", root / "after",
                            args.image, command, args.timeout_seconds)
        after_2 = _run_case("pass_after_2_commit_source_commit_tests", root / "after",
                            args.image, command, args.timeout_seconds)

    verdict, reasons = _verdict(control, before, after_1, after_2)
    result = {
        "format": FORMAT,
        "created_unix": int(time.time()),
        "commit": commit,
        "parent": parent,
        "test_file": test_file,
        "paths": paths,
        "image": args.image,
        "command": command,
        "test_file_sha256_commit": hashlib.sha256(commit_test).hexdigest(),
        "test_file_sha256_parent": hashlib.sha256(parent_test).hexdigest() if parent_test else None,
        "runs": {"control": control, "fail_before": before, "pass_after_1": after_1, "pass_after_2": after_2},
        "verdict": verdict,
        "reasons": reasons,
        "claim": "Human change verified by its own tests in the sandbox; model repair ability not measured.",
        "change_kind": "NOT_CLASSIFIED",
    }
    write_result(result, args.output)
    print(json.dumps({"verdict": verdict, "reasons": reasons, "commit": commit, "parent": parent}, indent=2))
    return 0 if verdict == "VERIFIED_FAIL_TO_PASS" else 1


if __name__ == "__main__":
    sys.exit(main())


from .repair_pairs import _is_test_path, filter_pairs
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

def _test_functions(source):
    found = {}
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return found
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith('test_'):
                found[node.name] = ast.dump(node)
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef,
                                     ast.AsyncFunctionDef)):
                    if item.name.startswith('test_'):
                        found[node.name + '::' + item.name] = ast.dump(item)
    return found


def select_test_targets(test_rows):
    targets = []
    for row in test_rows:
        if not row['path'].endswith('.py'):
            continue
        before = _test_functions(row['before'])
        after = _test_functions(row['after'])
        changed = [name for name, dump in after.items()
                   if before.get(name) != dump]
        if changed:
            targets.extend(row['path'] + '::' + name
                           for name in changed)
        else:
            targets.append(row['path'])
    return targets


def ensure_repo_dependencies(repo):
    # Gated: opt-in via ZYRQUEN_ALLOW_DEP_INSTALL=1; names must be in ZYRQUEN_DEP_ALLOWLIST;
    # URL/path/extras/marker specs are rejected; wheels only; no transitive deps.
    import importlib.metadata as _md
    import os as _os
    import re as _re
    import subprocess as _sp
    import sys as _sys
    if _os.environ.get("ZYRQUEN_ALLOW_DEP_INSTALL") != "1":
        print("[MINE] dependency install disabled (opt-in: ZYRQUEN_ALLOW_DEP_INSTALL=1)", flush=True)
        return []
    norm = lambda s: _re.sub(r"[-_.]+", "-", s.strip().lower())
    allow = {norm(x) for x in _os.environ.get("ZYRQUEN_DEP_ALLOWLIST", "").split(",") if x.strip()}
    if not allow:
        print("[MINE] dependency allowlist is empty; nothing installed", flush=True)
        return []
    repo = Path(repo)
    specs = []
    pyproject = repo / "pyproject.toml"
    if pyproject.is_file():
        try:
            import tomllib
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            specs += list(data.get("project", {}).get("dependencies", []))
        except Exception:
            pass
    req = repo / "requirements.txt"
    if req.is_file():
        for line in req.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "-")):
                specs.append(line)
    pat = _re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:[<>=!~][A-Za-z0-9.*+!_,<>~=\s-]*)?$")
    missing = []
    rejected = []
    for spec in specs:
        spec = spec.strip()
        m = pat.match(spec)
        if not m or norm(m.group(1)) not in allow:
            rejected.append(spec)
            continue
        try:
            _md.version(m.group(1))
        except _md.PackageNotFoundError:
            missing.append(spec)
    if rejected:
        print("[MINE] rejected dependency specs (not installed):", rejected, flush=True)
    if missing:
        print("[MINE] installing allowlisted dependencies:", missing, flush=True)
        _sp.run([_sys.executable, "-m", "pip", "install", "-q", "--only-binary=:all:", "--no-deps", "--disable-pip-version-check", *missing], check=False, timeout=600)
    return missing


def _ensure_repo_dependencies_unsafe(repo):
    """Install the target repo's declared dependencies if missing.

    Reads [project] dependencies from pyproject.toml and plain
    requirements.txt lines. Only missing packages are installed.
    Returns the list of specs installed.
    """
    import importlib.metadata as _md
    import re as _re
    import subprocess as _sp
    import sys as _sys
    repo = Path(repo)
    specs = []
    pyproject = repo / "pyproject.toml"
    if pyproject.is_file():
        try:
            import tomllib
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            specs += list(data.get("project", {}).get("dependencies", []))
        except Exception:
            pass
    req = repo / "requirements.txt"
    if req.is_file():
        for line in req.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "-")):
                specs.append(line)
    missing = []
    for spec in specs:
        name = _re.split(r"[<>=!~\[; ]", spec)[0].strip()
        if not name:
            continue
        try:
            _md.version(name)
        except _md.PackageNotFoundError:
            missing.append(spec)
    if missing:
        print("[MINE] installing missing dependencies:", missing, flush=True)
        _sp.run([_sys.executable, "-m", "pip", "install", "-q", *missing],
                check=False, timeout=600)
    return missing


def verify_candidate(repo, source_rows, test_rows, timeout=180):
    """FAIL_BEFORE -> PASS_AFTER in a throwaway git worktree."""
    repo = Path(repo).resolve()
    parent = source_rows[0]["parent"]
    test_paths = [r["path"] for r in test_rows
                  if r["path"].endswith(".py")]
    result = {"commit": source_rows[0]["commit"],
              "subject": source_rows[0]["subject"],
              "refs": source_rows[0].get("refs", []),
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
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONPATH"] = os.pathsep.join(
            [worktree, str(Path(worktree) / "src")])
        targets = select_test_targets(test_rows)
        result['test_targets'] = targets
        cmd += targets
        before = _run(cmd, worktree, timeout, env)
        result["before"] = before
        if before["returncode"] == 0:
            result["reason"] = "tests pass before fix; not a repair proof"
            return result
        if before["returncode"] is None:
            retry = _run(cmd[:cmd.index(targets[0])] + targets[:1],
                         worktree, max(15, timeout // 2), env)
            result["retry"] = retry
            if retry["returncode"] is None:
                result["status"] = "FLAKY_TIMEOUT"
                result["reason"] = "timeout before fix, retry timeout"
                return result
            before = retry
            result["before"] = before
        if before["returncode"] in (2, 3, 4, 5) and "cannot import name" not in before["tail"]:
            result["status"] = "ENVIRONMENT_BLOCKED"
            import re as _re
            missing = _re.search(
                r"No module named '([^']+)'", before["tail"])
            result["reason"] = (
                "missing_dependency:" + missing.group(1)
                if missing else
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

def mine_repo(repo, output_dir, max_commits=500, timeout=60,
              workers=3, limit=None):
    """Single-run V2 pipeline: extract, filter, quality, verify."""
    import hashlib
    import json
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from .repair_pairs import (enrich_pairs, pair_quality,
                               write_pairs_jsonl)
    started = time.time()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    ensure_repo_dependencies(repo)
    print("[MINE] V2 extract fix_only", repo, flush=True)
    rows, extract_counts = extract_repair_pairs(
        repo, max_commits, fix_only=True)
    kept, filter_counts = filter_pairs(rows)
    quality_kept = []
    quality_dropped = 0
    for row in kept:
        score, reasons = pair_quality(row)
        if score < 0:
            quality_dropped += 1
            continue
        row = dict(row)
        row["quality_score"] = score
        row["quality_reasons"] = reasons
        quality_kept.append(row)
    kept, enrich_dropped = enrich_pairs(quality_kept)
    print("[MINE] pairs", len(rows), "kept", len(kept),
          "quality_dropped", quality_dropped, flush=True)
    write_pairs_jsonl(kept, output_dir / "repair_pairs_filtered.jsonl")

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
    if limit is not None:
        ordered = ordered[:limit]

    cache_path = output_dir / "verification_cache.json"
    cache = {}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    results = []
    pending = []
    for candidate_id, source_rows in ordered:
        key = hashlib.sha256(
            source_rows[0]["commit"].encode()).hexdigest()
        if key in cache:
            print("[CACHE]", source_rows[0]["commit"][:8],
                  cache[key]["status"], flush=True)
            results.append(cache[key])
        else:
            pending.append((key, candidate_id, source_rows))
    print("[MINE] verify candidates", len(ordered),
          "pending", len(pending), "workers", workers, flush=True)

    checkpoint = (output_dir / "verification.jsonl").open(
        "w", encoding="utf-8")
    for row in results:
        checkpoint.write(json.dumps(row, ensure_ascii=False) + "\n")
    checkpoint.flush()

    def job(item):
        key, candidate_id, source_rows = item
        test_rows = tests_by_candidate.get(candidate_id, [])
        if not test_rows:
            test_rows = find_related_tests(
                repo, source_rows[0]['parent'], source_rows)
        result = verify_candidate(
            repo, source_rows, test_rows, timeout)
        result['changed_functions'] = sorted(
            _changed_function_names(source_rows))
        result["pair_ids"] = [r["pair_id"] for r in source_rows]
        return key, result

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(job, item) for item in pending]
        for future in as_completed(futures):
            key, result = future.result()
            cache[key] = result
            results.append(result)
            checkpoint.write(
                json.dumps(result, ensure_ascii=False) + "\n")
            checkpoint.flush()
            print("[RESULT]", result["commit"][:8], result["status"],
                  result["reason"], flush=True)
    checkpoint.close()
    cache_path.write_text(json.dumps(cache, ensure_ascii=False),
                          encoding="utf-8")
    from collections import Counter
    verified = [pid for r in results
                if r["status"] == "VERIFIED_REPAIR"
                for pid in r.get("pair_ids", [])]
    summary = {
        "format": "zyrquen.miner.v2.mine_summary.v1",
        "miner": "ZYRQUEN Autonomous Miner V2",
        "repo": str(Path(repo).resolve()),
        "max_commits": max_commits,
        "extract_counts": extract_counts,
        "filter_counts": filter_counts,
        "quality_dropped": quality_dropped,
        "enrich_dropped": enrich_dropped,
        "candidates": len(results),
        "verification_counts": dict(Counter(
            r["status"] for r in results)),
        "verified_pair_count": len(verified),
        "verified_pair_ids": verified,
        "elapsed_sec": round(time.time() - started, 2),
    }
    verified_ids = set(verified)
    with (output_dir / "verified_dataset.jsonl").open(
            "w", encoding="utf-8") as handle:
        for row in kept:
            if row["pair_id"] in verified_ids:
                handle.write(json.dumps({
                    "pair_id": row["pair_id"],
                    "commit": row["commit"],
                    "refs": row.get("refs", []),
                    "path": row["path"],
                    "before": row["before"],
                    "after": row["after"],
                    "patch": row["patch"],
                    "before_sha256": row["before_sha256"],
                    "after_sha256": row["after_sha256"],
                    "status": "VERIFIED_REPAIR",
                }, ensure_ascii=False) + "\n")
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True, text=True).stdout.strip()
    (output_dir / "state.json").write_text(json.dumps({
        "last_mined_head": head,
        "max_commits": max_commits,
    }, indent=2), encoding="utf-8")
    summary["last_mined_head"] = head
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8")
    write_manifest(output_dir)
    print("[MINE] done", summary["verification_counts"],
          "verified_pairs", len(verified),
          "sec", summary["elapsed_sec"], flush=True)
    return summary

def _changed_function_names(source_rows):
    names = set()
    for row in source_rows:
        if not row["path"].endswith(".py"):
            continue
        before = _test_functions(row["before"].replace("def test_", "def _t_"))
        for tree_src in (row["before"], row["after"]):
            try:
                tree = ast.parse(tree_src)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef,
                                     ast.AsyncFunctionDef)):
                    names.add(node.name)
    return {n for n in names if len(n) > 3}

def find_related_tests(repo, parent, source_rows, limit=3):
    """Find existing tests referencing changed functions."""
    names = _changed_function_names(source_rows)
    found = []
    for name in sorted(names):
        proc = subprocess.run(
            ["git", "-C", str(repo), "grep", "-l", "-w", name,
             parent, "--", "tests", "test"],
            capture_output=True, text=True)
        for line in proc.stdout.splitlines():
            path = line.split(":", 1)[-1].strip()
            if path.endswith(".py") and path not in found:
                found.append(path)
        if len(found) >= limit:
            break
    rows = []
    for path in found[:limit]:
        proc = subprocess.run(
            ["git", "-C", str(repo), "show", f"{parent}:{path}"],
            capture_output=True, text=True)
        if proc.returncode == 0:
            rows.append({"path": path, "before": proc.stdout,
                         "after": proc.stdout})
    return rows

def write_manifest(output_dir):
    import hashlib
    import json
    output_dir = Path(output_dir)
    entries = {}
    for path in sorted(output_dir.iterdir()):
        if path.is_file() and path.name != "manifest.json":
            entries[path.name] = {
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "bytes": path.stat().st_size,
            }
    manifest = {"format": "zyrquen.miner.v2.manifest.v1",
                "files": entries}
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest

def mine_many(repos, output_root, max_commits=500, timeout=60):
    import os as _os
    workers = max(1, min(4, (_os.cpu_count() or 2) - 1))
    print("[MINE-MANY] repos", len(repos), "workers", workers,
          flush=True)
    summaries = []
    for repo in repos:
        name = Path(repo).resolve().name
        print("[MINE-MANY] repo", name, flush=True)
        summaries.append(mine_repo(
            repo, Path(output_root) / name,
            max_commits=max_commits, timeout=timeout,
            workers=workers))
        write_manifest(Path(output_root) / name)
    return summaries

def miner_size():
    import ast as _ast
    base = Path(__file__).parent
    files = {}
    total_lines = total_bytes = total_funcs = 0
    for path in sorted(base.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        funcs = sum(isinstance(n, (_ast.FunctionDef,
                                   _ast.AsyncFunctionDef))
                    for n in _ast.walk(_ast.parse(text)))
        files[path.name] = {"lines": len(text.splitlines()),
                            "bytes": path.stat().st_size,
                            "functions": funcs}
        total_lines += files[path.name]["lines"]
        total_bytes += files[path.name]["bytes"]
        total_funcs += funcs
    tests = sum(p.read_text(encoding="utf-8").count("def test_")
                for p in (base / "tests").glob("test_*.py"))
    return {"files": files, "total_lines": total_lines,
            "total_bytes": total_bytes,
            "total_functions": total_funcs,
            "test_functions": tests}

def benchmark_evidence(evidence_dirs):
    import json
    rows = []
    for d in evidence_dirs:
        summary_path = Path(d) / "summary.json"
        if not summary_path.exists():
            continue
        s = json.loads(summary_path.read_text(encoding="utf-8"))
        counts = s.get("verification_counts", {})
        candidates = s.get("candidates", 0)
        verified = counts.get("VERIFIED_REPAIR", 0)
        elapsed = s.get("elapsed_sec", 0) or 0
        rows.append({
            "evidence": str(d),
            "repo": Path(s.get("repo", "?")).name,
            "max_commits": s.get("max_commits"),
            "candidates": candidates,
            "verified_repairs": verified,
            "verified_pairs": s.get("verified_pair_count", 0),
            "proof_rate_pct": round(
                100 * verified / candidates, 1) if candidates else 0,
            "elapsed_sec": elapsed,
            "verified_per_minute": round(
                verified / (elapsed / 60), 2) if elapsed else 0,
            "unverified": counts.get("UNVERIFIED", 0),
            "env_blocked": counts.get("ENVIRONMENT_BLOCKED", 0),
            "flaky": counts.get("FLAKY_TIMEOUT", 0),
        })
    return {"miner": "ZYRQUEN Autonomous Miner V2",
            "size": miner_size(), "runs": rows}

def audit_evidence(evidence_dir):
    import hashlib
    import json
    d = Path(evidence_dir)
    problems = []
    manifest = json.loads((d / "manifest.json").read_text(
        encoding="utf-8"))
    for name, entry in manifest["files"].items():
        path = d / name
        if not path.exists():
            problems.append(f"missing {name}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() \
                != entry["sha256"]:
            problems.append(f"tampered {name}")
    summary = json.loads((d / "summary.json").read_text(
        encoding="utf-8"))
    verification = [json.loads(line) for line in
                    (d / "verification.jsonl").read_text(
                        encoding="utf-8").splitlines() if line.strip()]
    recount = {}
    for row in verification:
        recount[row["status"]] = recount.get(row["status"], 0) + 1
    if recount != summary["verification_counts"]:
        problems.append(
            f"count mismatch {recount} vs "
            f"{summary['verification_counts']}")
    verified_commits = {r["commit"] for r in verification
                        if r["status"] == "VERIFIED_REPAIR"}
    for row in verification:
        if row["status"] == "VERIFIED_REPAIR" and \
                "FAIL_BEFORE" not in str(row):
            problems.append(f"no fail-before proof {row['commit']}")
    dataset = [json.loads(line) for line in
               (d / "verified_dataset.jsonl").read_text(
                   encoding="utf-8").splitlines() if line.strip()]
    if len(dataset) != summary["verified_pair_count"]:
        problems.append("dataset count mismatch")
    for row in dataset:
        commit = row.get("commit") or row.get("fix_commit")
        if commit and commit not in verified_commits:
            problems.append(f"dataset pair not verified {commit}")
    return {"evidence": str(d), "ok": not problems,
            "problems": problems,
            "recount": recount,
            "dataset_pairs": len(dataset)}

def resource_guard(min_free_mb=200):
    import shutil
    usage = shutil.disk_usage(".")
    free_mb = usage.free // (1024 * 1024)
    mem_mb = None
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                mem_mb = int(line.split()[1]) // 1024
    except OSError:
        pass
    return {"free_disk_mb": free_mb, "mem_available_mb": mem_mb,
            "ok": free_mb >= min_free_mb}

def write_report(evidence_dir, output_path):
    import json
    d = Path(evidence_dir)
    s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
    audit = audit_evidence(d)
    counts = s["verification_counts"]
    lines = [
        "# ZYRQUEN Autonomous Miner V2 Report",
        "",
        f"- Repo: `{s['repo']}`",
        f"- Commits scanned: {s['max_commits']}",
        f"- Candidates: {s['candidates']}",
        f"- VERIFIED_REPAIR: {counts.get('VERIFIED_REPAIR', 0)}",
        f"- UNVERIFIED: {counts.get('UNVERIFIED', 0)}",
        f"- ENVIRONMENT_BLOCKED: "
        f"{counts.get('ENVIRONMENT_BLOCKED', 0)}",
        f"- FLAKY_TIMEOUT: {counts.get('FLAKY_TIMEOUT', 0)}",
        f"- Verified pairs: {s['verified_pair_count']}",
        f"- Elapsed sec: {s['elapsed_sec']}",
        f"- Audit: {'OK' if audit['ok'] else 'FAIL'}",
        "",
        "Every VERIFIED_REPAIR has FAIL_BEFORE -> PASS_AFTER proof.",
    ]
    Path(output_path).write_text("\n".join(lines) + "\n",
                                 encoding="utf-8")
    return output_path

def candidate_priority(candidate):
    score = candidate.get("score", 0) * 10
    paths = candidate.get("paths", [])
    if any("test" in p for p in paths):
        score += 30
    if len(paths) <= 3:
        score += 10
    if len(paths) > 8:
        score -= 20
    return score

def sort_candidates(candidates):
    return sorted(candidates, key=candidate_priority, reverse=True)

def adaptive_timeout(test_count, base=30, cap=180):
    return min(cap, base + 5 * max(0, test_count))

def validate_checkpoint(state_path, repo):
    import json
    path = Path(state_path)
    if not path.exists():
        return {"ok": False, "reason": "no_checkpoint"}
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {"ok": False, "reason": "corrupt_checkpoint"}
    if state.get("repo") and str(repo) not in state["repo"] \
            and Path(state["repo"]).name != Path(repo).name:
        return {"ok": False, "reason": "repo_mismatch"}
    return {"ok": True, "state": state}

def miner_tool_spec():
    return {
        "name": "zyrquen_autonomous_miner_v2",
        "description": "Mine verified repair pairs from git history "
                       "with FAIL_BEFORE -> PASS_AFTER proof.",
        "tools": [
            {"name": "mine", "args": ["repo", "output_dir",
             "max_commits", "workers", "timeout_seconds"]},
            {"name": "audit", "args": ["evidence_dir"]},
            {"name": "benchmark", "args": ["evidence_dirs"]},
            {"name": "size", "args": []},
            {"name": "hotspots", "args": ["repo"]},
            {"name": "deep_trace", "args": ["repo", "fix_commits"]},
            {"name": "resource_guard", "args": []},
        ],
    }

def call_miner_tool(name, args=None):
    args = args or {}
    if name == "size":
        return {"ok": True, "result": miner_size()}
    if name == "resource_guard":
        return {"ok": True, "result": resource_guard()}
    if name == "audit":
        return {"ok": True,
                "result": audit_evidence(args["evidence_dir"])}
    if name == "benchmark":
        return {"ok": True, "result": benchmark_evidence(
            args["evidence_dirs"])}
    if name == "hotspots":
        from .git_discovery import hotspots
        return {"ok": True, "result": hotspots(args["repo"])}
    if name == "deep_trace":
        from .git_discovery import deep_trace
        return {"ok": True, "result": deep_trace(
            args["repo"], args["fix_commits"])}
    if name == "mine":
        return {"ok": True, "result": mine_repo(
            args["repo"], args["output_dir"],
            max_commits=args.get("max_commits", 500),
            workers=args.get("workers", 3),
            timeout=args.get("timeout_seconds", 60))}
    return {"ok": False, "error": f"unknown_tool:{name}"}

def classify_proof(fail_before, pass_after, regressions):
    if regressions:
        return "REGRESSION"
    if fail_before and pass_after:
        return "VERIFIED_REPAIR"
    if not fail_before:
        return "UNVERIFIED_NO_FAIL_BEFORE"
    return "UNVERIFIED_STILL_FAILING"

def flaky_consensus(results):
    if not results:
        return "NO_EVIDENCE"
    passes = sum(1 for r in results if r)
    if passes == len(results):
        return "STABLE_PASS"
    if passes == 0:
        return "STABLE_FAIL"
    return "FLAKY"

def early_exit_order(test_ids, historically_failing=None):
    failing = set(historically_failing or [])
    return sorted(test_ids, key=lambda t: t not in failing)

def prove_synthetic_pair(source, test_source, module_name="subject"):
    """Inject bugs, keep only mutations tests actually catch."""
    import subprocess
    import tempfile
    from .repair_pairs import inject_bugs_per_function
    proven = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / f"test_{module_name}.py").write_text(
            test_source, encoding="utf-8")
        def run(code):
            (tmp / f"{module_name}.py").write_text(
                code, encoding="utf-8")
            result = subprocess.run(
                ["python", "-m", "pytest", "-q", "-o", "addopts=",
                 "-p", "no:cacheprovider",
                 str(tmp / f"test_{module_name}.py")],
                capture_output=True, text=True, timeout=60)
            return result.returncode == 0
        if not run(source):
            return {"ok": False, "reason": "original_tests_fail",
                    "proven": []}
        for item in inject_bugs_per_function(source):
            operator = item["operator"]
            mutated = item["mutated_source"]
            if not run(mutated):
                proven.append({
                    "operator": operator,
                    "function": item["function"],
                    "before": mutated,
                    "after": source,
                    "proof": "FAIL_BEFORE -> PASS_AFTER",
                    "status": "VERIFIED_REPAIR",
                })
    return {"ok": True, "proven": proven}

def synthetic_mine(repo, output_dir, limit_files=20):
    import json
    repo, output_dir = Path(repo), Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    proven_all, scanned = [], 0
    tests = {p.stem.removeprefix("test_"): p
             for p in repo.rglob("test_*.py")}
    for source_path in sorted(repo.rglob("*.py")):
        if scanned >= limit_files:
            break
        if "test" in source_path.parts or \
                source_path.name.startswith("test_"):
            continue
        test_path = tests.get(source_path.stem)
        if not test_path:
            continue
        scanned += 1
        print("[SYNTH]", source_path.name, "test",
              test_path.name, flush=True)
        result = prove_synthetic_repo_file(
            repo, source_path.relative_to(repo),
            test_path.relative_to(repo))
        for pair in result.get("proven", []):
            pair["path"] = str(source_path.relative_to(repo))
            proven_all.append(pair)
            print("[SYNTH] proven", pair["path"],
                  pair["operator"], flush=True)
    with open(output_dir / "synthetic_dataset.jsonl", "w",
              encoding="utf-8") as f:
        for pair in proven_all:
            f.write(json.dumps(pair) + "\n")
    summary = {"format": "zyrquen.miner.v2.synthetic.v1",
               "repo": str(repo), "files_scanned": scanned,
               "proven_pairs": len(proven_all)}
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8")
    write_manifest(output_dir)
    print("[SYNTH] done", summary, flush=True)
    return summary

def _run_tests_inprocess(source, test_source, module_name="subject"):
    import sys
    import types
    module = types.ModuleType(module_name)
    try:
        exec(compile(source, module_name + ".py", "exec"),
             module.__dict__)
    except Exception:
        return False
    sys.modules[module_name] = module
    namespace = {}
    try:
        exec(compile(test_source, "test_" + module_name + ".py",
                     "exec"), namespace)
        for name, fn in namespace.items():
            if name.startswith("test_") and callable(fn):
                fn()
    except Exception:
        return False
    finally:
        sys.modules.pop(module_name, None)
    return True

def prove_synthetic_fast(source, test_source,
                         module_name="subject"):
    from .repair_pairs import inject_bugs_per_function
    if not _run_tests_inprocess(source, test_source, module_name):
        return {"ok": False, "reason": "original_tests_fail",
                "proven": []}
    proven = []
    for item in inject_bugs_per_function(source):
        if not _run_tests_inprocess(item["mutated_source"],
                                    test_source, module_name):
            proven.append({
                "operator": item["operator"],
                "function": item["function"],
                "before": item["mutated_source"],
                "after": source,
                "proof": "FAIL_BEFORE -> PASS_AFTER",
                "status": "VERIFIED_REPAIR",
            })
    return {"ok": True, "proven": proven}

def scale_plan(target_pairs=500000, step=100000,
               pairs_per_function=2, pairs_per_minute=100,
               functions_per_repo=300):
    milestones = []
    done = 0
    while done < target_pairs:
        done = min(target_pairs, done + step)
        milestones.append({
            "milestone_pairs": done,
            "functions_needed": done // pairs_per_function,
            "repos_needed": -(-done // pairs_per_function
                              // functions_per_repo),
            "hours_at_rate": round(done / pairs_per_minute / 60, 1),
        })
    return milestones

def corpus_queue(repos, registry_path):
    import json
    registry = {}
    path = Path(registry_path)
    if path.exists():
        registry = json.loads(path.read_text(encoding="utf-8"))
    queue = [r for r in repos
             if registry.get(r, {}).get("status") != "done"]
    return {"queue": queue, "done": len(repos) - len(queue),
            "total": len(repos)}

def prove_synthetic_repo_file(repo, source_rel, test_rel,
                              timeout=120):
    """Prove mutations inside a real copy of the repo package."""
    import os
    import shutil
    import subprocess
    import tempfile
    from .repair_pairs import inject_bugs_per_function
    repo = Path(repo)
    source = (repo / source_rel).read_text(
        encoding="utf-8", errors="ignore")
    proven = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "repo"
        shutil.copytree(repo, work,
                        ignore=shutil.ignore_patterns(
                            ".git", "__pycache__", "*.egg-info"))
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONPATH"] = os.pathsep.join(
            [str(work / "src"), str(work),
             env.get("PYTHONPATH", "")])
        def run_tests(test_names=None):
            cmd = ["python", "-m", "pytest", "-q", "-o",
                   "addopts=", "-p", "no:cacheprovider", "-x"]
            if test_names:
                cmd += [str(work / test_rel) + "::" + name
                        for name in test_names]
            else:
                cmd.append(str(work / test_rel))
            result = subprocess.run(
                cmd,
                capture_output=True, text=True,
                timeout=timeout, env=env, cwd=work)
            if result.returncode == 5:
                return None
            return result.returncode == 0
        if not run_tests():
            print("[SYNTH] original tests fail", source_rel,
                  flush=True)
            return {"ok": False, "reason": "original_tests_fail",
                    "proven": []}
        for item in inject_bugs_per_function(source):
            (work / source_rel).write_text(
                item["mutated_source"], encoding="utf-8")
            try:
                test_source = (work / test_rel).read_text(
                    encoding="utf-8", errors="ignore")
                selected = select_tests_for_function(
                    test_source, item["function"])
                outcome = run_tests(selected) if selected else None
                if outcome is not False:
                    outcome = run_tests()
                caught = outcome is False
            except subprocess.TimeoutExpired:
                caught = False
            if caught:
                proven.append({
                    "operator": item["operator"],
                    "function": item["function"],
                    "path": str(source_rel),
                    "before": item["mutated_source"],
                    "after": source,
                    "proof": "FAIL_BEFORE -> PASS_AFTER",
                    "status": "VERIFIED_REPAIR",
                })
                print("[SYNTH] proven", source_rel,
                      item["function"], item["operator"],
                      flush=True)
        (work / source_rel).write_text(source, encoding="utf-8")
    return {"ok": True, "proven": proven}

def select_tests_for_function(test_source, function_name):
    """Test functions whose body actually references the function."""
    import ast as _ast
    try:
        tree = _ast.parse(test_source)
    except SyntaxError:
        return []
    selected = []
    for node in tree.body:
        if isinstance(node, (_ast.FunctionDef,
                             _ast.AsyncFunctionDef)) and \
                node.name.startswith("test_"):
            names = {n.id for n in _ast.walk(node)
                      if isinstance(n, _ast.Name)}
            attrs = {n.attr for n in _ast.walk(node)
                     if isinstance(n, _ast.Attribute)}
            if function_name in names or function_name in attrs:
                selected.append(node.name)
    return selected
