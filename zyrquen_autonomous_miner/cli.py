import argparse
import json
from pathlib import Path

from .git_discovery import discover, write_jsonl
from .repair_pairs import extract_repair_pairs, write_pairs_jsonl
from .patch_validation import validate_pairs_jsonl
from .test_execution import execute_tests, write_result
from .repair_mining import run_mining
from .sandbox_preflight import inspect_sandbox_runtimes
from .repair_pairs import filter_pairs
from .verified_repair import mine_many, mine_repo, verify_fix_pairs


def main():
    parser = argparse.ArgumentParser(description="ZYRQUEN Autonomous Miner V2 Core")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("discover")
    scan.add_argument("--repo", required=True)
    scan.add_argument("--output", required=True)
    scan.add_argument("--max-commits", type=int, default=100)
    scan.add_argument("--fix-only", action="store_true")

    extract = sub.add_parser("extract-pairs")
    extract.add_argument("--repo", required=True)
    extract.add_argument("--output", required=True)
    extract.add_argument("--max-commits", type=int, default=100)
    extract.add_argument("--max-file-bytes", type=int, default=262144)
    extract.add_argument("--fix-only", action="store_true")
    extract.add_argument("--filtered", action="store_true")

    mine_cmd = sub.add_parser("mine")
    mine_cmd.add_argument("--repo", required=True)
    mine_cmd.add_argument("--output-dir", required=True)
    mine_cmd.add_argument("--max-commits", type=int, default=500)
    mine_cmd.add_argument("--limit", type=int, default=None)
    mine_cmd.add_argument("--workers", type=int, default=3)
    mine_cmd.add_argument("--timeout-seconds", type=int, default=60)

    synth = sub.add_parser("synthetic-mine")
    synth.add_argument("--repo", required=True)
    synth.add_argument("--output-dir", required=True)
    synth.add_argument("--limit-files", type=int, default=20)

    audit = sub.add_parser("audit")
    audit.add_argument("--evidence", nargs="+", required=True)

    bench = sub.add_parser("benchmark")
    bench.add_argument("--evidence", nargs="+", required=True)
    bench.add_argument("--output", required=True)

    deep = sub.add_parser("deep-trace")
    deep.add_argument("--repo", required=True)
    deep.add_argument("--verification", required=True)
    deep.add_argument("--output", required=True)

    many = sub.add_parser("mine-many")
    many.add_argument("--repos", nargs="+", required=True)
    many.add_argument("--output-root", required=True)
    many.add_argument("--max-commits", type=int, default=500)
    many.add_argument("--timeout-seconds", type=int, default=60)

    verify = sub.add_parser("verify-repairs")
    verify.add_argument("--repo", required=True)
    verify.add_argument("--output", required=True)
    verify.add_argument("--max-commits", type=int, default=500)
    verify.add_argument("--limit", type=int, default=None)
    verify.add_argument("--timeout-seconds", type=int, default=180)

    validate = sub.add_parser("validate-pairs")
    validate.add_argument("--input", required=True)
    validate.add_argument("--output", required=True)
    validate.add_argument("--timeout-seconds", type=int, default=10)

    run_tests = sub.add_parser("run-tests")
    run_tests.add_argument("--workspace", required=True)
    run_tests.add_argument("--image", required=True)
    run_tests.add_argument("--command-json", required=True,
                           help="JSON argv array; never a shell command string")
    run_tests.add_argument("--output", required=True)
    run_tests.add_argument("--timeout-seconds", type=int, default=600)

    mine = sub.add_parser("mine-repairs", help="Mine real historical source+test commits and verify fail-to-pass")
    mine.add_argument("--repo", required=True)
    mine.add_argument("--image", required=True, help="Immutable Docker image@sha256:digest")
    mine.add_argument("--output-dir", required=True)
    mine.add_argument("--max-commits", type=int, default=200)
    mine.add_argument("--timeout-seconds", type=int, default=600)
    mine.add_argument("--commit", help="Optional exact commit SHA or unique prefix")

    sub.add_parser(
        "sandbox-preflight",
        help="Check for isolated test runtime; never executes project tests",
    )

    args = parser.parse_args()

    if args.command == "discover":
        candidates = discover(args.repo, args.max_commits,
                              fix_only=args.fix_only)
        write_jsonl(candidates, args.output)
        print(json.dumps({
            "status": "DISCOVERY_COMPLETE",
            "candidate_count": len(candidates),
            "all_candidates_initial_status": "UNVERIFIED",
            "output": str(Path(args.output).resolve()),
        }, indent=2))

    elif args.command == "extract-pairs":
        rows, counts = extract_repair_pairs(
            args.repo, max_commits=args.max_commits,
            max_file_bytes=args.max_file_bytes,
            fix_only=args.fix_only,
        )
        if args.filtered:
            rows, filter_counts = filter_pairs(rows)
            counts["filter"] = filter_counts
        output = write_pairs_jsonl(rows, args.output)
        print(json.dumps({
            "status": "EXTRACTION_COMPLETE",
            "pair_count": len(rows),
            "initial_pair_status": "UNVERIFIED",
            "counts": counts,
            "output": str(output.resolve()),
        }, indent=2))

    elif args.command == "mine":
        summary = mine_repo(args.repo, args.output_dir,
                            max_commits=args.max_commits,
                            timeout=args.timeout_seconds,
                            workers=args.workers,
                            limit=args.limit)
        print(json.dumps(summary, indent=2))

    elif args.command == "synthetic-mine":
        from .verified_repair import synthetic_mine
        print(json.dumps(synthetic_mine(
            args.repo, args.output_dir,
            limit_files=args.limit_files), indent=2))

    elif args.command == "audit":
        from .verified_repair import audit_evidence
        all_ok = True
        for d in args.evidence:
            result = audit_evidence(d)
            all_ok = all_ok and result["ok"]
            print("[AUDIT]", d, "OK" if result["ok"] else "FAIL",
                  result["recount"],
                  "pairs", result["dataset_pairs"],
                  result["problems"])
        raise SystemExit(0 if all_ok else 1)

    elif args.command == "benchmark":
        from .verified_repair import benchmark_evidence
        report = benchmark_evidence(args.evidence)
        Path(args.output).write_text(
            json.dumps(report, indent=2), encoding="utf-8")
        size = report["size"]
        print("[SIZE] lines", size["total_lines"],
              "bytes", size["total_bytes"],
              "functions", size["total_functions"],
              "test_functions", size["test_functions"])
        for r in report["runs"]:
            print("[BENCH]", r["repo"],
                  "proof_rate", str(r["proof_rate_pct"]) + "%",
                  "verified", r["verified_repairs"],
                  "pairs", r["verified_pairs"],
                  "per_min", r["verified_per_minute"])

    elif args.command == "deep-trace":
        from .git_discovery import deep_trace
        rows = [json.loads(line) for line in
                Path(args.verification).read_text(
                    encoding="utf-8").splitlines() if line.strip()]
        fixes = [r["commit"] for r in rows
                 if r.get("status") == "VERIFIED_REPAIR"]
        traces = deep_trace(args.repo, fixes)
        Path(args.output).write_text(
            json.dumps(traces, indent=2), encoding="utf-8")
        for t in traces:
            print("[DEEP]", t["fix_commit"][:8], "born in",
                  [(b["commit"][:8], b["blamed_lines"])
                   for b in t["bug_introducing"][:3]])
        print("[DEEP] traced", len(traces), "verified repairs")

    elif args.command == "mine-many":
        summaries = mine_many(args.repos, args.output_root,
                              max_commits=args.max_commits,
                              timeout=args.timeout_seconds)
        print(json.dumps(summaries, indent=2))

    elif args.command == "verify-repairs":
        results = verify_fix_pairs(
            args.repo, max_commits=args.max_commits,
            limit=args.limit, timeout=args.timeout_seconds)
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", encoding="utf-8") as handle:
            for row in results:
                handle.write(json.dumps(
                    row, ensure_ascii=False, sort_keys=True) + "\n")
        from collections import Counter
        print(json.dumps({
            "status": "REPAIR_VERIFICATION_COMPLETE",
            "verification_level": "FAIL_BEFORE_TO_PASS_AFTER",
            "counts": dict(Counter(r["status"] for r in results)),
            "output": str(output.resolve()),
        }, indent=2))

    elif args.command == "validate-pairs":
        counts = validate_pairs_jsonl(
            args.input, args.output, timeout_seconds=args.timeout_seconds,
        )
        print(json.dumps({
            "status": "PATCH_VALIDATION_COMPLETE",
            "validation_level": "PATCH_APPLICATION_ONLY",
            "repair_correctness_verified": False,
            "counts": counts,
            "output": str(Path(args.output).resolve()),
        }, indent=2))

    elif args.command == "mine-repairs":
        summary = run_mining(
            args.repo, args.image, args.output_dir,
            max_commits=args.max_commits,
            timeout=args.timeout_seconds,
            commit=args.commit,
        )
        print(json.dumps(summary, indent=2))
        if summary["verified_count"] == 0:
            raise SystemExit(1)

    elif args.command == "run-tests":
        command = json.loads(args.command_json)
        result = execute_tests(
            args.workspace, args.image, command,
            timeout_seconds=args.timeout_seconds,
        )
        output = write_result(result, args.output)
        summary = dict(result)
        summary["output"] = str(output.resolve())
        print(json.dumps(summary, indent=2))
        if result["status"] != "TESTS_PASSED":
            raise SystemExit(1)
    elif args.command == "sandbox-preflight":
        result = inspect_sandbox_runtimes()
        print(json.dumps(result, indent=2))
        if result["status"] != "READY":
            raise SystemExit(2)


if __name__ == "__main__":
    main()
