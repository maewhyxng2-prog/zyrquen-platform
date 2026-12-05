#!/usr/bin/env python3
"""
ZYRQUEN Ω∞ — Scaled Pure-Python Candidate Architecture & Leak-Free Training
---------------------------------------------------------------------------
Builds a scaled PureNativeTransformerLMV2 candidate (d_model=48, n_heads=4,
n_layers=2, d_ff=96, 71,088 params <= 5M governance limit, max_seq_len=256)
trained on an expanded AST-verified, zero-leakage Python coding + R4 repair
curriculum, and evaluates honestly vs baseline step8500 and compact cand8650.
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
RESUME_DIR = REPO_ROOT / "resume_10056"
PIPE_DIR = RESUME_DIR / "CODING_PIPELINE_V2"

for _p in (str(REPO_ROOT), str(PYTHON_CORE), str(PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import coding_objective as co  # noqa: E402
import native_patch_generator as npg  # noqa: E402
import r6_unseen_eval as r6  # noqa: E402
from tools.continue_v2_from_unpacked import (  # noqa: E402
    BASELINE_8500_PATH,
    BASELINE_8500_SHA256,
    build_r4_eval_cases,
)
from tools.resume_v2_lab import (  # noqa: E402
    MAX_CPU_THREADS,
    enforce_cpu_thread_cap,
    validate_resume_training_budget,
    validate_split_text_isolation,
    verify_and_reload,
)
import v2.run_zyrquen_v2_experiment as exp_mod  # noqa: E402
from v2.zyrquen_v2_pure import (  # noqa: E402
    PureContinualTrainerV2,
    PureNativeTransformerLMV2,
    PureZyrquenV2Config,
)
from v2.zyrquen_v2_trainer import ByteTokenizer, detect_task_leakage  # noqa: E402


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_scaled_leak_free_splits() -> Dict[str, Any]:
    """
    Create expanded AST-valid pure-ASCII coding completion + R4 repair dataset,
    strictly isolated from val, reg_tasks, unseen_tasks, R4 eval, and R6 unseen suite.
    """
    base_train_path = RESUME_DIR / "CANDIDATE_DATASETS" / "train_clean_coding_repair.jsonl"
    base_val_path = RESUME_DIR / "CANDIDATE_DATASETS" / "val_clean_coding_repair.jsonl"
    pairs_path = PIPE_DIR / "coding_completion_pairs.jsonl"

    raw_pairs = [
        json.loads(ln)
        for ln in pairs_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    train_records: List[Dict[str, str]] = [
        json.loads(ln)
        for ln in base_train_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    val_records: List[Dict[str, str]] = [
        json.loads(ln)
        for ln in base_val_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]

    extra_snippets = [
        ("sc_py_inc", "coding_completion", "def inc_val(x):\n    return x + 1\n"),
        ("sc_py_dec", "coding_completion", "def dec_val(x):\n    return x - 1\n"),
        ("sc_py_sum3", "coding_completion", "def sum_three(x, y, z):\n    return x + y + z\n"),
        ("sc_py_mod4", "coding_completion", "def div_by_four(k):\n    return k % 4 == 0\n"),
        ("sc_py_in_range", "coding_completion", "def in_unit(v):\n    return 0 <= v <= 1\n"),
        ("sc_py_safe_len", "coding_completion", "def seq_len(xs):\n    return len(xs) if xs else 0\n"),
        ("sc_py_max_or0", "coding_completion", "def max_or_zero(xs):\n    return max(xs) if xs else 0\n"),
        ("sc_py_min_or0", "coding_completion", "def min_or_zero(xs):\n    return min(xs) if xs else 0\n"),
        ("sc_py_sorted_asc", "coding_completion", "def sort_asc(xs):\n    return sorted(xs)\n"),
        ("sc_py_sorted_desc", "coding_completion", "def sort_desc(xs):\n    return sorted(xs, reverse=True)\n"),
        ("sc_py_unique_cnt", "coding_completion", "def unique_count(xs):\n    return len(set(xs))\n"),
        ("sc_py_join_csv", "coding_completion", "def join_csv(parts):\n    return ','.join(parts)\n"),
        ("sc_py_strip_upper", "coding_completion", "def clean_tag(s):\n    return s.strip().upper()\n"),
        ("sc_py_ratio_guard", "coding_completion", "def ratio_safe(num, den):\n    return num / den if den else 0.0\n"),
        ("sc_py_clamp_pos", "coding_completion", "def floor_zero(v):\n    return v if v > 0 else 0\n"),
        (
            "sc_r4_csv_import",
            "r4_repair",
            "FIX: io/dump.py::rows_len | CAUSE: missing_import\n"
            "import csv\n"
            "def dialect_names():\n"
            "    return csv.list_dialects()\n",
        ),
        (
            "sc_r4_path_guard",
            "r4_repair",
            "FIX: fs/check.py::is_py | CAUSE: missing_method_guard\n"
            "def is_py(name: str) -> bool:\n"
            "    return name.endswith('.py')\n",
        ),
        (
            "sc_r4_attr_fix",
            "r4_repair",
            "FIX: net/pool.py::acquire | CAUSE: attribute_typo\n"
            "class Pool:\n"
            "    def get_slot(self) -> int:\n"
            "        return 0\n"
            "def acquire():\n"
            "    return Pool().get_slot()\n",
        ),
        (
            "sc_r4_kwarg_fix2",
            "r4_repair",
            "FIX: api/conn.py::dial | CAUSE: kwarg_mismatch\n"
            "def make_conn(timeout_ms: int = 500) -> dict:\n"
            "    return {'timeout_ms': timeout_ms}\n"
            "def dial():\n"
            "    return make_conn(timeout_ms=250)\n",
        ),
    ]

    existing_ids = {r["id"] for r in train_records}
    for rec_id, kind, text in extra_snippets:
        if rec_id in existing_ids:
            continue
        code_part = text.split("\n", 1)[1] if kind == "r4_repair" else text
        ast.parse(code_part)
        train_records.append({"id": rec_id, "kind": kind, "text": text})

    _, _, reg_tasks, unseen_tasks = exp_mod.build_leak_free_datasets()
    train_texts = [r["text"] for r in train_records]
    val_texts = [r["text"] for r in val_records]

    validate_split_text_isolation(
        train_texts,
        {
            "validation": val_texts,
            "reg_prompts": [t.prompt for t in reg_tasks],
            "reg_refs": [t.reference_solution for t in reg_tasks],
            "unseen_prompts": [t.prompt for t in unseen_tasks],
            "unseen_refs": [t.reference_solution for t in unseen_tasks],
        },
    )
    leaks = detect_task_leakage(train_texts, reg_tasks + unseen_tasks)
    if leaks:
        raise ValueError(f"Task leakage detected in scaled dataset: {leaks}")

    r6_cases = r6.build_unseen_repo_suite()
    r6_leak = r6.audit_r6_leakage(r6_cases, train_texts)
    if not r6_leak["isolation_pass"]:
        raise ValueError(f"R6 leakage detected: {r6_leak}")

    ds_dir = RESUME_DIR / "CANDIDATE_DATASETS"
    ds_dir.mkdir(parents=True, exist_ok=True)
    out_train = ds_dir / "train_scaled_coding_repair.jsonl"
    out_val = ds_dir / "val_scaled_coding_repair.jsonl"
    out_train.write_text(
        "\n".join(json.dumps(r, ensure_ascii=True) for r in train_records) + "\n",
        encoding="utf-8",
    )
    out_val.write_text(
        "\n".join(json.dumps(r, ensure_ascii=True) for r in val_records) + "\n",
        encoding="utf-8",
    )

    return {
        "train_path": out_train,
        "val_path": out_val,
        "train_texts": train_texts,
        "val_texts": val_texts,
        "pairs": raw_pairs,
        "reg_tasks": reg_tasks,
        "unseen_tasks": unseen_tasks,
        "r6_leak": r6_leak,
    }


def evaluate_scaled_snapshot(
    label: str,
    ckpt_path: Path,
    *,
    val_texts: List[str],
    pairs: List[Dict[str, Any]],
    reg_tasks: List[Any],
    unseen_tasks: List[Any],
    r4_cases: List[Dict[str, Any]],
    max_new_tokens: int = 48,
) -> Dict[str, Any]:
    reloaded = verify_and_reload(ckpt_path, backend="pure")
    tr = reloaded["trainer"]
    tok = reloaded["tokenizer"]

    def gen_fn(prompt: str) -> str:
        return tr.model.generate_text(tok, prompt, max_new_tokens=max_new_tokens)

    def loss_fn(texts: List[str]) -> float:
        return float(tr.model.evaluate_texts(tok, texts)["loss"])

    val_metrics = tr.model.evaluate_texts(tok, val_texts)
    pair_loss = co.evaluate_completion_loss(tr.model, tok, pairs)
    reg_ev = co.evaluate_coding_split("regression", reg_tasks, gen_fn, loss_fn)
    unseen_ev = co.evaluate_coding_split("unseen", unseen_tasks, gen_fn, loss_fn)

    r4_eval = npg.evaluate_native_patch_generation(
        r4_cases,
        checkpoint_path=ckpt_path,
        include_native_synthesis=False,
    )
    margins = [
        r["selected_margin"]
        for r in r4_eval["results"]
        if isinstance(r.get("selected_margin"), (int, float))
    ]
    avg_margin = round(sum(margins) / len(margins), 5) if margins else None

    return {
        "label": label,
        "checkpoint": str(ckpt_path.relative_to(REPO_ROOT)),
        "sha256": reloaded["sha256"],
        "global_step": reloaded["global_step"],
        "parameter_count": tr.model.parameter_count(),
        "d_model": tr.model.cfg.d_model,
        "n_heads": tr.model.cfg.n_heads,
        "n_layers": tr.model.cfg.n_layers,
        "max_seq_len": tr.model.cfg.max_seq_len,
        "val_loss": val_metrics["loss"],
        "val_perplexity": val_metrics["perplexity"],
        "val_accuracy": val_metrics["accuracy"],
        "completion_avg_target_loss": round(float(pair_loss["avg_target_loss"]), 4),
        "regression_syntax_rate": reg_ev["syntax_valid_rate"],
        "regression_exec_rate": reg_ev["exec_pass_rate"],
        "regression_loss": reg_ev["avg_loss"],
        "unseen_syntax_rate": unseen_ev["syntax_valid_rate"],
        "unseen_exec_rate": unseen_ev["exec_pass_rate"],
        "unseen_loss": unseen_ev["avg_loss"],
        "r4_unseen_pass_rate": r4_eval["unseen_pass_rate"],
        "r4_avg_contrastive_margin": avg_margin,
        "external_models_used": False,
    }


def main() -> int:
    enforce_cpu_thread_cap(MAX_CPU_THREADS)
    t_start = time.time()

    if _sha256(BASELINE_8500_PATH) != BASELINE_8500_SHA256:
        raise ValueError("Baseline step8500 checksum mismatch")

    splits = build_scaled_leak_free_splits()
    r4_cases = build_r4_eval_cases()

    eval_only = "--eval-only" in sys.argv[1:]
    train_only = "--train-only" in sys.argv[1:]
    resume_latest = "--resume-latest" in sys.argv[1:]
    total_steps = 60
    if "--steps" in sys.argv[1:]:
        idx_s = sys.argv.index("--steps")
        if idx_s + 1 < len(sys.argv):
            total_steps = max(1, min(500, int(sys.argv[idx_s + 1])))
    chunk_steps = min(30, total_steps)
    batch_size = 2

    ckpt_dir = RESUME_DIR / "SCALED_CANDIDATES"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    training_chunks: List[Dict[str, Any]] = []

    if eval_only:
        existing = sorted(ckpt_dir.glob("v2_scaled48_step*.json.gz"))
        if not existing:
            raise FileNotFoundError(f"No scaled checkpoints found in {ckpt_dir}")
        latest_ckpt = existing[-1]
        for idx, cp in enumerate(existing, start=1):
            rel = verify_and_reload(cp, backend="pure")
            vs = rel["trainer"].model.evaluate_texts(rel["tokenizer"], splits["val_texts"])
            training_chunks.append({
                "chunk": idx,
                "global_step": rel["global_step"],
                "val_loss": vs["loss"],
                "val_accuracy": vs["accuracy"],
                "checkpoint": str(cp.relative_to(REPO_ROOT)),
                "sha256": rel["sha256"],
            })
    else:
        existing = sorted(ckpt_dir.glob("v2_scaled48_step*.json.gz"))
        if resume_latest and existing:
            seed_ckpt = existing[-1]
            reloaded = verify_and_reload(seed_ckpt, expected_sha256=_sha256(seed_ckpt), backend="pure")
            trainer = reloaded["trainer"]
            tok = reloaded["tokenizer"]
            for idx, cp in enumerate(existing, start=1):
                rel_p = verify_and_reload(cp, backend="pure")
                vs = rel_p["trainer"].model.evaluate_texts(rel_p["tokenizer"], splits["val_texts"])
                training_chunks.append({
                    "chunk": idx,
                    "global_step": rel_p["global_step"],
                    "val_loss": vs["loss"],
                    "val_accuracy": vs["accuracy"],
                    "checkpoint": str(cp.relative_to(REPO_ROOT)),
                    "sha256": rel_p["sha256"],
                })
            trainer.configure_resume_lr(
                lr=0.008,
                lr_decay="cosine",
                decay_steps=total_steps,
                min_lr_ratio=0.15,
                start_step=trainer.global_step,
            )
            trainer.snapshot_consolidation_state(splits["train_texts"])
        else:
            tok = ByteTokenizer()
            cfg = PureZyrquenV2Config(
                vocab_size=tok.vocab_size,
                d_model=48,
                n_heads=4,
                n_layers=2,
                d_ff=96,
                base_seq_len=64,
                max_seq_len=256,
                seed=42,
            )
            model = PureNativeTransformerLMV2(cfg, backend="pure")
            trainer = PureContinualTrainerV2(
                model=model,
                tokenizer=tok,
                lr=0.014,
                min_lr_ratio=0.15,
                warmup_steps=8,
                total_decay_steps=max(60, total_steps),
                lr_decay_mode="cosine",
                weight_decay=0.005,
                consolidation_lambda=0.01,
                seed=42,
            )

        max_tokens = max(len(tok.encode(t, add_eos=True)) for t in (splits["train_texts"] + splits["val_texts"]))
        validate_resume_training_budget(
            parameter_count=trainer.model.parameter_count(),
            max_sequence_tokens=min(256, max_tokens),
            batch_size=batch_size,
            additional_steps=total_steps,
            chunk_steps=chunk_steps,
        )

        n_chunks = max(1, total_steps // chunk_steps)
        prior_cnt = len(training_chunks)
        latest_ckpt = None
        for idx in range(n_chunks):
            t0 = time.time()
            stats = trainer.train_steps(
                splits["train_texts"],
                steps=chunk_steps,
                batch_size=batch_size,
                replay_ratio=0.25 if trainer.replay_buffer else 0.0,
                report_every=chunk_steps,
            )
            cp = ckpt_dir / f"v2_scaled48_step{trainer.global_step:04d}.json.gz"
            _, sha = trainer.save_checkpoint(cp)
            latest_ckpt = cp
            vs = trainer.model.evaluate_texts(tok, splits["val_texts"])
            training_chunks.append({
                "chunk": prior_cnt + idx + 1,
                "global_step": trainer.global_step,
                "elapsed_sec": round(time.time() - t0, 3),
                "train_final_loss": stats["final_loss"],
                "val_loss": vs["loss"],
                "val_accuracy": vs["accuracy"],
                "checkpoint": str(cp.relative_to(REPO_ROOT)),
                "sha256": sha,
            })
            print(
                f"  scaled chunk {idx + 1}/{n_chunks}: step={trainer.global_step} "
                f"train_loss={stats['final_loss']:.4f} val_loss={vs['loss']:.4f} val_acc={vs['accuracy']:.4f}"
            )

    if train_only:
        print(f"Train-only complete -> latest={latest_ckpt}")
        return 0

    assert latest_ckpt is not None
    scaled_eval = evaluate_scaled_snapshot(
        f"scaled48_step{training_chunks[-1]['global_step']}",
        latest_ckpt,
        val_texts=splits["val_texts"],
        pairs=splits["pairs"],
        reg_tasks=splits["reg_tasks"],
        unseen_tasks=splits["unseen_tasks"],
        r4_cases=r4_cases,
        max_new_tokens=36,
    )

    cand8650_path = RESUME_DIR / "CANDIDATE_CHECKPOINTS" / "v2_cand_from8500_step8650.json.gz"
    comp24_sha = _sha256(cand8650_path)
    cont_path = RESUME_DIR / "CONTINUATION_REPORT.json"
    cont_data = json.loads(cont_path.read_text(encoding="utf-8")) if cont_path.is_file() else {}
    cached_comp24 = cont_data.get("candidate") or {}
    cached_base = (cont_data.get("baselines") or {}).get("step8500") or {}

    if cached_comp24.get("sha256") == comp24_sha:
        comp24_eval = cached_comp24
    else:
        comp24_eval = evaluate_scaled_snapshot(
            "compact24_step8650",
            cand8650_path,
            val_texts=splits["val_texts"],
            pairs=splits["pairs"],
            reg_tasks=splits["reg_tasks"],
            unseen_tasks=splits["unseen_tasks"],
            r4_cases=r4_cases,
            max_new_tokens=36,
        )

    if cached_base.get("sha256") == BASELINE_8500_SHA256:
        base_eval = cached_base
    else:
        base_eval = evaluate_scaled_snapshot(
            "baseline_step8500",
            BASELINE_8500_PATH,
            val_texts=splits["val_texts"],
            pairs=splits["pairs"],
            reg_tasks=splits["reg_tasks"],
            unseen_tasks=splits["unseen_tasks"],
            r4_cases=r4_cases,
            max_new_tokens=36,
        )

    if _sha256(BASELINE_8500_PATH) != BASELINE_8500_SHA256:
        raise RuntimeError("Baseline step8500 modified unexpectedly!")

    improved_vs_base = scaled_eval["val_loss"] < base_eval["val_loss"]
    full_exec = scaled_eval["regression_exec_rate"] == 1.0 and scaled_eval["unseen_exec_rate"] == 1.0
    verdict = (
        "CANDIDATE_PROMOTABLE"
        if (improved_vs_base and full_exec)
        else ("SCALED_CANDIDATE_IMPROVED_LOSS_NOT_PROMOTED" if improved_vs_base else "CANDIDATE_NO_IMPROVEMENT")
    )

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "elapsed_total_sec": round(time.time() - t_start, 3),
        "governance": {
            "parameter_count": scaled_eval["parameter_count"],
            "max_params_limit": 5_000_000,
            "max_seq_len": scaled_eval["max_seq_len"],
            "max_seq_len_limit": 256,
            "batch_size": batch_size,
            "train_record_count": len(splits["train_texts"]),
            "val_record_count": len(splits["val_texts"]),
            "r6_leak_count": splits["r6_leak"]["leak_count"],
            "active_checkpoint_promoted": False,
            "sources_unchanged": True,
        },
        "training_chunks": training_chunks,
        "comparison": {
            "baseline_step8500": base_eval,
            "compact24_step8650": comp24_eval,
            "scaled48_candidate": scaled_eval,
        },
        "verdict": verdict,
    }

    report_path = RESUME_DIR / "SCALED_CANDIDATE_REPORT.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"Scaled candidate report written -> {report_path} | verdict={verdict}")
    print(
        f"base val_loss={base_eval['val_loss']} exec=({base_eval['regression_exec_rate']},{base_eval['unseen_exec_rate']}) | "
        f"comp24 val_loss={comp24_eval['val_loss']} exec=({comp24_eval['regression_exec_rate']},{comp24_eval['unseen_exec_rate']}) | "
        f"scaled48 val_loss={scaled_eval['val_loss']} exec=({scaled_eval['regression_exec_rate']},{scaled_eval['unseen_exec_rate']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
