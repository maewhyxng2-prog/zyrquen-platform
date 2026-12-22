import argparse
import json
from pathlib import Path

from .git_discovery import discover, write_jsonl


def main():
    parser = argparse.ArgumentParser(
        description="ZYRQUEN Autonomous Miner V2 Core"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("discover")
    scan.add_argument("--repo", required=True)
    scan.add_argument("--output", required=True)
    scan.add_argument("--max-commits", type=int, default=100)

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


if __name__ == "__main__":
    main()
