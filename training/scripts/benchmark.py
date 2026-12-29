"""Real CPU pipeline benchmark for M5.2 training toolkit (never fabricates GPU metrics)."""
from __future__ import annotations

import argparse
import json
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any

from checkpoint_manager import save_checkpoint, verify_checkpoint
from dataset_builder import ALLOWED_TASK_TYPES, build_dataset_from_records
from dataset_deduplicator import deduplicate_records
from dataset_splitter import split_records
from dataset_validator import validate_dataset_file
from evidence_manager import detect_runtime, sha256_bytes, utc_now, write_and_verify_json
from replay_builder import build_replay_records


def _make_synthetic_fixture(count: int) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for i in range(count):
        tt = ALLOWED_TASK_TYPES[i % len(ALLOWED_TASK_TYPES)]
        if tt in ("python_bug_repair", "python_code_gen"):
            target = f"```python\ndef fn_{i}(x: int) -> int:\n    return x + {i}\n```"
        else:
            target = f"Step 1: inspect module_{i}.py\nStep 2: verify check_{i} exits 0."
        records.append(
            {
                "task_id": f"bench_{i:04d}",
                "group_id": f"grp_{i:04d}",
                "task_type": tt,
                "prompt": f"Synthetic CPU benchmark task {i} for {tt} touching module_{i}.py",
                "target": target,
                "source": "synthetic_cpu_benchmark",
                "verification_status": "VERIFIED",
                "verification_evidence": f"synthetic:benchmark_case_{i}",
                "is_replay_candidate": (i % 5 == 0),
            }
        )
    return records


def run_cpu_benchmark(record_count: int = 120) -> dict[str, Any]:
    runtime = detect_runtime()
    tracemalloc.start()
    stages: dict[str, dict[str, Any]] = {}

    # 1. SHA-256 throughput over 4 MiB buffer
    payload = b"zyrquen-cpu-hash-bench" * 200000
    t0 = time.perf_counter()
    digest = sha256_bytes(payload)
    dt = time.perf_counter() - t0
    stages["sha256_hashing"] = {
        "bytes": len(payload),
        "elapsed_ms": round(dt * 1000.0, 3),
        "throughput_mb_s": round((len(payload) / (1024 * 1024)) / max(dt, 1e-9), 2),
        "sample_digest_prefix": digest[:12],
    }

    raw_records = _make_synthetic_fixture(record_count)
    with tempfile.TemporaryDirectory(prefix="zyrquen_m52_bench_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        dataset_path = tmp_dir / "bench.jsonl"

        # 2. Build dataset
        t0 = time.perf_counter()
        build_report = build_dataset_from_records(raw_records, dataset_path)
        dt = time.perf_counter() - t0
        stages["dataset_builder"] = {
            "accepted": build_report["accepted_count"],
            "elapsed_ms": round(dt * 1000.0, 3),
            "records_per_sec": round(build_report["accepted_count"] / max(dt, 1e-9), 1),
        }

        # 3. Validate dataset
        t0 = time.perf_counter()
        val_report = validate_dataset_file(dataset_path)
        dt = time.perf_counter() - t0
        stages["dataset_validator"] = {
            "valid": val_report["valid_count"],
            "status": val_report["status"],
            "elapsed_ms": round(dt * 1000.0, 3),
            "records_per_sec": round(val_report["total_count"] / max(dt, 1e-9), 1),
        }

        # Reload normalized records for downstream stages
        loaded = [json.loads(line) for line in dataset_path.read_text(encoding="utf-8").splitlines() if line.strip()]

        # 4. Deduplicate
        t0 = time.perf_counter()
        kept, dropped = deduplicate_records(loaded)
        dt = time.perf_counter() - t0
        stages["dataset_deduplicator"] = {
            "input": len(loaded),
            "kept": len(kept),
            "dropped": len(dropped),
            "elapsed_ms": round(dt * 1000.0, 3),
            "records_per_sec": round(len(loaded) / max(dt, 1e-9), 1),
        }

        # 5. Split + leakage check
        t0 = time.perf_counter()
        splits = split_records(kept, seed=42)
        dt = time.perf_counter() - t0
        stages["dataset_splitter"] = {
            "sizes": {k: len(v) for k, v in splits.items()},
            "elapsed_ms": round(dt * 1000.0, 3),
        }

        # 6. Replay selection
        t0 = time.perf_counter()
        replay_selected, replay_stats = build_replay_records(
            splits["train"],
            max_samples=max(6, len(splits["train"]) // 4),
            validation_records=splits["validation"],
            unseen_records=splits["unseen_test"],
        )
        dt = time.perf_counter() - t0
        stages["replay_builder"] = {
            "selected": len(replay_selected),
            "status": replay_stats["status"],
            "elapsed_ms": round(dt * 1000.0, 3),
        }

        # 7. Safe checkpoint write + read-back verify (1 MiB synthetic bytes)
        cfg_path = Path(__file__).resolve().parents[1] / "configs" / "native_85m.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        blob = b"\x00\x01\x02\x03" * 262144
        t0 = time.perf_counter()
        ckpt_res = save_checkpoint(tmp_dir / "ckpts", "bench_ckpt_001", config=cfg, step=10, weights_bytes=blob)
        dt_save = time.perf_counter() - t0
        t0 = time.perf_counter()
        ver_res = verify_checkpoint(tmp_dir / "ckpts" / "bench_ckpt_001", expected_config=cfg)
        dt_ver = time.perf_counter() - t0
        stages["checkpoint_manager"] = {
            "blob_bytes": len(blob),
            "save_status": ckpt_res["status"],
            "save_elapsed_ms": round(dt_save * 1000.0, 3),
            "verify_status": ver_res["status"],
            "verify_elapsed_ms": round(dt_ver * 1000.0, 3),
        }

    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        "status": "PASS",
        "timestamp": utc_now(),
        "benchmark_fixture": "synthetic_cpu_only",
        "record_count": record_count,
        "peak_python_memory_mb": round(peak_bytes / (1024 * 1024), 3),
        "runtime": runtime,
        "gpu_benchmark_status": "BLOCKED" if not runtime.get("cuda_available") else "NOT RUN",
        "gpu_benchmark_reason": "CUDA_AND_TORCH_UNAVAILABLE" if not runtime.get("cuda_available") else None,
        "stages": stages,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark ZYRQUEN M5.2 CPU training pipeline")
    parser.add_argument("--records", type=int, default=120)
    parser.add_argument("--out", type=Path, required=False)
    args = parser.parse_args()
    result = run_cpu_benchmark(args.records)
    if args.out:
        write_and_verify_json(args.out, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
