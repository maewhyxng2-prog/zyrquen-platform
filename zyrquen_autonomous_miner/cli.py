#!/usr/bin/env python3
"""CLI for ZYRQUEN Autonomous Repair Miner v8."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

from .connectors import get_connector_status
from .engine import SCHEMA_VERSION, run_autonomous_mining
from .queue_store import MinerQueueStore
from .sandbox import check_sandbox_with_fallback


def _sha256_file(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_preflight(args: argparse.Namespace) -> int:
    sandbox = check_sandbox_with_fallback(
        image=args.image,
        require_digest=not args.allow_tag_image,
        allow_bwrap_fallback=bool(args.allow_bwrap_fallback),
        python_bin=args.python,
    )
    payload = {
        "schema": SCHEMA_VERSION,
        "sandbox": sandbox,
        "connectors": get_connector_status(),
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0 if sandbox["ok"] else 2


def cmd_mine_repairs(args: argparse.Namespace) -> int:
    res = run_autonomous_mining(
        repo=args.repo,
        output_dir=args.output_dir,
        image=args.image,
        max_commits=args.max_commits,
        limit=args.limit,
        timeout_seconds=args.timeout_seconds,
        workers=args.workers,
        skip_regression=args.skip_regression,
        require_digest=not args.allow_tag_image,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("status") != "BLOCKED" else 2


def cmd_export_status(args: argparse.Namespace) -> int:
    out_dir = Path(args.output_dir)
    sandbox = check_sandbox_with_fallback(
        image=args.image,
        require_digest=not args.allow_tag_image,
        allow_bwrap_fallback=bool(args.allow_bwrap_fallback),
        python_bin=args.python,
    )
    queue_counts = {}
    checkpoints = []
    db_path = out_dir / "miner_queue.sqlite3"
    if db_path.exists():
        store = MinerQueueStore(db_path)
        queue_counts = store.get_counts()
        checkpoints = store.list_checkpoints()[:10]
    manifest_path = out_dir / "manifest.json"
    manifest_summary = None
    if manifest_path.is_file():
        try:
            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_summary = {
                "status": raw.get("status"),
                "blocked_reason": raw.get("blocked_reason"),
                "verified_tasks": raw.get("verified_tasks", 0),
                "generated_utc": raw.get("generated_utc"),
                "sha256": _sha256_file(manifest_path),
            }
        except Exception:
            manifest_summary = {"status": "CORRUPT", "sha256": _sha256_file(manifest_path)}

    payload = {
        "ok": True,
        "schema": SCHEMA_VERSION,
        "sandbox": sandbox,
        "queue_counts": queue_counts,
        "checkpoints": checkpoints,
        "latest_manifest": manifest_summary,
        "connectors": get_connector_status(),
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ZYRQUEN Autonomous Repair Miner v8")
    sub = parser.add_subparsers(dest="command", required=True)

    pf = sub.add_parser("preflight", help="Check Docker sandbox (and opt-in bwrap fallback) & connector readiness")
    pf.add_argument("--image", default=None, help="Pinned Docker image (name@sha256:...)")
    pf.add_argument("--allow-tag-image", action="store_true")
    pf.add_argument("--allow-bwrap-fallback", action="store_true", help="Explicitly probe Linux Bubblewrap (--unshare-net) when Docker is unavailable")
    pf.add_argument("--python", default=sys.executable, help="Python executable for opt-in bwrap fallback probe")
    pf.set_defaults(func=cmd_preflight)

    mr = sub.add_parser("mine-repairs", help="Run durable Docker-sandboxed real repair mining (Docker required)")
    mr.add_argument("--repo", type=Path, required=True)
    mr.add_argument("--output-dir", type=Path, required=True)
    mr.add_argument("--image", required=True, help="Pinned Docker image (name@sha256:...)")
    mr.add_argument("--max-commits", type=int, default=500)
    mr.add_argument("--limit", type=int, default=40)
    mr.add_argument("--timeout-seconds", type=int, default=180)
    mr.add_argument("--workers", type=int, default=2)
    mr.add_argument("--skip-regression", action="store_true")
    mr.add_argument("--allow-tag-image", action="store_true")
    mr.set_defaults(func=cmd_mine_repairs)

    st = sub.add_parser("export-status", help="Read-only miner queue, sandbox & connector status")
    st.add_argument("--output-dir", type=Path, default=Path("data/autonomous_miner_v8"))
    st.add_argument("--image", default=None)
    st.add_argument("--allow-tag-image", action="store_true")
    st.add_argument("--allow-bwrap-fallback", action="store_true")
    st.add_argument("--python", default=sys.executable)
    st.set_defaults(func=cmd_export_status)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
