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
