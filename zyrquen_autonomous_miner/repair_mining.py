"""Mine real historical repair commits and verify them fail-before/pass-after.

This is historical patch verification, not autonomous patch generation by an ML model.
"""
import hashlib
import json
import re
import subprocess
import tarfile
import tempfile
import traceback
from pathlib import Path

from .git_discovery import SOURCE_EXTENSIONS, git
from .test_execution import SandboxBlocked, execute_tests, write_result

FORMAT = "zyrquen.miner.repair_mining.v1"
TEST_NAME = re.compile(r"(^|/)(test_[^/]+\.py|[^/]+_test\.py)$|(^|/)(tests?|spec)/", re.I)
RAN = re.compile(r"Ran (\d+) tests?\b")
EXPECTED_OLD_API = "unexpected keyword argument 'require_explicit_secret'"


class MiningError(RuntimeError):
    pass


def _run(repo, *args):
    p = subprocess.run(["git", "-C", str(repo), *args], stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, check=False)
    if p.returncode:
        raise MiningError(p.stderr.decode("utf-8", "replace")[-2000:])
    return p.stdout


def _changed(repo, commit):
    raw = _run(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", commit)
    return [x for x in raw.decode().splitlines() if x]


def _is_test(path):
    return bool(TEST_NAME.search(path)) or Path(path).name.startswith("test_")


def mine_candidates(repo, max_commits=200):
    """Return commits changing at least one source file and one test file."""
    repo = Path(repo).resolve()
    rows = []
    log = git(repo, "log", "--all", f"--max-count={max_commits}",
              "--format=%H%x09%P%x09%s")
    for line in log.splitlines():
        fields = line.split("\t", 2)
        if len(fields) != 3:
            continue
        commit, parents, subject = fields
        parent_list = parents.split()
        if not parent_list:
            continue
        changed = _changed(repo, commit)
        tests = [p for p in changed if _is_test(p) and p.endswith(".py")]
        sources = [p for p in changed if Path(p).suffix.lower() in SOURCE_EXTENSIONS and not _is_test(p)]
        if not tests or not sources:
            continue
        rows.append({"commit": commit, "parent": parent_list[0], "subject": subject,
                     "test_files": sorted(tests), "source_files": sorted(sources)})
    return rows


def _archive(repo, revision, destination):
    data = _run(repo, "archive", "--format=tar", revision)
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".tar") as handle:
        handle.write(data)
        handle.flush()
        with tarfile.open(handle.name, "r:") as archive:
            root = destination.resolve()
            for member in archive.getmembers():
                target = (root / member.name).resolve()
                if root not in target.parents and target != root:
                    raise MiningError("Archive contains path traversal")
                if member.issym() or member.islnk():
                    raise MiningError("Archive symlinks are not permitted")
            archive.extractall(destination, filter="data")


def _test_count(result):
    match = RAN.search(result.get("log", ""))
    return int(match.group(1)) if match else 0


def _run_test(workspace, image, test_file, timeout):
    return execute_tests(workspace, image, ["python", test_file, "-v"], timeout)


def verify_candidate(repo, candidate, image, output, timeout=600):
    """Run control on parent, fail-before with commit tests on parent, pass-after twice."""
    repo = Path(repo).resolve()
    commit, parent = candidate["commit"], candidate["parent"]
    tests = candidate["test_files"]
    if len(tests) != 1:
        raise MiningError("Candidate must change exactly one Python test file; ambiguous test selection")
    test_file = tests[0]
    with tempfile.TemporaryDirectory(prefix="zyrquen-mine-") as temp:
        root = Path(temp)
        control_ws, before_ws, after_ws = (root / "control", root / "before", root / "after")
        _archive(repo, parent, control_ws)
        _archive(repo, parent, before_ws)
        _archive(repo, commit, after_ws)

        # Control is the parent revision's existing test file, if present.
        parent_test = _run(repo, "cat-file", "-e", f"{parent}:{test_file}") if False else None
        exists = subprocess.run(["git", "-C", str(repo), "cat-file", "-e",
                                 f"{parent}:{test_file}"], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, check=False).returncode == 0
        control = None
        if exists:
            control = _run_test(control_ws, image, test_file, timeout)

        # Inject only the commit's test into the parent source tree for fail-before.
        test_bytes = _run(repo, "show", f"{commit}:{test_file}")
        target = before_ws / test_file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(test_bytes)
        before = _run_test(before_ws, image, test_file, timeout)
        after_1 = _run_test(after_ws, image, test_file, timeout)
        after_2 = _run_test(after_ws, image, test_file, timeout)

    reasons = []
    n_before, n_after_1, n_after_2 = map(_test_count, (before, after_1, after_2))
    if control is not None and (control["status"] != "TESTS_PASSED" or _test_count(control) < 1):
        reasons.append("PARENT_CONTROL_DID_NOT_PASS_WITH_TESTS")
    if before["status"] != "TESTS_FAILED" or not before.get("tests_executed"):
        reasons.append("FAIL_BEFORE_DID_NOT_EXECUTE_AND_FAIL")
    if n_before < 1:
        reasons.append("FAIL_BEFORE_TEST_COUNT_MISSING")
    if EXPECTED_OLD_API not in before.get("log", ""):
        reasons.append("FAIL_BEFORE_DID_NOT_SHOW_EXPECTED_OLD_API_FAILURE")
    for label, result, count in (("PASS_AFTER_1", after_1, n_after_1),
                                  ("PASS_AFTER_2", after_2, n_after_2)):
        if result["status"] != "TESTS_PASSED" or not result.get("tests_executed"):
            reasons.append(label + "_FAILED_OR_NOT_EXECUTED")
        if count < 1:
            reasons.append(label + "_TEST_COUNT_MISSING")
    if n_after_1 != n_after_2 or n_after_1 != n_before:
        reasons.append("TEST_COUNTS_DIFFER")
    if control is None:
        reasons.append("NO_PARENT_CONTROL_TEST_FILE")
    verdict = "VERIFIED_FAIL_TO_PASS" if not reasons else "UNVERIFIED"
    report = {
        "format": FORMAT, "verdict": verdict, "reasons": reasons,
        "commit": commit, "parent": parent, "subject": candidate["subject"],
        "test_file": test_file, "source_files": candidate["source_files"],
        "image": image, "test_counts": {"control": _test_count(control) if control else None,
            "fail_before": n_before, "pass_after_1": n_after_1, "pass_after_2": n_after_2},
        "runs": {"control": control, "fail_before": before,
                 "pass_after_1": after_1, "pass_after_2": after_2},
        "repair_correctness_verified": verdict == "VERIFIED_FAIL_TO_PASS",
        "claim": "Historical human-authored repair verified by its own tests; model-generated repair ability is not measured.",
    }
    write_result(report, output)
    return report


def run_mining(repo, image, output_dir, max_commits=200, timeout=600, commit=None):
    repo = Path(repo).resolve()
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    if commit:
        # An explicitly requested SHA must not be hidden by the recent-commit
        # discovery window. Resolve and inspect that exact commit directly.
        resolved = _run(repo, "rev-parse", "--verify", f"{commit}^{{commit}}").decode().strip()
        metadata = _run(repo, "show", "-s", "--format=%H%x09%P%x09%s", resolved).decode().rstrip("\n")
        fields = metadata.split("\t", 2)
        if len(fields) != 3 or not fields[1].strip():
            raise MiningError("Explicit candidate must resolve to a commit with a parent")
        commit_sha, parents, subject = fields
        changed = _changed(repo, commit_sha)
        tests = [p for p in changed if _is_test(p) and p.endswith(".py")]
        sources = [p for p in changed if Path(p).suffix.lower() in SOURCE_EXTENSIONS and not _is_test(p)]
        candidates = ([{"commit": commit_sha, "parent": parents.split()[0], "subject": subject,
                        "test_files": sorted(tests), "source_files": sorted(sources)}]
                      if tests and sources else [])
    else:
        candidates = mine_candidates(repo, max_commits=max_commits)
    results = []
    for index, candidate in enumerate(candidates):
        report_path = out / f"{index:04d}_{candidate['commit'][:12]}.json"
        try:
            report = verify_candidate(repo, candidate, image, report_path, timeout)
            results.append({"commit": candidate["commit"], "verdict": report["verdict"],
                            "report": str(report_path), "reasons": report["reasons"]})
        except (MiningError, SandboxBlocked, OSError, ValueError) as exc:
            results.append({
                "commit": candidate["commit"],
                "verdict": "BLOCKED",
                "error_type": type(exc).__name__,
                "error": str(exc),
                "errno": getattr(exc, "errno", None),
                "filename": getattr(exc, "filename", None),
                "traceback": traceback.format_exc(),
            })
        if commit:
            break
    summary = {
        "format": FORMAT, "status": "MINING_COMPLETE",
        "candidate_count": len(candidates),
        "verified_count": sum(x["verdict"] == "VERIFIED_FAIL_TO_PASS" for x in results),
        "results": results,
        "claim": "Historical repair mining/verification only; no model-generated patches.",
    }
    summary_path = out / "mining_summary.json"
    write_result(summary, summary_path)
    summary["summary_path"] = str(summary_path)
    summary["summary_sha256"] = hashlib.sha256(summary_path.read_bytes()).hexdigest()
    return summary
