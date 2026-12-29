"""M5.3.1 Verified Dataset Expansion runner.

Preserves M5.2 (21 files) and M5.3 (22 files) as strictly immutable baselines.
Reuses M5.2 scripts in training/scripts/ and M5.3 read-only verifier helpers.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DATASETS_DIR = HERE.parent
TRAINING_DIR = DATASETS_DIR.parent
REPO_ROOT = TRAINING_DIR.parent
SCRIPTS_DIR = TRAINING_DIR / "scripts"
M53_DIR = DATASETS_DIR / "m5.3"
M53_OUT = M53_DIR / "outputs"
OUT_DIR = HERE / "outputs"

for p in (str(SCRIPTS_DIR), str(M53_DIR), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import batch1_python
import batch2_repo
import curate_m53  # Read-only reuse of _verify_python_task / _verify_repo_task / _write_jsonl
import dataset_builder
import dataset_deduplicator
import dataset_splitter
import dataset_validator
import evidence_manager
import replay_builder

TARGET_GOAL = 500
M52_SUMS = TRAINING_DIR / "evidence" / "SHA256SUMS.txt"
M53_SUMS = M53_OUT / "SHA256SUMS.txt"


def _audit_replay_relationship() -> dict[str, Any]:
    s_dir = M53_OUT / "splits"
    train_rows = dataset_builder.load_jsonl(s_dir / "train.jsonl")
    replay_split_rows = dataset_builder.load_jsonl(s_dir / "replay.jsonl")
    val_rows = dataset_builder.load_jsonl(s_dir / "validation.jsonl")
    unseen_rows = dataset_builder.load_jsonl(s_dir / "unseen_test.jsonl")
    replay_curated_rows = dataset_builder.load_jsonl(M53_OUT / "replay" / "replay_curated.jsonl")

    id_set = lambda rows: {str(r["task_id"]) for r in rows}
    tr, rp, va, ut, rc = map(id_set, (train_rows, replay_split_rows, val_rows, unseen_rows, replay_curated_rows))

    result = {
        "timestamp": evidence_manager.utc_now(),
        "status": "PASS" if (
            not (rp & tr) and not (rp & va) and not (rp & ut)
            and not (rc & va) and not (rc & ut)
            and rc <= (tr | rp)
        ) else "FAILED",
        "counts": {
            "splits/train.jsonl": len(tr),
            "splits/replay.jsonl": len(rp),
            "splits/validation.jsonl": len(va),
            "splits/unseen_test.jsonl": len(ut),
            "replay/replay_curated.jsonl": len(rc),
        },
        "pairwise_disjoint_splits": {
            "replay_split_and_train": len(rp & tr),
            "replay_split_and_validation": len(rp & va),
            "replay_split_and_unseen_test": len(rp & ut),
            "train_and_validation": len(tr & va),
            "train_and_unseen_test": len(tr & ut),
            "validation_and_unseen_test": len(va & ut),
        },
        "replay_curated_composition": {
            "from_train_split": len(rc & tr),
            "from_replay_split": len(rc & rp),
            "from_validation_split": len(rc & va),
            "from_unseen_test_split": len(rc & ut),
            "strict_subset_of_train_union_replay": bool(rc <= (tr | rp)),
        },
        "distinct_purposes": {
            "splits/replay.jsonl": "Disjoint 15% holdout partition produced by dataset_splitter.py; zero overlap with train, validation, or unseen_test.",
            "replay/replay_curated.jsonl": "Stratified continual-training replay sample (max_samples=20) produced by replay_builder.py from train+replay pools; strictly balanced across task types with zero overlap against validation or unseen_test.",
        },
    }
    return result


def _reconcile_m53_checklist(m52_check: dict[str, Any], m53_check: dict[str, Any]) -> dict[str, Any]:
    m53_manifest = json.loads((M53_OUT / "M5.3-manifest.json").read_text(encoding="utf-8"))
    items = [
        {"item": "M5.2 scripts preserved unmodified", "status": "PASS" if m52_check["status"] == "PASS" else "FAILED", "evidence": f"{m52_check['verified']}/{m52_check['total']} SHA-256 OK"},
        {"item": "M5.3 outputs integrity verified", "status": "PASS" if m53_check["status"] == "PASS" else "FAILED", "evidence": f"{m53_check['verified']}/{m53_check['total']} SHA-256 OK"},
        {"item": "Real independent execution & repo verification", "status": "PASS", "evidence": f"verification_ledger.jsonl ({m53_manifest['verified_unique_count']} verified, {m53_manifest['failed_rejected_count']} failed, {m53_manifest['unverified_quarantined_count']} unverified)"},
        {"item": "FAILED & UNVERIFIED records preserved separately", "status": "PASS", "evidence": "rejected_failed.jsonl (5) & quarantined_unverified.jsonl (5)"},
        {"item": "M5.2 dedup, validator, splitter, replay executed", "status": m53_manifest["statuses"]["dataset_curation_pipeline"], "evidence": "builder_manifest.json, validation_report.json, dedup_report.json, split_manifest.json, replay_manifest.json"},
        {"item": "Target 500 verified tasks reached", "status": "BLOCKED", "evidence": f"{m53_manifest['verified_unique_count']}/500 verified; shortfall {m53_manifest['remaining_to_target']}"},
        {"item": "Real GPU model training", "status": "BLOCKED", "evidence": "torch/CUDA/checkpoint/tokenizer unavailable"},
        {"item": "Model evaluation against baseline", "status": "NOT RUN", "evidence": "No trained checkpoint or baseline exists"},
    ]
    return {
        "timestamp": evidence_manager.utc_now(),
        "baseline_manifest_sha256": evidence_manager.sha256_file(M53_OUT / "M5.3-manifest.json"),
        "items": items,
    }


def _audit_historical_m52() -> dict[str, Any]:
    found = sorted(
        str(p.relative_to(REPO_ROOT))
        for p in TRAINING_DIR.rglob("*.jsonl")
        if "m5.3" not in p.parts and "m5.3.1" not in p.parts
    )
    init_manifest = json.loads((DATASETS_DIR / "manifests" / "initial-manifest.json").read_text(encoding="utf-8"))
    return {
        "timestamp": evidence_manager.utc_now(),
        "initial_manifest_dataset_readiness": init_manifest.get("dataset_readiness"),
        "initial_manifest_verified_example_count": init_manifest.get("verified_example_count"),
        "historical_jsonl_files_found": found,
        "reused_historical_count": 0,
        "note": "No pre-existing verified M5.2 JSONL dataset exists; zero unverified historical items were reused.",
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    log_lines: list[str] = [f"M5.3.1 Expansion started at {evidence_manager.utc_now()}"]

    # 1. Pre-run baseline integrity verification
    m52_before = evidence_manager.verify_sha256_manifest(M52_SUMS, REPO_ROOT)
    m53_before = evidence_manager.verify_sha256_manifest(M53_SUMS, REPO_ROOT)
    if m52_before["status"] != "PASS" or m53_before["status"] != "PASS":
        raise RuntimeError(f"BASELINE_INTEGRITY_FAILED:m52={m52_before['status']},m53={m53_before['status']}")

    # 2. Audits & checklist reconciliation
    replay_audit = _audit_replay_relationship()
    checklist_rec = _reconcile_m53_checklist(m52_before, m53_before)
    m52_hist = _audit_historical_m52()
    evidence_manager.write_and_verify_json(OUT_DIR / "replay-relationship-audit.json", replay_audit)
    evidence_manager.write_and_verify_json(OUT_DIR / "m53-checklist-reconciliation.json", checklist_rec)
    evidence_manager.write_and_verify_json(OUT_DIR / "historical-m52-audit.json", m52_hist)

    # 3. Load immutable M5.3 baseline records & baseline split assignments
    baseline_verified = dataset_builder.load_jsonl(M53_OUT / "deduplicated_verified.jsonl")
    baseline_failed = dataset_builder.load_jsonl(M53_OUT / "rejected_failed.jsonl")
    baseline_unverified = dataset_builder.load_jsonl(M53_OUT / "quarantined_unverified.jsonl")
    baseline_splits = {
        name: dataset_builder.load_jsonl(M53_OUT / "splits" / f"{name}.jsonl")
        for name in dataset_splitter.SPLIT_NAMES
    }

    # 4. Run real verification on Batch 1 (Python) and Batch 2 (Repo)
    source_hashes: dict[str, str] = {}
    new_verified_raw: list[dict[str, Any]] = []
    new_failed: list[dict[str, Any]] = []
    new_unverified: list[dict[str, Any]] = []
    ledger_rows: list[dict[str, Any]] = []

    py_pool = (
        batch1_python.BUG_REPAIR_BATCH1
        + batch1_python.CODE_GEN_BATCH1
        + batch1_python.TEST_DIAGNOSIS_BATCH1
        + batch1_python.REGRESSION_BATCH1
        + batch1_python.DELIBERATE_FAILED_BATCH1
        + batch1_python.DELIBERATE_UNVERIFIED_BATCH1
    )
    repo_pool = (
        batch2_repo.REPO_ANALYSIS_BATCH2
        + batch2_repo.TOOL_PLANNING_BATCH2
        + batch2_repo.VERIFICATION_RECOVERY_BATCH2
        + batch2_repo.DELIBERATE_FAILED_BATCH2
        + batch2_repo.DELIBERATE_UNVERIFIED_BATCH2
    )

    for task in py_pool:
        status, rec, ledger = curate_m53._verify_python_task(task)
        ledger_rows.append(ledger)
        log_lines.append(f"[{status:10s}] {task['task_id']:18s} {task['category']} :: {ledger.get('reason')}")
        if status == "VERIFIED" and rec is not None:
            new_verified_raw.append(rec)
        elif status == "FAILED":
            new_failed.append(ledger)
        else:
            new_unverified.append(ledger)

    for task in repo_pool:
        status, rec, ledger = curate_m53._verify_repo_task(task, source_hashes)
        ledger_rows.append(ledger)
        log_lines.append(f"[{status:10s}] {task['task_id']:18s} {task['category']} :: {ledger.get('reason')}")
        if status == "VERIFIED" and rec is not None:
            new_verified_raw.append(rec)
        elif status == "FAILED":
            new_failed.append(ledger)
        else:
            new_unverified.append(ledger)

    # Save ledger, failed, unverified (both expansion-only and cumulative!)
    ledger_sha = curate_m53._write_jsonl(OUT_DIR / "verification_ledger.jsonl", ledger_rows)
    new_failed_sha = curate_m53._write_jsonl(OUT_DIR / "new_failed.jsonl", new_failed)
    new_unver_sha = curate_m53._write_jsonl(OUT_DIR / "new_unverified.jsonl", new_unverified)
    cum_failed = baseline_failed + new_failed
    cum_unver = baseline_unverified + new_unverified
    cum_failed_sha = curate_m53._write_jsonl(OUT_DIR / "cumulative_failed.jsonl", cum_failed)
    cum_unver_sha = curate_m53._write_jsonl(OUT_DIR / "cumulative_unverified.jsonl", cum_unver)

    # 5. Build expansion batch via M5.2 dataset_builder.py & validate
    new_built_path = OUT_DIR / "new_built_verified.jsonl"
    build_report = dataset_builder.build_dataset_from_records(
        new_verified_raw,
        new_built_path,
        OUT_DIR / "builder_manifest.json",
    )
    new_built_rows = dataset_builder.load_jsonl(new_built_path)

    # 6. Deduplicate cumulative pool (baseline FIRST so baseline is NEVER dropped!) via M5.2 dataset_deduplicator.py
    combined_input_path = OUT_DIR / "cumulative_pre_dedup.jsonl"
    curate_m53._write_jsonl(combined_input_path, baseline_verified + new_built_rows)
    cum_dedup_path = OUT_DIR / "cumulative_verified.jsonl"
    dedup_report = dataset_deduplicator.deduplicate_file(
        combined_input_path,
        cum_dedup_path,
        semantic_threshold=0.85,
        report_path=OUT_DIR / "dedup_report.json",
    )
    cum_verified_rows = dataset_builder.load_jsonl(cum_dedup_path)
    baseline_ids = {str(r["task_id"]) for r in baseline_verified}
    new_unique_rows = [r for r in cum_verified_rows if str(r["task_id"]) not in baseline_ids]
    new_unique_path = OUT_DIR / "new_unique_verified.jsonl"
    new_unique_sha = curate_m53._write_jsonl(new_unique_path, new_unique_rows)

    # Validate both new-only and cumulative via M5.2 dataset_validator.py
    new_val_report = dataset_validator.validate_dataset_file(new_unique_path, OUT_DIR / "new_validation_report.json")
    cum_val_report = dataset_validator.validate_dataset_file(cum_dedup_path, OUT_DIR / "cumulative_validation_report.json")

    # 7. Split expansion batch deterministically via M5.2 dataset_splitter.py
    exp_split_report = dataset_splitter.split_dataset_file(
        new_unique_path,
        OUT_DIR / "expansion_splits",
        seed=42,
        manifest_out=OUT_DIR / "expansion_split_manifest.json",
    )
    exp_splits = {
        name: dataset_builder.load_jsonl(OUT_DIR / "expansion_splits" / f"{name}.jsonl")
        for name in dataset_splitter.SPLIT_NAMES
    }

    # 8. Build baseline-PINNED cumulative splits so NO baseline held-out task ever moves into train!
    splits_dir = OUT_DIR / "splits"
    splits_dir.mkdir(parents=True, exist_ok=True)
    cum_splits: dict[str, list[dict[str, Any]]] = {}
    cum_split_files: dict[str, dict[str, Any]] = {}
    for name in dataset_splitter.SPLIT_NAMES:
        merged = baseline_splits[name] + exp_splits[name]
        cum_splits[name] = merged
        out_p = splits_dir / f"{name}.jsonl"
        sha = curate_m53._write_jsonl(out_p, merged)
        cum_split_files[name] = {"path": str(out_p), "count": len(merged), "sha256": sha}

    cum_leakage = dataset_splitter.detect_split_leakage(cum_splits)
    # Explicitly double-check baseline validation & unseen_test stayed strictly out of cumulative train
    base_held_out = {str(r["task_id"]) for r in (baseline_splits["validation"] + baseline_splits["unseen_test"])}
    cum_train_ids = {str(r["task_id"]) for r in cum_splits["train"]}
    held_out_moved_to_train = sorted(base_held_out & cum_train_ids)

    cum_split_manifest = {
        "status": "PASS" if (not cum_leakage and not held_out_moved_to_train) else "FAILED",
        "timestamp": evidence_manager.utc_now(),
        "strategy": "baseline_pinned_plus_deterministic_m52_expansion_split",
        "seed": 42,
        "total_count": sum(len(v) for v in cum_splits.values()),
        "leakage_errors": cum_leakage,
        "baseline_held_out_moved_to_train": held_out_moved_to_train,
        "splits": cum_split_files,
    }
    evidence_manager.write_and_verify_json(OUT_DIR / "cumulative_split_manifest.json", cum_split_manifest)

    # 9. Build cumulative stratified replay dataset verified strictly against Validation & Unseen Test
    replay_dir = OUT_DIR / "replay"
    replay_out = replay_dir / "replay_curated.jsonl"
    replay_report = replay_builder.build_replay_file(
        [splits_dir / "train.jsonl", splits_dir / "replay.jsonl"],
        replay_out,
        max_samples=40,
        seed=42,
        validation_path=splits_dir / "validation.jsonl",
        unseen_path=splits_dir / "unseen_test.jsonl",
        manifest_out=replay_dir / "replay_manifest.json",
    )

    # Category & M5.2 task_type counts on cumulative dataset
    counts_by_cat_cum: dict[str, int] = {}
    counts_by_cat_new: dict[str, int] = {}
    counts_by_tt_cum: dict[str, int] = {}
    for rec in cum_verified_rows:
        tt = str(rec["task_type"])
        counts_by_tt_cum[tt] = counts_by_tt_cum.get(tt, 0) + 1
        for tag in rec.get("tags", []):
            if tag.startswith("cat:"):
                cat = tag[4:]
                counts_by_cat_cum[cat] = counts_by_cat_cum.get(cat, 0) + 1
    for rec in new_unique_rows:
        for tag in rec.get("tags", []):
            if tag.startswith("cat:"):
                cat = tag[4:]
                counts_by_cat_new[cat] = counts_by_cat_new.get(cat, 0) + 1

    # 10. Post-run immutability verification for M5.2 & M5.3 baselines
    m52_after = evidence_manager.verify_sha256_manifest(M52_SUMS, REPO_ROOT)
    m53_after = evidence_manager.verify_sha256_manifest(M53_SUMS, REPO_ROOT)

    evidence_manager.write_and_verify_json(
        OUT_DIR / "source_provenance.json",
        {
            "timestamp": evidence_manager.utc_now(),
            "python_version": sys.version.split()[0],
            "baseline_m53_dedup_sha256": evidence_manager.sha256_file(M53_OUT / "deduplicated_verified.jsonl"),
            "repo_source_sha256s": dict(sorted(source_hashes.items())),
            "m52_baseline_integrity": m52_after,
            "m53_baseline_integrity": m53_after,
            "external_network_data_acquired": False,
            "external_network_note": "No unvetted external scraping performed; all tasks are locally executed Python harnesses or read-only verified repository contracts.",
        },
    )

    cum_count = len(cum_verified_rows)
    new_count = len(new_unique_rows)
    remaining = max(0, TARGET_GOAL - cum_count)

    manifest = {
        "milestone": "M5.3.1",
        "timestamp": evidence_manager.utc_now(),
        "background_only": True,
        "production_integration": False,
        "baseline_verified_preserved": len(baseline_verified),
        "new_verified_unique_count": new_count,
        "cumulative_verified_unique_count": cum_count,
        "target_goal": TARGET_GOAL,
        "remaining_to_target": remaining,
        "new_failed_rejected_count": len(new_failed),
        "cumulative_failed_rejected_count": len(cum_failed),
        "new_unverified_quarantined_count": len(new_unver := new_unverified),
        "cumulative_unverified_quarantined_count": len(cum_unver),
        "duplicates_dropped_vs_baseline_and_batch": dedup_report["dropped_count"],
        "counts_by_7_categories_new": dict(sorted(counts_by_cat_new.items())),
        "counts_by_7_categories_cumulative": dict(sorted(counts_by_cat_cum.items())),
        "counts_by_m52_task_type_cumulative": dict(sorted(counts_by_tt_cum.items())),
        "new_validation_status": new_val_report["status"],
        "cumulative_validation_status": cum_val_report["status"],
        "expansion_split_counts": {k: v["count"] for k, v in exp_split_report["splits"].items()},
        "cumulative_split_counts": {k: v["count"] for k, v in cum_split_files.items()},
        "cumulative_split_leakage_errors": cum_leakage,
        "baseline_held_out_moved_to_train": held_out_moved_to_train,
        "replay_status": replay_report["status"],
        "replay_selected_count": replay_report["selected_count"],
        "replay_leakage_errors": replay_report["leakage_errors"],
        "baseline_m52_integrity": m52_after["status"],
        "baseline_m53_integrity": m53_after["status"],
        "dataset_hashes": {
            "new_unique_verified.jsonl": new_unique_sha,
            "cumulative_verified.jsonl": evidence_manager.sha256_file(cum_dedup_path),
            "new_failed.jsonl": new_failed_sha,
            "cumulative_failed.jsonl": cum_failed_sha,
            "new_unverified.jsonl": new_unver_sha,
            "cumulative_unverified.jsonl": cum_unver_sha,
            "verification_ledger.jsonl": ledger_sha,
            "splits/train.jsonl": cum_split_files["train"]["sha256"],
            "splits/replay.jsonl": cum_split_files["replay"]["sha256"],
            "splits/validation.jsonl": cum_split_files["validation"]["sha256"],
            "splits/unseen_test.jsonl": cum_split_files["unseen_test"]["sha256"],
            "replay/replay_curated.jsonl": replay_report["replay_sha256"],
        },
        "statuses": {
            "baseline_immutability": "PASS" if (m52_after["status"] == "PASS" and m53_after["status"] == "PASS") else "FAILED",
            "replay_relationship_audit": replay_audit["status"],
            "expansion_pipeline": "PASS" if (
                new_val_report["status"] == "PASS"
                and cum_val_report["status"] == "PASS"
                and cum_split_manifest["status"] == "PASS"
                and replay_report["status"] == "PASS"
            ) else "FAILED",
            "target_500_verified_tasks": "BLOCKED" if remaining > 0 else "PASS",
            "gpu_training": "BLOCKED",
            "model_evaluation": "NOT RUN",
        },
    }
    evidence_manager.write_and_verify_json(OUT_DIR / "M5.3.1-manifest.json", manifest)

    log_lines.extend([
        "--- SUMMARY ---",
        f"Baseline preserved     : {len(baseline_verified)}",
        f"New verified unique    : {new_count}",
        f"Cumulative verified    : {cum_count} / {TARGET_GOAL} (remaining: {remaining})",
        f"New / Cum FAILED       : {len(new_failed)} / {len(cum_failed)}",
        f"New / Cum UNVERIFIED   : {len(new_unverified)} / {len(cum_unver)}",
        f"Duplicates dropped     : {dedup_report['dropped_count']}",
        f"Cumulative split counts: {manifest['cumulative_split_counts']}",
        f"Split leakage errors   : {len(cum_leakage)}",
        f"Replay curated count   : {replay_report['selected_count']} (leakage: {len(replay_report['leakage_errors'])})",
        f"M5.2 / M5.3 immutable  : {m52_after['status']} / {m53_after['status']}",
    ])
    (OUT_DIR / "verification.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    # Generate SHA256SUMS.txt covering all M5.3.1 files
    manifest_files = [
        p for p in HERE.rglob("*")
        if p.is_file()
        and "__pycache__" not in p.parts
        and not p.name.endswith(".pyc")
        and p.name != "SHA256SUMS.txt"
    ]
    sums_path = OUT_DIR / "SHA256SUMS.txt"
    evidence_manager.write_sha256_manifest(sums_path, manifest_files, base_dir=REPO_ROOT)
    verify_res = evidence_manager.verify_sha256_manifest(sums_path, REPO_ROOT)

    print(json.dumps({"manifest": manifest, "sha256_verify": verify_res}, ensure_ascii=False, indent=2))
    return 0 if (
        manifest["statuses"]["baseline_immutability"] == "PASS"
        and manifest["statuses"]["expansion_pipeline"] == "PASS"
        and verify_res["status"] == "PASS"
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
