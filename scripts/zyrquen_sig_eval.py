#!/usr/bin/env python3
"""Teacher-forced signature/body diagnostic on a cached phone shard.

Compares overlays (parent vs candidate) on identical cached trunk hidden
states: signature loss/acc, body loss, exact name/args/signature under
teacher forcing. Eval only; never trains.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zyrquen_phone_train as pt  # noqa: E402
import numpy as np  # noqa: E402

SIG_RE = re.compile(r"def\s+([A-Za-z_][A-Za-z0-9_]*)\(([^)]*)\)\s*:")


def parse_sig(text: str):
    m = SIG_RE.search(text)
    if not m:
        return None, None
    return m.group(1), m.group(2).replace(" ", "")


def load_overlay_block(path: Path) -> pt.LastBlock:
    data = np.load(path, allow_pickle=False)
    params = {k: np.array(data[k], dtype=np.float32, copy=True)
              for k in pt.PARAM_KEYS}
    return pt.LastBlock(params, heads=6)


def evaluate(block, examples, cache, split_of):
    rows = []
    for i, ex in enumerate(examples):
        x = cache[f"x_{i}"].astype(np.float32)
        positions = cache[f"p_{i}"].tolist()
        labels = np.asarray(cache[f"y_{i}"].tolist())
        logits, _ = block.forward(x)
        pred_rows = logits[np.asarray(positions)]
        pred = np.argmax(pred_rows, axis=-1)
        m = pred_rows.max(axis=-1, keepdims=True)
        log_z = np.log(np.exp(pred_rows - m).sum(axis=-1)) + m[:, 0]
        per_loss = log_z - pred_rows[np.arange(len(labels)), labels]
        sig_len = min(len(ex["target"].splitlines()[0].encode("utf-8")) + 1,
                      len(labels))
        sig_pred_text = bytes(int(t) for t in pred[:sig_len]
                              if t < 256).decode("utf-8", "replace")
        want_name, want_args = parse_sig(ex["target"])
        got_name, got_args = parse_sig(sig_pred_text)
        rows.append({
            "split": split_of[i],
            "sig_loss": float(np.mean(per_loss[:sig_len])),
            "body_loss": float(np.mean(per_loss[sig_len:]))
            if sig_len < len(labels) else 0.0,
            "sig_acc": float(np.mean(pred[:sig_len] == labels[:sig_len])),
            "exact_name": int(got_name is not None and got_name == want_name),
            "exact_args": int(got_args is not None and got_args == want_args),
            "exact_sig": int(np.array_equal(pred[:sig_len], labels[:sig_len])),
        })
    return rows


def report(label: str, rows: list[dict]) -> None:
    for split in ("all", "train", "val"):
        sel = rows if split == "all" else [r for r in rows if r["split"] == split]
        if not sel:
            continue
        n = len(sel)
        print(f"SIG_EVAL {label} split={split} n={n} "
              f"sig_loss={np.mean([r['sig_loss'] for r in sel]):.4f} "
              f"body_loss={np.mean([r['body_loss'] for r in sel]):.4f} "
              f"sig_acc={np.mean([r['sig_acc'] for r in sel]):.3f} "
              f"exact_name={sum(r['exact_name'] for r in sel)}/{n} "
              f"exact_args={sum(r['exact_args'] for r in sel)}/{n} "
              f"exact_sig={sum(r['exact_sig'] for r in sel)}/{n}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Signature diagnostic on cached shard")
    parser.add_argument("--cache", required=True)
    parser.add_argument("--dataset-jsonl", required=True)
    parser.add_argument("--shard-offset", type=int, default=0)
    parser.add_argument("--shard-size", type=int, required=True)
    parser.add_argument("--overlay", action="append", required=True,
                        help="label=path, repeatable")
    args = parser.parse_args()

    examples_all = pt.load_dataset_jsonl(Path(args.dataset_jsonl).expanduser())
    examples = pt.select_shard(examples_all, args.shard_offset, args.shard_size)
    train_ex, val_ex = pt.split_dataset(examples)
    val_prompts = {ex["prompt"] for ex in val_ex}
    split_of = ["val" if ex["prompt"] in val_prompts else "train"
                for ex in examples]
    cache = np.load(Path(args.cache).expanduser(), allow_pickle=False)
    meta = json.loads(str(cache["meta"]))
    print(f"CACHE meta={meta} examples={len(examples)}")
    if pt.dataset_hash(examples) != meta.get("dataset_hash"):
        print("WARNING dataset_hash mismatch: cache may not match this shard")

    for spec in args.overlay:
        label, _, raw_path = spec.partition("=")
        path = Path(raw_path).expanduser()
        started = time.perf_counter()
        block = load_overlay_block(path)
        rows = evaluate(block, examples, cache, split_of)
        report(label, rows)
        print(f"SIG_EVAL_DONE {label} time={time.perf_counter() - started:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
