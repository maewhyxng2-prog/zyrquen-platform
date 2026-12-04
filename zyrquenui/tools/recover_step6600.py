#!/usr/bin/env python3
"""Read-only discovery, SHA-256 verification, state inspection, and safe staging
for recovering ZYRQUEN V2 Step 6600 checkpoints (e.g. from Google Drive or /content).

Strict invariants:
- Never starts training.
- Never modifies, moves, or overwrites any discovered source checkpoint.
- Never fabricates retroactive training history or metrics.
- Checks GPU/CUDA readiness honestly and fails closed when --require-cuda is set
  without CUDA or when no verified Step 6600 checkpoint is present.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
for _p in (str(REPO_ROOT), str(PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from checkpoint_hash import compute_file_sha256, save_checkpoint_sha256  # noqa: E402
from tools.resume_training import PR56_STEP_MANIFEST  # noqa: E402
from v2.run_step6600_continual_training import (  # noqa: E402
    STEP6600_CHECKPOINT_DEFAULT,
    STEP6600_EXPECTED_SHA256,
    verify_step6600_checkpoint,
)
from v2.zyrquen_v2_pure import TORCH_AVAILABLE, get_cuda_device_summary  # noqa: E402

DEFAULT_SEARCH_ROOTS = (
    Path("/content/drive/MyDrive"),
    Path("/content"),
    Path("/tmp"),
)

CHECKPOINT_PATTERNS = (
    "check_file2.zip",
    "*step6600*",
    "*step6550*",
    "*step6500*",
    "v2_*step*.json.gz",
    "v2_*step*.pt",
    "*zyrquen*checkpoint*",
)

HISTORY_PATTERNS = (
    "*history*",
    "*training*log*",
    "*manifest*",
)

SKIP_DIR_NAMES = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    ".next",
}


def _matches_any(name: str, patterns: Sequence[str]) -> bool:
    lower = name.lower()
    return any(fnmatch.fnmatch(lower, pat.lower()) for pat in patterns)


def _walk_matching_files(
    roots: Sequence[Path],
    *,
    max_depth: int = 8,
) -> Dict[str, List[Path]]:
    checkpoints: List[Path] = []
    histories: List[Path] = []
    seen: set[Path] = set()

    for root in roots:
        if not root.exists() or not root.is_dir():
            continue
        root_depth = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root):
            cur = Path(dirpath)
            dirnames[:] = [
                d
                for d in sorted(dirnames)
                if d not in SKIP_DIR_NAMES and not d.startswith(".")
            ]
            if len(cur.parts) - root_depth >= max_depth:
                dirnames[:] = []

            for fname in sorted(filenames):
                if fname.endswith((".pyc", ".sha256", ".tmp")):
                    continue
                fpath = cur / fname
                try:
                    resolved = fpath.resolve()
                except OSError:
                    continue
                if resolved in seen or not fpath.is_file():
                    continue

                if _matches_any(fname, CHECKPOINT_PATTERNS):
                    seen.add(resolved)
                    checkpoints.append(fpath)
                elif _matches_any(fname, HISTORY_PATTERNS) and (
                    "zyrquen" in str(fpath).lower() or "step6600" in str(fpath).lower()
                ):
                    seen.add(resolved)
                    histories.append(fpath)

    return {"checkpoints": checkpoints, "histories": histories}


def _known_manifest_match(fname: str, sha256: str) -> Optional[str]:
    if sha256 == STEP6600_EXPECTED_SHA256:
        return "STEP6600_EXPECTED_SHA256"
    for step, (known_name, known_sha) in PR56_STEP_MANIFEST.items():
        if sha256 == known_sha:
            return f"PR56_STEP_{step} ({known_name})"
    if fname == STEP6600_CHECKPOINT_DEFAULT.name:
        return "NAME_MATCH_STEP6600_SHA_MISMATCH"
    return None


def inspect_and_recover_step6600(
    *,
    search_roots: Sequence[Path] = DEFAULT_SEARCH_ROOTS,
    drive_mount_path: Path = Path("/content/drive/MyDrive"),
    explicit_checkpoint: Optional[Path] = None,
    expected_sha256: Optional[str] = "auto",
    stage_dir: Optional[Path] = None,
    require_cuda: bool = False,
    allow_unverified_sha256: bool = False,
) -> Dict[str, Any]:
    cuda_info = get_cuda_device_summary()
    drive_mounted = drive_mount_path.exists() and drive_mount_path.is_dir()

    discovered = _walk_matching_files(search_roots)
    candidate_paths: List[Path] = list(discovered["checkpoints"])
    if explicit_checkpoint is not None and explicit_checkpoint not in candidate_paths:
        candidate_paths.insert(0, explicit_checkpoint)

    inspected_candidates: List[Dict[str, Any]] = []
    verified_step6600: Optional[Dict[str, Any]] = None

    for path in candidate_paths:
        if not path.is_file():
            continue
        size_bytes = path.stat().st_size
        sha = compute_file_sha256(path)
        known_match = _known_manifest_match(path.name, sha)
        entry: Dict[str, Any] = {
            "path": str(path),
            "name": path.name,
            "size_bytes": size_bytes,
            "sha256": sha,
            "known_manifest_match": known_match,
            "verification": None,
        }

        should_inspect = (
            (explicit_checkpoint is not None and path.resolve() == explicit_checkpoint.resolve())
            or sha == STEP6600_EXPECTED_SHA256
            or "6600" in path.name.lower()
            or path.name == STEP6600_CHECKPOINT_DEFAULT.name
        )
        if should_inspect:
            try:
                ver = verify_step6600_checkpoint(
                    checkpoint_path=path,
                    expected_checkpoint_sha256=expected_sha256 or "auto",
                    expected_step=6600,
                    require_cuda=require_cuda,
                    allow_unverified_sha256=allow_unverified_sha256,
                )
            except Exception as exc:
                ver = {
                    "ready_to_resume_training": False,
                    "blocking_reasons": [f"LOAD_ERROR: {type(exc).__name__}: {exc}"],
                }
            entry["verification"] = ver
            ckpt_state = ver.get("checkpoint_state") or {}
            is_valid_step6600_file = (
                ver.get("checkpoint_found")
                and ckpt_state.get("global_step") == 6600
                and ckpt_state.get("finite_params") is True
                and ckpt_state.get("finite_optimizer_state") is True
                and (
                    ver.get("sha256_verified") is True
                    or allow_unverified_sha256
                )
            )
            if is_valid_step6600_file and verified_step6600 is None:
                verified_step6600 = entry

        inspected_candidates.append(entry)

    history_entries = [
        {
            "path": str(p),
            "size_bytes": p.stat().st_size,
            "sha256": compute_file_sha256(p),
        }
        for p in discovered["histories"]
        if p.is_file()
    ]

    staged_result: Optional[Dict[str, Any]] = None
    if stage_dir is not None and verified_step6600 is not None:
        src = Path(verified_step6600["path"])
        if stage_dir.resolve() == src.parent.resolve():
            raise ValueError("stage_dir must be separate from the source checkpoint directory")
        stage_dir.mkdir(parents=True, exist_ok=True)
        dest = stage_dir / src.name
        if dest.exists():
            dest_sha = compute_file_sha256(dest)
            if dest_sha != verified_step6600["sha256"]:
                raise FileExistsError(
                    f"Refusing to overwrite existing staged file with different SHA-256: {dest}"
                )
        else:
            shutil.copy2(src, dest)
        sidecar_path, digest = save_checkpoint_sha256(dest, digest=verified_step6600["sha256"])
        staged_result = {
            "staged_checkpoint": str(dest),
            "sidecar_path": str(sidecar_path),
            "sha256": digest,
            "source_untouched": compute_file_sha256(src) == verified_step6600["sha256"],
        }

    blocking_reasons: List[str] = []
    if not drive_mounted and verified_step6600 is None:
        blocking_reasons.append("GOOGLE_DRIVE_NOT_MOUNTED")
    if verified_step6600 is None:
        blocking_reasons.append("STEP6600_CHECKPOINT_NOT_RECOVERED")
    elif verified_step6600.get("verification"):
        blocking_reasons.extend(
            verified_step6600["verification"].get("blocking_reasons") or []
        )
    if require_cuda and not cuda_info["cuda_available"]:
        if not any("GPU_UNAVAILABLE" in r for r in blocking_reasons):
            blocking_reasons.append("GPU_UNAVAILABLE: CUDA GPU not ready")

    ready = verified_step6600 is not None and len(blocking_reasons) == 0

    report: Dict[str, Any] = {
        "schema": "zyrquen.v2.step6600_recovery_report",
        "checked_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "ready_to_resume_training": ready,
        "google_drive_mounted": drive_mounted,
        "known_step6600_reference": {
            "default_filename": STEP6600_CHECKPOINT_DEFAULT.name,
            "expected_sha256": STEP6600_EXPECTED_SHA256,
        },
        "runtime": {
            "torch_available": TORCH_AVAILABLE,
            "cuda_available": bool(cuda_info["cuda_available"]),
            "device_name": cuda_info.get("device_name"),
        },
        "search_roots": [str(r) for r in search_roots],
        "candidates_found": inspected_candidates,
        "history_files_found": history_entries,
        "recovered_step6600": verified_step6600,
        "staged": staged_result,
        "blocking_reasons": blocking_reasons,
    }

    if stage_dir is not None and (staged_result is not None or stage_dir.exists()):
        stage_dir.mkdir(parents=True, exist_ok=True)
        (stage_dir / "recovery_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    return report


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Discover, SHA-256 verify, inspect, and safely stage ZYRQUEN V2 Step 6600 checkpoint"
    )
    ap.add_argument(
        "--search-roots",
        nargs="+",
        type=Path,
        default=list(DEFAULT_SEARCH_ROOTS),
        help="Directories to scan read-only for Step 6600 checkpoints and history",
    )
    ap.add_argument(
        "--checkpoint",
        type=Path,
        default=None,
        help="Optional explicit checkpoint path to inspect",
    )
    ap.add_argument(
        "--expected-sha256",
        default="auto",
        help="Expected SHA-256 hex digest (defaults to 'auto': sidecar or known Step 6600 hash)",
    )
    ap.add_argument(
        "--stage-dir",
        type=Path,
        default=None,
        help="Optional separate directory to copy verified Step 6600 checkpoint into (non-overwriting)",
    )
    ap.add_argument(
        "--require-cuda",
        action="store_true",
        help="Require CUDA GPU readiness before reporting ready_to_resume_training=true",
    )
    ap.add_argument(
        "--allow-unverified-sha256",
        action="store_true",
        help="Allow inspecting a Step 6600 candidate without an existing .sha256 sidecar or manifest hash",
    )
    ap.add_argument("--json", action="store_true", help="Print full JSON report")
    args = ap.parse_args(argv)

    report = inspect_and_recover_step6600(
        search_roots=args.search_roots,
        explicit_checkpoint=args.checkpoint,
        expected_sha256=args.expected_sha256,
        stage_dir=args.stage_dir,
        require_cuda=args.require_cuda,
        allow_unverified_sha256=args.allow_unverified_sha256,
    )

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print("=== ZYRQUEN V2 Step 6600 Recovery Preflight ===")
        print(f"Google Drive mounted : {report['google_drive_mounted']}")
        print(
            f"Runtime GPU / CUDA   : torch={report['runtime']['torch_available']} | "
            f"cuda={report['runtime']['cuda_available']} | "
            f"device={report['runtime']['device_name']}"
        )
        print(
            f"Known Step 6600 ref  : {report['known_step6600_reference']['default_filename']} "
            f"(sha256={report['known_step6600_reference']['expected_sha256']})"
        )
        print(f"Checkpoints found    : {len(report['candidates_found'])}")
        for item in report["candidates_found"]:
            print(
                f"  - {item['path']} ({item['size_bytes']} bytes, sha256={item['sha256']}, "
                f"match={item['known_manifest_match']})"
            )
        print(f"History files found  : {len(report['history_files_found'])}")
        if report["staged"]:
            print(f"Staged checkpoint    : {report['staged']['staged_checkpoint']}")
        print(f"Ready to resume      : {report['ready_to_resume_training']}")
        if report["blocking_reasons"]:
            print("Blocking reasons     : " + ", ".join(report["blocking_reasons"]))

    return 0 if report["ready_to_resume_training"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
