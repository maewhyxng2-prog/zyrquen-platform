import argparse
import json
from pathlib import Path

from .git_discovery import discover, write_jsonl
from .repair_pairs import extract_repair_pairs, write_pairs_jsonl
from .patch_validation import validate_pairs_jsonl
from .test_execution import execute_tests, write_result
from .repair_mining import run_mining


def main():
    parser = argparse.ArgumentParser(description="ZYRQUEN Autonomous Miner V2 Core")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("discover")
    scan.add_argument("--repo", required=True)
    scan.add_argument("--output", required=True)
    scan.add_argument("--max-commits", type=int, default=100)

    extract = sub.add_parser("extract-pairs")
    extract.add_argument("--repo", required=True)
    extract.add_argument("--output", required=True)
    extract.add_argument("--max-commits", type=int, default=100)
    extract.add_argument("--max-file-bytes", type=int, default=262144)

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

    args = parser.parse_args()

    if args.command == "discover":
        candidates = discover(args.repo, args.max_commits)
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
        )
        output = write_pairs_jsonl(rows, args.output)
        print(json.dumps({
            "status": "EXTRACTION_COMPLETE",
            "pair_count": len(rows),
            "initial_pair_status": "UNVERIFIED",
            "counts": counts,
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


if __name__ == "__main__":
    main()
