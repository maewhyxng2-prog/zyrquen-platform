#!/usr/bin/env python3
"""Prepare and Verify the ZYRQUEN V2 Training Suite (Corpus, Dry-Run, Package, & Step 6600 Preflight).

Strict invariants:
- Never starts actual Step 6600 training or modifies/overwrites any source checkpoint.
- Never fabricates checkpoints, weights, or retroactive training metrics.
- Verifies corpus counts, SHA-256 fingerprints, cross-phase uniqueness, and zero unseen/val/heldout leakage.
- Honestly separates `corpus_and_pipeline_ready` from `ready_to_resume_step6600_training`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
for _p in (str(REPO_ROOT), str(PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from checkpoint_hash import compute_file_sha256, save_checkpoint_sha256  # noqa: E402
from tools.recover_step6600 import (  # noqa: E402
    DEFAULT_SEARCH_ROOTS,
    inspect_and_recover_step6600,
)
from v2.corpus_dry_run_audit import (  # noqa: E402
    audit_cross_phase_and_leakage,
    audit_jsonl_and_manifest,
    run_corpus_integrity_and_dryrun_audit,
)
from v2.repo_corpus_builder import build_repo_corpus_with_report  # noqa: E402
from v2.tpu_backend import detect_training_backend, get_gpu_diagnostics  # noqa: E402
from v2.zyrquen_v2_pure import TORCH_AVAILABLE, get_cuda_device_summary  # noqa: E402

DEFAULT_CORPUS_DIR = Path("/tmp/zyrquen_v2_repo_corpus")
DEFAULT_WORKSPACE_ROOT = Path("/tmp/zyrquen_v2_training_workspace")
DEFAULT_CUDA_PACKAGE = REPO_ROOT / "tools" / "training" / "zyrquen_v2_cuda_package.zip"

_COLAB_REQUIREMENTS_TXT = (
    "# ZYRQUEN V2 — Native PyTorch CUDA Backend Dependencies for Google Colab (T4 GPU)\n"
    "# Native model only: no HuggingFace transformers, no pretrained model hubs, no external AI APIs.\n"
    "torch>=2.1.0\n"
    "numpy>=1.24.0\n"
)


def _package_source_files(repo_root: Path) -> List[tuple[Path, str]]:
    """Collect the repository files required inside tools/training/zyrquen_v2_cuda_package.zip."""
    entries: List[tuple[Path, str]] = []
    seen_arc: set[str] = set()

    def _add(src: Path, arcname: Optional[str] = None) -> None:
        if not src.is_file():
            return
        arc = arcname or src.resolve().relative_to(repo_root.resolve()).as_posix()
        if arc in seen_arc:
            return
        seen_arc.add(arc)
        entries.append((src, arc))

    explicit_files = (
        "python_core/checkpoint_hash.py",
        "python_core/native_neural.py",
        "python_core/native_tokenizer.py",
        "python_core/v2/__init__.py",
        "python_core/v2/zyrquen_v2_pure.py",
        "python_core/v2/zyrquen_v2_trainer.py",
        "python_core/v2/zyrquen_v2_model.py",
        "python_core/v2/zyrquen_v2_suite.py",
        "python_core/v2/run_zyrquen_v2_experiment.py",
        "python_core/v2/repo_corpus_builder.py",
        "python_core/v2/corpus_dry_run_audit.py",
        "python_core/v2/run_repo_corpus_training.py",
        "python_core/v2/run_step6600_continual_training.py",
        "python_core/v2/tpu_backend.py",
        "apps/__init__.py",
        "apps/core/__init__.py",
        "apps/core/dataset_leakage_detector.py",
        "tools/convert_legacy_checkpoint.py",
        "tools/verify_cuda_backend.py",
        "tools/verify_checkpoint.py",
        "tools/verify_checkpoint_dir.py",
        "tools/resume_training.py",
        "tools/resume_v2_lab.py",
        "tools/eval_step6000_vs_step5000.py",
        "tools/gpu_probe.py",
        "tools/tpu_probe.py",
        "tools/tpu_debug.py",
        "tools/tpu_suite.py",
        "tools/recover_step6600.py",
        "tools/prepare_training_suite.py",
    )
    for rel in explicit_files:
        _add(repo_root / rel)

    for run_v2 in sorted((repo_root / "python_core" / "v2").glob("run_v2_*.py")):
        _add(run_v2)

    # Preserve root-level compatibility aliases expected by docs/COLAB_SETUP.md
    _add(repo_root / "tools" / "training" / "verify_checkpoints.py", "verify_checkpoints.py")
    _add(repo_root / "tools" / "training" / "verify_checkpoints.py", "tools/training/verify_checkpoints.py")
    _add(repo_root / "docs" / "COLAB_SETUP.md", "COLAB_SETUP.md")
    _add(repo_root / "docs" / "COLAB_SETUP.md", "docs/COLAB_SETUP.md")
    _add(repo_root / "docs" / "CUDA_MIGRATION_REPORT.md", "CUDA_MIGRATION_REPORT.md")
    _add(repo_root / "docs" / "CUDA_MIGRATION_REPORT.md", "docs/CUDA_MIGRATION_REPORT.md")
    _add(repo_root / "docs" / "model-training" / "RESUME_TRAINING_GUIDE.md", "docs/model-training/RESUME_TRAINING_GUIDE.md")
    return entries


def build_cuda_training_package(
    *,
    repo_root: Path = REPO_ROOT,
    corpus_dir: Path,
    package_path: Path = DEFAULT_CUDA_PACKAGE,
) -> Dict[str, Any]:
    """Assemble the standalone Colab/CUDA training package zip including verified corpus artifacts."""
    package_path.parent.mkdir(parents=True, exist_ok=True)
    files = _package_source_files(repo_root)

    with zipfile.ZipFile(package_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arc in files:
            zf.write(src, arcname=arc)
        zf.writestr("requirements-colab.txt", _COLAB_REQUIREMENTS_TXT)
        for corpus_name in (
            "phase1_train.jsonl",
            "phase2_train.jsonl",
            "corpus_manifest.json",
        ):
            cfile = corpus_dir / corpus_name
            if cfile.is_file():
                zf.write(cfile, arcname=f"prepared_corpus/{corpus_name}")

    _, pkg_sha = save_checkpoint_sha256(package_path)
    return {
        "package_path": str(package_path),
        "size_bytes": package_path.stat().st_size,
        "sha256": pkg_sha,
        "sidecar_path": str(package_path.with_suffix(package_path.suffix + ".sha256")),
        "file_count": len(files) + 4,
    }


def prepare_training_suite(
    *,
    repo_root: Path = REPO_ROOT,
    corpus_dir: Path = DEFAULT_CORPUS_DIR,
    workspace_root: Path = DEFAULT_WORKSPACE_ROOT,
    stage_dir: Optional[Path] = None,
    search_roots: Sequence[Path] = DEFAULT_SEARCH_ROOTS,
    drive_mount_path: Path = Path("/content/drive/MyDrive"),
    explicit_checkpoint: Optional[Path] = None,
    expected_sha256: Optional[str] = "auto",
    require_cuda: bool = False,
    run_dry_run: bool = True,
    rebuild_cuda_package: bool = False,
    cuda_package_path: Path = DEFAULT_CUDA_PACKAGE,
) -> Dict[str, Any]:
    """Build & audit the training corpus, create workspace directories, and run Step 6600 preflight."""
    t0 = time.time()
    corpus_dir = corpus_dir.resolve()
    workspace_root = workspace_root.resolve()
    effective_stage_dir = (stage_dir or (workspace_root / "recovered_step6600")).resolve()
    runs_dir = (workspace_root / "step6600_continual_runs").resolve()
    dryrun_dir = (workspace_root / "dryrun_audit").resolve()
    for d in (corpus_dir, workspace_root, effective_stage_dir, runs_dir, dryrun_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Build clean repo-extracted continuation corpus (read-only repo scan)
    corpus_rep = build_repo_corpus_with_report(
        repo_root=repo_root,
        out_dir=corpus_dir,
        max_seq_len=512,
        min_seq_len=16,
        run_sandbox=True,
        write_artifacts=True,
    )
    manifest = corpus_rep["manifest"]
    fps = manifest["dataset_fingerprints"]
    p1_count = int(manifest["extraction_summary"]["phase1_count"])
    p2_count = int(manifest["extraction_summary"]["phase2_count"])

    # 2. Verify corpus integrity, leakage isolation, and optionally trainer dry-run
    if run_dry_run:
        audit_rep = run_corpus_integrity_and_dryrun_audit(
            corpus_dir=corpus_dir,
            dryrun_root=dryrun_dir,
            experiment_name="prepared_suite_dryrun",
            seed=42,
            steps_p1=4,
            steps_p2=4,
            expected_p1_count=p1_count,
            expected_p2_count=p2_count,
            expected_p1_sha256=fps["phase1_dataset_sha256"],
            expected_p2_sha256=fps["phase2_dataset_sha256"],
            expected_combined_sha256=fps["combined_dataset_sha256"],
            write_report=True,
        )
        integrity_res = audit_rep["audit_1_and_2_jsonl_sha256_manifest"]
        leakage_res = audit_rep["audit_3_cross_phase_and_leakage"]
        dryrun_res = audit_rep["audit_4_and_5_trainer_dryrun_and_checkpoint"]
        corpus_and_pipeline_ready = bool(audit_rep["overall_passed"])
    else:
        integrity_res, p1_records, p2_records = audit_jsonl_and_manifest(
            corpus_dir,
            expected_p1_count=p1_count,
            expected_p2_count=p2_count,
            expected_p1_sha256=fps["phase1_dataset_sha256"],
            expected_p2_sha256=fps["phase2_dataset_sha256"],
            expected_combined_sha256=fps["combined_dataset_sha256"],
        )
        leakage_res = audit_cross_phase_and_leakage(p1_records, p2_records)
        dryrun_res = None
        corpus_and_pipeline_ready = bool(
            integrity_res["passed"] and leakage_res["passed"]
        )

    # 3. Optionally rebuild standalone Colab/CUDA package zip
    package_info: Optional[Dict[str, Any]] = None
    if rebuild_cuda_package:
        package_info = build_cuda_training_package(
            repo_root=repo_root,
            corpus_dir=corpus_dir,
            package_path=cuda_package_path,
        )
    elif cuda_package_path.is_file():
        package_info = {
            "package_path": str(cuda_package_path),
            "size_bytes": cuda_package_path.stat().st_size,
            "sha256": compute_file_sha256(cuda_package_path),
            "rebuilt": False,
        }

    # 4. Read-only Step 6600 checkpoint & runtime GPU preflight
    recovery_rep = inspect_and_recover_step6600(
        search_roots=search_roots,
        drive_mount_path=drive_mount_path,
        explicit_checkpoint=explicit_checkpoint,
        expected_sha256=expected_sha256,
        stage_dir=effective_stage_dir,
        require_cuda=require_cuda,
    )

    cuda_info = get_cuda_device_summary()
    gpu_diag = get_gpu_diagnostics()
    detected_backend = detect_training_backend()
    ready_to_resume_step6600 = bool(
        corpus_and_pipeline_ready and recovery_rep["ready_to_resume_training"]
    )

    suite_report: Dict[str, Any] = {
        "schema": "zyrquen.v2.prepared_training_suite",
        "prepared_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "elapsed_sec": round(time.time() - t0, 2),
        "corpus_and_pipeline_ready": corpus_and_pipeline_ready,
        "ready_to_resume_step6600_training": ready_to_resume_step6600,
        "workspace": {
            "workspace_root": str(workspace_root),
            "corpus_dir": str(corpus_dir),
            "stage_dir": str(effective_stage_dir),
            "runs_dir": str(runs_dir),
            "dryrun_dir": str(dryrun_dir),
        },
        "corpus": {
            "corpus_origin": manifest["corpus_origin"],
            "is_original_step6600_transfer_train": manifest["is_original_step6600_transfer_train"],
            "phase1_count": p1_count,
            "phase2_count": p2_count,
            "combined_count": p1_count + p2_count,
            "fingerprints": fps,
            "integrity_passed": bool(integrity_res["passed"]),
            "leakage_passed": bool(leakage_res["passed"]),
            "dryrun_executed": bool(run_dry_run),
            "dryrun_passed": bool(dryrun_res["passed"]) if dryrun_res else None,
        },
        "cuda_package": package_info,
        "runtime": {
            "torch_available": TORCH_AVAILABLE,
            "detected_backend": detected_backend["backend"],
            "detection_source": detected_backend["detection_source"],
            "cuda_available": bool(cuda_info["cuda_available"]),
            "xla_available": bool(detected_backend["xla_available"]),
            "mps_available": bool(detected_backend["mps_available"]),
            "precision_mode": gpu_diag.get("precision_mode", "cpu"),
            "device_name": cuda_info.get("device_name"),
            "nvidia_smi_gpus": gpu_diag.get("nvidia_smi_gpus", []),
            "google_drive_mounted": recovery_rep["google_drive_mounted"],
        },
        "step6600_preflight": {
            "ready_to_resume_training": recovery_rep["ready_to_resume_training"],
            "recovered_checkpoint": (
                recovery_rep["recovered_step6600"]["path"]
                if recovery_rep["recovered_step6600"]
                else None
            ),
            "staged": recovery_rep["staged"],
            "blocking_reasons": recovery_rep["blocking_reasons"],
        },
        "next_commands_colab": {
            "step1_recover_and_stage": (
                f"python3 tools/recover_step6600.py "
                f"--stage-dir {effective_stage_dir} --require-cuda"
            ),
            "step2_verify_checkpoint": (
                f"python3 python_core/v2/run_step6600_continual_training.py "
                f"--checkpoint {effective_stage_dir}/check_file2.zip "
                f"--corpus-dir {corpus_dir} --verify-only --require-cuda"
            ),
            "step3_resume_step6600": (
                f"python3 python_core/v2/run_step6600_continual_training.py "
                f"--checkpoint {effective_stage_dir}/check_file2.zip "
                f"--corpus-dir {corpus_dir} "
                f"--output-root {runs_dir} --require-cuda"
            ),
            "step3_resume_tools_auto": (
                f"python3 tools/resume_training.py "
                f"--out-dir {effective_stage_dir} --step 6600 --target-step 7000 "
                f"--chunk-steps 25 --train-file {corpus_dir}/phase1_train.jsonl"
            ),
        },
    }

    manifest_path = workspace_root / "training_suite_manifest.json"
    manifest_text = json.dumps(suite_report, indent=2, ensure_ascii=False)
    manifest_path.write_text(manifest_text, encoding="utf-8")
    manifest_sha = hashlib.sha256(manifest_text.encode("utf-8")).hexdigest()
    manifest_path.with_suffix(".json.sha256").write_text(
        manifest_sha + "\n", encoding="utf-8"
    )
    suite_report["manifest_path"] = str(manifest_path)
    suite_report["manifest_sha256"] = manifest_sha
    return suite_report


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Prepare and verify the ZYRQUEN V2 training corpus, workspace, and Step 6600 preflight"
    )
    ap.add_argument("--corpus-dir", type=Path, default=DEFAULT_CORPUS_DIR)
    ap.add_argument("--workspace-root", type=Path, default=DEFAULT_WORKSPACE_ROOT)
    ap.add_argument("--stage-dir", type=Path, default=None)
    ap.add_argument(
        "--search-roots",
        nargs="+",
        type=Path,
        default=list(DEFAULT_SEARCH_ROOTS),
    )
    ap.add_argument("--checkpoint", type=Path, default=None)
    ap.add_argument("--expected-sha256", default="auto")
    ap.add_argument("--require-cuda", action="store_true")
    ap.add_argument("--require-step6600", action="store_true")
    ap.add_argument("--skip-dry-run", action="store_true")
    ap.add_argument("--rebuild-cuda-package", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    rep = prepare_training_suite(
        corpus_dir=args.corpus_dir,
        workspace_root=args.workspace_root,
        stage_dir=args.stage_dir,
        search_roots=args.search_roots,
        explicit_checkpoint=args.checkpoint,
        expected_sha256=args.expected_sha256,
        require_cuda=args.require_cuda,
        run_dry_run=not args.skip_dry_run,
        rebuild_cuda_package=args.rebuild_cuda_package,
    )

    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print("=== ZYRQUEN V2 Training Suite Preparation ===")
        print(f"Corpus & pipeline ready   : {rep['corpus_and_pipeline_ready']}")
        print(
            f"Corpus counts (P1/P2/All) : {rep['corpus']['phase1_count']} / "
            f"{rep['corpus']['phase2_count']} / {rep['corpus']['combined_count']}"
        )
        print(f"Combined corpus SHA-256   : {rep['corpus']['fingerprints']['combined_dataset_sha256']}")
        print(f"Dry-run audit passed      : {rep['corpus']['dryrun_passed']}")
        if rep["cuda_package"]:
            print(
                f"CUDA package zip          : {rep['cuda_package']['package_path']} "
                f"(sha256={rep['cuda_package']['sha256']})"
            )
        print(
            f"Runtime GPU / Drive       : cuda={rep['runtime']['cuda_available']} | "
            f"drive={rep['runtime']['google_drive_mounted']}"
        )
        print(f"Ready for Step 6600 run   : {rep['ready_to_resume_step6600_training']}")
        if rep["step6600_preflight"]["blocking_reasons"]:
            print(
                "Step 6600 blockers        : "
                + ", ".join(rep["step6600_preflight"]["blocking_reasons"])
            )
        print(f"Suite manifest            : {rep['manifest_path']}")

    if not rep["corpus_and_pipeline_ready"]:
        return 2
    if (args.require_step6600 or args.require_cuda) and not rep["ready_to_resume_step6600_training"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
