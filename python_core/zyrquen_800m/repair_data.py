"""Build SFT examples only from real repairs with test-backed evidence.

A record is trusted only when its linked test fails before and passes after,
and sibling regression tests report no newly failing tests. No examples are
synthesized. GPU/training is deliberately outside this data-preparation tool.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


SUMMARY_RE = re.compile(r"(\d+)\s+(failed|error|passed)\b")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def pytest_counts(log: str) -> dict:
    counts = {"failed": 0, "error": 0, "passed": 0}
    for number, label in SUMMARY_RE.findall(log or ""):
        counts[label] += int(number)
    return counts


def verify_record(row: dict) -> tuple[bool, str, dict]:
    if row.get("status") != "VERIFIED":
        return False, "status_not_verified", {}
    if row.get("reason") != "fail_before_pass_after_linked_to_diff":
        return False, "verification_reason_mismatch", {}
    commit = str(row.get("commit", "")).strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return False, "invalid_commit_sha", {}
    fail_to_pass = row.get("fail_to_pass")
    if not isinstance(fail_to_pass, list) or not fail_to_pass:
        return False, "missing_fail_to_pass_tests", {}
    evidence = row.get("evidence")
    if not isinstance(evidence, dict):
        return False, "missing_test_evidence", {}
    before = pytest_counts(evidence.get("before_log_tail", ""))
    after = pytest_counts(evidence.get("after_log_tail", ""))
    if before["failed"] + before["error"] < 1:
        return False, "linked_test_did_not_fail_before", {"before": before, "after": after}
    if after["failed"] + after["error"] != 0 or after["passed"] < 1:
        return False, "linked_tests_not_clean_after", {"before": before, "after": after}
    regression = row.get("regression")
    if not isinstance(regression, dict):
        return False, "missing_regression_evidence", {"before": before, "after": after}
    if regression.get("newly_failing") != []:
        return False, "new_regressions_detected_or_unreported", {"before": before, "after": after}
    regression_files = regression.get("files")
    if not isinstance(regression_files, list) or not regression_files:
        return False, "missing_sibling_regression_scope", {"before": before, "after": after}
    files = row.get("files")
    if not isinstance(files, list) or not files:
        return False, "missing_changed_files", {"before": before, "after": after}
    if any(not isinstance(item, dict) or not str(item.get("path", "")).strip()
           or not isinstance(item.get("buggy"), str) or not item.get("buggy")
           or not isinstance(item.get("fixed"), str) or not item.get("fixed")
           for item in files):
        return False, "missing_buggy_or_fixed_source", {"before": before, "after": after}
    return True, "verified", {
        "before": before,
        "after": after,
        "fail_to_pass": fail_to_pass,
        "regression_files": regression_files,
    }


def convert(input_path: Path, output_path: Path, allowlist_path: Path | None = None) -> dict:
    explicit = None
    if allowlist_path:
        data = json.loads(allowlist_path.read_text(encoding="utf-8"))
        values = data.get("verified_commits", [])
        if not isinstance(values, list):
            raise ValueError("verified_commits must be a JSON list")
        explicit = {str(x).strip() for x in values if str(x).strip()}

    accepted, audit, seen = [], [], set()
    with input_path.open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            commit = str(row.get("commit", "")).strip()
            ok, reason, proof = verify_record(row)
            if ok and explicit is not None and commit not in explicit:
                ok, reason = False, "not_in_optional_allowlist"
            audit.append({"line": line_no, "commit": commit, "accepted": ok, "reason": reason, "proof": proof})
            if not ok:
                continue
            for item in row["files"]:
                path = item["path"].strip()
                key = (commit, path)
                if key in seen:
                    audit.append({"line": line_no, "commit": commit, "path": path, "accepted": False, "reason": "duplicate_commit_file"})
                    continue
                seen.add(key)
                accepted.append({
                    "task_id": hashlib.sha256((commit + ":" + path).encode()).hexdigest()[:16],
                    "repo": row.get("repo", "unknown"),
                    "commit": commit,
                    "parent": row.get("parent"),
                    "path": path,
                    "input": "REPAIR FILE: " + path + "\nBUGGY CODE:\n" + item["buggy"] + "\n\nFIXED CODE:\n",
                    "target": item["fixed"],
                    "verification": {
                        "method": "linked_test_fail_to_pass_and_sibling_regression",
                        "fail_to_pass": proof["fail_to_pass"],
                        "before_pytest": proof["before"],
                        "after_pytest": proof["after"],
                        "regression_files": proof["regression_files"],
                        "newly_failing": [],
                    },
                })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as out:
        for item in accepted:
            out.write(json.dumps(item, ensure_ascii=False) + "\n")

    verified_commits = sorted({x["commit"] for x in accepted})
    allowlist_output = output_path.with_name(output_path.stem + "_verified_commits.json")
    allowlist_output.write_text(json.dumps({"verified_commits": verified_commits}, indent=2) + "\n", encoding="utf-8")
    return {
        "format": "zyrquen.real_repair_sft.v2",
        "input": str(input_path),
        "input_sha256": sha256_file(input_path),
        "derived_allowlist": str(allowlist_output),
        "derived_allowlist_sha256": sha256_file(allowlist_output),
        "output": str(output_path),
        "output_sha256": sha256_file(output_path),
        "input_records": len(audit),
        "verified_commits": len(verified_commits),
        "accepted_examples": len(accepted),
        "rejected_records": sum(not x["accepted"] for x in audit),
        "audit": audit,
        "training_status": "DATA_PREPARED_NOT_TRAINED",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--allowlist", default=None, help="Optional additional commit restriction")
    args = parser.parse_args()
    report = convert(Path(args.input), Path(args.output), Path(args.allowlist) if args.allowlist else None)
    Path(args.manifest).parent.mkdir(parents=True, exist_ok=True)
    Path(args.manifest).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "audit"}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
