import argparse
import json
from pathlib import Path

from .git_discovery import discover, write_jsonl
from .repair_pairs import extract_repair_pairs, write_pairs_jsonl
from .patch_validation import validate_pairs_jsonl
from .sandbox_preflight import inspect_sandbox_runtimes


def main():
    parser = argparse.ArgumentParser(
        description="ZYRQUEN Autonomous Miner V2 Core"
    )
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

    sub.add_parser(
        "sandbox-preflight",
        help="Check for isolated test runtime; never executes project tests",
    )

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
            args.repo,
            max_commits=args.max_commits,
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
            args.input,
            args.output,
            timeout_seconds=args.timeout_seconds,
        )
        print(json.dumps({
            "status": "PATCH_VALIDATION_COMPLETE",
            "validation_level": "PATCH_APPLICATION_ONLY",
            "repair_correctness_verified": False,
            "counts": counts,
            "output": str(Path(args.output).resolve()),
        }, indent=2))

    elif args.command == "sandbox-preflight":
        result = inspect_sandbox_runtimes()
        print(json.dumps(result, indent=2))
        if result["status"] != "READY":
            raise SystemExit(2)


if __name__ == "__main__":
    main()
