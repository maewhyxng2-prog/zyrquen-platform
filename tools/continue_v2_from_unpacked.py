#!/usr/bin/env python3
"""
ZYRQUEN Ω∞ — Unpacked Checkpoint Continuation & R4 Evaluation Runner
---------------------------------------------------------------------
Pure Python 3.11 stdlib. Never overwrites existing baselines (step 8500 / step 10056).
Trains a separate Candidate checkpoint under strict governance caps:
  - <= 5,000,000 parameters (V2 compact is 24,024 params)
  - <= 256 max sequence length
  - <= 4 batch size
  - <= 500 steps per experiment
  - <= 2 CPU threads
  - Zero train / validation / unseen text overlap (enforced before training)
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
import tempfile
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
from tools.resume_v2_lab import (  # noqa: E402
    MAX_CPU_THREADS,
    enforce_cpu_thread_cap,
    validate_resume_training_budget,
    validate_split_text_isolation,
    verify_and_reload,
)
import v2.run_zyrquen_v2_experiment as exp_mod  # noqa: E402
from v2.zyrquen_v2_trainer import detect_task_leakage  # noqa: E402

BASELINE_8500_PATH = REPO_ROOT / "v2_long9000_step8500.json.gz"
BASELINE_8500_SHA256 = "71efbeaa03219b36bb6d3da20cbad16fd06963a3881d342dbee8535cb199a955"

BASELINE_10056_PATH = RESUME_DIR / "CHECKPOINT_10056" / "v2_exp_from10026_step10056.json.gz"
BASELINE_10056_SHA256 = "54b9ef82807272a996591b47d59a22bab3ee9472237a11a1631591a54f7fb71f"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_clean_coding_and_repair_splits() -> Dict[str, Any]:
    """
    Build pure-ASCII, AST-verified train and held-out validation records
    combining coding_completion_pairs.jsonl and leak-free Python bug-fix pairs.
    Strictly disjoint from regression_tasks, unseen_tasks, and R4 unseen eval cases.
    """
    pairs_path = PIPE_DIR / "coding_completion_pairs.jsonl"
    raw_pairs = [
        json.loads(ln)
        for ln in pairs_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]

    train_records: List[Dict[str, str]] = []
    for item in raw_pairs:
        code = str(item["full_code"])
        ast.parse(code)
        train_records.append({
            "id": str(item["id"]),
            "kind": "coding_completion",
            "text": code,
        })

    # Disjoint pure-ASCII R4 minimal-repair examples (distinct symbol names & modules from unseen eval)
    repair_train_snippets = [
        (
            "r4_tr_zero_guard",
            "FIX: billing/tax.py::compute_rate | CAUSE: zero_division_unguarded\n"
            "def compute_rate(amount: float, units: int) -> float:\n"
            "    if units == 0:\n"
            "        return 0.0\n"
            "    return amount / units\n",
        ),
        (
            "r4_tr_zero_raise",
            "FIX: metrics/ratio.py::strict_share | CAUSE: zero_division_unguarded\n"
            "def strict_share(part: float, total: float) -> float:\n"
            "    if total == 0:\n"
            "        raise ValueError('total cannot be zero')\n"
            "    return part / total\n",
        ),
        (
            "r4_tr_missing_math_import",
            "FIX: geom/circle.py::circumference | CAUSE: missing_import\n"
            "import math\n"
            "def circumference(radius: float) -> float:\n"
            "    return 2.0 * math.pi * radius\n",
        ),
        (
            "r4_tr_dict_get",
            "FIX: auth/headers.py::extract_scope | CAUSE: key_error_unguarded\n"
            "def extract_scope(meta: dict) -> str:\n"
            "    return str(meta.get('scope', 'read'))\n",
        ),
        (
            "r4_tr_empty_seq",
            "FIX: stats/bounds.py::head_item | CAUSE: index_error_empty\n"
            "def head_item(items: list):\n"
            "    if not items:\n"
            "        return None\n"
            "    return items[0]\n",
        ),
        (
            "r4_tr_kwarg_fix",
            "FIX: cli/options.py::open_session | CAUSE: kwarg_mismatch\n"
            "def build_opts(retries: int = 3) -> dict:\n"
            "    return {'retries': retries}\n"
            "def open_session():\n"
            "    return build_opts(retries=5)\n",
        ),
        (
            "r4_tr_attr_typo",
            "FIX: jobs/worker.py::run_step | CAUSE: attribute_typo\n"
            "class Engine:\n"
            "    def execute_task(self) -> int:\n"
            "        return 1\n"
            "def run_step():\n"
            "    return Engine().execute_task()\n",
        ),
        (
            "r4_tr_json_import",
            "FIX: codec/payload.py::to_wire | CAUSE: missing_import\n"
            "import json\n"
            "def to_wire(data: dict) -> str:\n"
            "    return json.dumps(data, sort_keys=True)\n",
        ),
        (
            "r4_tr_zero_den",
            "FIX: calc/ratio.py::safe_frac | CAUSE: zero_division_unguarded\n"
            "def safe_frac(num: float, den: float) -> float:\n"
            "    if den == 0:\n"
            "        return 0.0\n"
            "    return num / den\n",
        ),
    ]
    extra_coding_snippets = [
        ("tr_sum_ab", "def combine_ab(a, b):\n    return a + b + 1\n"),
        ("tr_mod_three", "def is_mult3(n):\n    return n % 3 == 0\n"),
        ("tr_avg_pair", "def mid_pair(a, b):\n    return (a + b) / 2.0\n"),
        ("tr_nonneg_bool", "def is_nonneg(n):\n    return n >= 0\n"),
    ]
    for rec_id, txt in extra_coding_snippets:
        ast.parse(txt)
        train_records.append({
            "id": rec_id,
            "kind": "coding_completion",
            "text": txt,
        })
    for rec_id, txt in repair_train_snippets:
        # Validate Python body after header
        body = txt.split("\n", 1)[1]
        ast.parse(body)
        train_records.append({
            "id": rec_id,
            "kind": "r4_repair",
            "text": txt,
        })

    # Held-out validation records (zero normalized overlap with train or eval)
    val_records = [
        {
            "id": "val_py_clip",
            "kind": "coding_completion",
            "text": "def clip_nonneg(val):\n    return val if val >= 0 else 0\n",
        },
        {
            "id": "val_py_merge_keys",
            "kind": "coding_completion",
            "text": "def sorted_keys(mapping):\n    return sorted(mapping.keys())\n",
        },
        {
            "id": "val_r4_re_import",
            "kind": "r4_repair",
            "text": (
                "FIX: text/slug.py::only_digits | CAUSE: missing_import\n"
                "import re\n"
                "def only_digits(raw: str) -> str:\n"
                "    return re.sub(r'[^0-9]', '', raw)\n"
            ),
        },
        {
            "id": "val_r4_zero_guard",
            "kind": "r4_repair",
            "text": (
                "FIX: perf/throughput.py::ops_per_sec | CAUSE: zero_division_unguarded\n"
                "def ops_per_sec(ops: int, secs: float) -> float:\n"
                "    if secs == 0:\n"
                "        return 0.0\n"
                "    return ops / secs\n"
            ),
        },
    ]
    for item in val_records:
        code_part = item["text"].split("\n", 1)[1] if item["kind"] == "r4_repair" else item["text"]
        ast.parse(code_part)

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
        raise ValueError(f"Task leakage detected: {leaks}")

    out_dir = RESUME_DIR / "CANDIDATE_DATASETS"
    out_dir.mkdir(parents=True, exist_ok=True)
    train_path = out_dir / "train_clean_coding_repair.jsonl"
    val_path = out_dir / "val_clean_coding_repair.jsonl"
    train_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=True) for r in train_records) + "\n",
        encoding="utf-8",
    )
    val_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=True) for r in val_records) + "\n",
        encoding="utf-8",
    )
    return {
        "train_path": train_path,
        "val_path": val_path,
        "train_texts": train_texts,
        "val_texts": val_texts,
        "pairs": raw_pairs,
        "reg_tasks": reg_tasks,
        "unseen_tasks": unseen_tasks,
    }


def build_r4_eval_cases() -> List[Dict[str, Any]]:
    """Disjoint R4 repository-repair cases (zero overlap with train/val)."""
    return [
        {
            "id": "seen-missing-json",
            "split": "seen",
            "query": "Fix missing json import in serializer",
            "test_paths": ["pkg/test_ser.py"],
            "files": {
                "pkg/__init__.py": "",
                "pkg/ser.py": "def encode_obj(obj):\n    return json.dumps(obj)\n",
                "pkg/test_ser.py": (
                    "import unittest\nfrom pkg.ser import encode_obj\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_ok(self):\n"
                    "        self.assertEqual(encode_obj({'k': 1}), '{\"k\": 1}')\n"
                ),
            },
        },
        {
            "id": "unseen-zero-div-guard",
            "split": "unseen",
            "query": "Fix ZeroDivisionError in avg_score",
            "test_paths": ["core/test_scores.py"],
            "files": {
                "core/__init__.py": "",
                "core/scores.py": "def avg_score(total: float, n: int) -> float:\n    return total / n\n",
                "core/test_scores.py": (
                    "import unittest\nfrom core.scores import avg_score\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_zero(self):\n"
                    "        self.assertEqual(avg_score(10.0, 0), 0.0)\n"
                    "    def test_nonzero(self):\n"
                    "        self.assertEqual(avg_score(10.0, 2), 5.0)\n"
                ),
            },
        },
        {
            "id": "unseen-kwarg-typo",
            "split": "unseen",
            "query": "Fix keyword argument typo between caller and builder",
            "test_paths": ["svc/test_client.py"],
            "files": {
                "svc/__init__.py": "",
                "svc/cfg.py": "def build_client(pool_size: int = 4):\n    return {'pool': pool_size}\n",
                "svc/client.py": "from svc.cfg import build_client\ndef init_client():\n    return build_client(pol_size=8)\n",
                "svc/test_client.py": (
                    "import unittest\nfrom svc.client import init_client\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_init(self):\n"
                    "        self.assertEqual(init_client(), {'pool': 8})\n"
                ),
            },
        },
        {
            "id": "unseen-negative-unrepairable",
            "split": "unseen",
            "query": "Complex semantic sorting bug without structural template",
            "test_paths": ["alg/test_sort.py"],
            "files": {
                "alg/__init__.py": "",
                "alg/sorter.py": "def descending(xs):\n    return list(xs)\n",
                "alg/test_sort.py": (
                    "import unittest\nfrom alg.sorter import descending\n"
                    "class T(unittest.TestCase):\n"
                    "    def test_desc(self):\n"
                    "        self.assertEqual(descending([1, 3, 2]), [3, 2, 1])\n"
                ),
            },
        },
    ]


def evaluate_checkpoint_snapshot(
    label: str,
    ckpt_path: Path,
    *,
    val_texts: List[str],
    pairs: List[Dict[str, Any]],
    reg_tasks: List[Any],
    unseen_tasks: List[Any],
    r4_cases: List[Dict[str, Any]],
) -> Dict[str, Any]:
    reloaded = verify_and_reload(ckpt_path, backend="pure")
    tr = reloaded["trainer"]
    tok = reloaded["tokenizer"]

    def gen_fn(prompt: str) -> str:
        return tr.model.generate_text(tok, prompt, max_new_tokens=24)

    def loss_fn(texts: List[str]) -> float:
        return float(tr.model.evaluate_texts(tok, texts)["loss"])

    val_metrics = tr.model.evaluate_texts(tok, val_texts)
    pair_loss = co.evaluate_completion_loss(tr.model, tok, pairs)
    reg_ev = co.evaluate_coding_split("regression", reg_tasks, gen_fn, loss_fn)
    unseen_ev = co.evaluate_coding_split("unseen", unseen_tasks, gen_fn, loss_fn)

    # Pure contrastive ranking evaluation via R4 engine (no SQLite mutation)
    r4_eval = npg.evaluate_native_patch_generation(
        r4_cases,
        checkpoint_path=ckpt_path,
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
        "r4_unseen_pass_count": r4_eval["unseen_pass_count"],
        "r4_unseen_total": r4_eval["unseen_total"],
        "r4_avg_contrastive_margin": avg_margin,
        "external_models_used": False,
    }


def main() -> int:
    enforce_cpu_thread_cap(MAX_CPU_THREADS)

    assert BASELINE_8500_PATH.is_file(), f"Missing baseline {BASELINE_8500_PATH}"
    assert BASELINE_10056_PATH.is_file(), f"Missing baseline {BASELINE_10056_PATH}"
    sha_8500_before = _sha256(BASELINE_8500_PATH)
    sha_10056_before = _sha256(BASELINE_10056_PATH)
    if sha_8500_before != BASELINE_8500_SHA256:
        raise ValueError(f"Step 8500 SHA-256 mismatch: {sha_8500_before}")
    if sha_10056_before != BASELINE_10056_SHA256:
        raise ValueError(f"Step 10056 SHA-256 mismatch: {sha_10056_before}")

    splits = build_clean_coding_and_repair_splits()
    r4_cases = build_r4_eval_cases()

    eval_only = "--eval-only" in sys.argv[1:]
    resume_latest = "--resume-latest" in sys.argv[1:]
    steps_override: int | None = None
    if "--steps" in sys.argv[1:]:
        idx_s = sys.argv.index("--steps")
        if idx_s + 1 < len(sys.argv):
            steps_override = max(1, min(500, int(sys.argv[idx_s + 1])))

    report_path = RESUME_DIR / "CONTINUATION_REPORT.json"
    cached_baselines: Dict[str, Any] = {}
    if report_path.is_file():
        try:
            prev_rep = json.loads(report_path.read_text(encoding="utf-8"))
            cached_baselines = dict(prev_rep.get("baselines") or {})
        except Exception:
            cached_baselines = {}

    if (
        resume_latest
        and not eval_only
        and cached_baselines.get("step8500", {}).get("sha256") == BASELINE_8500_SHA256
        and cached_baselines.get("step10056", {}).get("sha256") == BASELINE_10056_SHA256
        and cached_baselines.get("step8500", {}).get("r4_avg_contrastive_margin") is not None
    ):
        print("[1/4] Reusing SHA-256-verified baseline evaluations from CONTINUATION_REPORT.json...")
        eval_8500 = cached_baselines["step8500"]
        eval_10056 = cached_baselines["step10056"]
    else:
        print("[1/4] Evaluating immutable baselines (step8500 and step10056)...")
        eval_8500 = evaluate_checkpoint_snapshot(
            "baseline_step8500",
            BASELINE_8500_PATH,
            val_texts=splits["val_texts"],
            pairs=splits["pairs"],
            reg_tasks=splits["reg_tasks"],
            unseen_tasks=splits["unseen_tasks"],
            r4_cases=r4_cases,
        )
        eval_10056 = evaluate_checkpoint_snapshot(
            "baseline_step10056",
            BASELINE_10056_PATH,
            val_texts=splits["val_texts"],
            pairs=splits["pairs"],
            reg_tasks=splits["reg_tasks"],
            unseen_tasks=splits["unseen_tasks"],
            r4_cases=r4_cases,
        )

    cand_dir = RESUME_DIR / "CANDIDATE_CHECKPOINTS"
    cand_dir.mkdir(parents=True, exist_ok=True)
    total_new_steps = steps_override if steps_override is not None else (30 if resume_latest else 60)
    chunk_steps = min(total_new_steps, 30 if resume_latest else 20)
    batch_size = 2

    training_chunks: List[Dict[str, Any]] = []
    latest_cand_path: Path | None = None
    latest_cand_sha: str | None = None
    t_start = time.time()

    if eval_only:
        existing_ckpts = sorted(cand_dir.glob("v2_cand_from8500_step*.json.gz"))
        if not existing_ckpts:
            raise FileNotFoundError(f"No candidate checkpoints found in {cand_dir}")
        for idx, cp in enumerate(existing_ckpts, start=1):
            rel = verify_and_reload(cp, backend="pure")
            val_snap = rel["trainer"].model.evaluate_texts(rel["tokenizer"], splits["val_texts"])
            training_chunks.append({
                "chunk": idx,
                "global_step": rel["global_step"],
                "val_loss": val_snap["loss"],
                "val_accuracy": val_snap["accuracy"],
                "checkpoint": str(cp.relative_to(REPO_ROOT)),
                "sha256": rel["sha256"],
            })
            latest_cand_path = cp
            latest_cand_sha = rel["sha256"]
        lr_audit = {"note": "evaluated_from_saved_candidates", "lr": 0.0025, "lr_decay_mode": "cosine"}
    else:
        existing_ckpts = sorted(cand_dir.glob("v2_cand_from8500_step*.json.gz"))
        if resume_latest and existing_ckpts:
            seed_ckpt = existing_ckpts[-1]
            seed_sha = _sha256(seed_ckpt)
            print(f"[2/4] Resuming from latest candidate {seed_ckpt.name} (+{total_new_steps} steps)...")
            reloaded = verify_and_reload(seed_ckpt, expected_sha256=seed_sha, backend="pure")
            # Keep prior checkpoint history records intact
            for idx, cp in enumerate(existing_ckpts, start=1):
                rel_prev = verify_and_reload(cp, backend="pure")
                val_prev = rel_prev["trainer"].model.evaluate_texts(rel_prev["tokenizer"], splits["val_texts"])
                training_chunks.append({
                    "chunk": idx,
                    "global_step": rel_prev["global_step"],
                    "val_loss": val_prev["loss"],
                    "val_accuracy": val_prev["accuracy"],
                    "checkpoint": str(cp.relative_to(REPO_ROOT)),
                    "sha256": rel_prev["sha256"],
                })
        else:
            print("[2/4] Preparing bounded pure-Python continuation from step8500 -> step8560...")
            reloaded = verify_and_reload(BASELINE_8500_PATH, expected_sha256=BASELINE_8500_SHA256, backend="pure")

        trainer = reloaded["trainer"]
        tok = reloaded["tokenizer"]

        max_tokens = max(
            len(tok.encode(t, add_eos=True))
            for t in (splits["train_texts"] + splits["val_texts"] + list(trainer.replay_buffer))
        )
        validate_resume_training_budget(
            parameter_count=trainer.model.parameter_count(),
            max_sequence_tokens=min(256, max_tokens),
            batch_size=batch_size,
            additional_steps=total_new_steps,
            chunk_steps=chunk_steps,
        )

        # Configure conservative cosine LR and EWC anchor
        lr_audit = trainer.configure_resume_lr(
            lr=0.0022 if resume_latest else 0.0025,
            lr_decay="cosine",
            decay_steps=total_new_steps,
            min_lr_ratio=0.2,
            start_step=trainer.global_step,
        )
        trainer.snapshot_consolidation_state(splits["train_texts"])

        prior_count = len(training_chunks)
        n_chunks = max(1, total_new_steps // chunk_steps)
        for chunk_idx in range(n_chunks):
            t0 = time.time()
            stats = trainer.train_steps(
                splits["train_texts"],
                steps=chunk_steps,
                batch_size=batch_size,
                replay_ratio=0.30 if resume_latest else 0.25,
                report_every=chunk_steps,
            )
            out_path = cand_dir / f"v2_cand_from8500_step{trainer.global_step}.json.gz"
            _, out_sha = trainer.save_checkpoint(out_path)
            latest_cand_path = out_path
            latest_cand_sha = out_sha
            val_snap = trainer.model.evaluate_texts(tok, splits["val_texts"])
            entry = {
                "chunk": prior_count + chunk_idx + 1,
                "global_step": trainer.global_step,
                "elapsed_sec": round(time.time() - t0, 3),
                "train_final_loss": stats["final_loss"],
                "val_loss": val_snap["loss"],
                "val_accuracy": val_snap["accuracy"],
                "checkpoint": str(out_path.relative_to(REPO_ROOT)),
                "sha256": out_sha,
            }
            training_chunks.append(entry)
            print(
                f"  chunk {chunk_idx + 1}/{n_chunks}: step={trainer.global_step} "
                f"train_loss={stats['final_loss']:.4f} val_loss={val_snap['loss']:.4f} "
                f"sha256={out_sha[:16]}..."
            )

    assert latest_cand_path is not None and latest_cand_sha is not None
    cand_label = f"candidate_step{Path(latest_cand_path).stem.split('step')[-1]}"

    print(f"[3/4] Evaluating {cand_label} on coding + R4 patch evaluation...")
    eval_cand = evaluate_checkpoint_snapshot(
        cand_label,
        latest_cand_path,
        val_texts=splits["val_texts"],
        pairs=splits["pairs"],
        reg_tasks=splits["reg_tasks"],
        unseen_tasks=splits["unseen_tasks"],
        r4_cases=r4_cases,
    )

    # Verify original baselines were NEVER touched
    sha_8500_after = _sha256(BASELINE_8500_PATH)
    sha_10056_after = _sha256(BASELINE_10056_PATH)
    sources_unchanged = (
        sha_8500_after == BASELINE_8500_SHA256
        and sha_10056_after == BASELINE_10056_SHA256
    )
    if not sources_unchanged:
        raise RuntimeError("Baseline checkpoint SHA-256 changed unexpectedly!")

    # Honest promotion gate verdict
    improved_val_loss = eval_cand["val_loss"] < eval_8500["val_loss"]
    improved_completion_loss = eval_cand["completion_avg_target_loss"] < eval_8500["completion_avg_target_loss"]
    full_exec_passed = (
        eval_cand["regression_exec_rate"] == 1.0
        and eval_cand["unseen_exec_rate"] == 1.0
    )
    verdict = (
        "CANDIDATE_PROMOTABLE"
        if (improved_val_loss and full_exec_passed)
        else ("CANDIDATE_IMPROVED_LOSS_NOT_PROMOTED" if improved_val_loss else "CANDIDATE_NO_IMPROVEMENT")
    )

    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "elapsed_total_sec": round(time.time() - t_start, 3),
        "governance": {
            "parameter_count": eval_cand["parameter_count"],
            "max_params_limit": 5_000_000,
            "max_seq_len": eval_cand["max_seq_len"],
            "max_seq_len_limit": 256,
            "batch_size": batch_size,
            "steps_executed": total_new_steps,
            "max_steps_limit": 500,
            "lr_config": lr_audit,
            "sources_unchanged": sources_unchanged,
            "active_checkpoint_promoted": False,
        },
        "baselines": {
            "step8500": eval_8500,
            "step10056": eval_10056,
        },
        "candidate": eval_cand,
        "training_chunks": training_chunks,
        "deltas_vs_step8500": {
            "val_loss_delta": round(eval_cand["val_loss"] - eval_8500["val_loss"], 4),
            "completion_target_loss_delta": round(
                eval_cand["completion_avg_target_loss"] - eval_8500["completion_avg_target_loss"], 4
            ),
            "regression_loss_delta": round(eval_cand["regression_loss"] - eval_8500["regression_loss"], 4),
            "unseen_loss_delta": round(eval_cand["unseen_loss"] - eval_8500["unseen_loss"], 4),
            "improved_val_loss": improved_val_loss,
            "improved_completion_loss": improved_completion_loss,
            "full_exec_passed": full_exec_passed,
        },
        "verdict": verdict,
    }

    report_path = RESUME_DIR / "CONTINUATION_REPORT.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"[4/4] Report written to {report_path} | verdict={verdict}")
    print(json.dumps(report["deltas_vs_step8500"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
