#!/usr/bin/env python3
from __future__ import annotations

import sys, json, hashlib, time, gc
from pathlib import Path
import numpy as np

ROOT = Path.home() / "zyrquen_termux"
REPO = ROOT / "repo"
sys.path.insert(0, str(REPO / "scripts"))

import zyrquen_runtime as zr
import zyrquen_phone_train as trainer

BASE = ROOT / "weights" / "ZYRQUEN_ONE.pt"
CAND = ROOT / "candidates" / "phone_smoke_limit8.npz"
OUT = ROOT / "evidence" / "phone_compare"
EXPECTED_BASE_SHA = "3e200fb49ef420a5022a4846e0551f8c034046aa04d492980f62c222d1e233e8"
EXPECTED_CAND_SHA = "82b2fb7e066c78009fbaaac7322728c77b461149188737a3aafdf201bc312d91"

VARIANT = zr.DEFAULT_VARIANT
MAX_NEW = 180

PROMPTS = [
    "Write a function add(a, b) that returns a + b.",
    "Write a function reverse_text(s) that returns s reversed.",
    "Write a function divide(a, b) that returns a / b and returns 0 when b equals 0.",
    "Write a function first_item(xs) that returns the first item or None if xs is empty.",
    "Write a function is_even(x) that returns True if x is even.",
    "Write a function last_item(xs) that returns the last item or None if xs is empty.",
    "Write a function clamp(x, low, high) that limits x to the inclusive range.",
    "Write a function count_items(xs) that returns the number of items in xs.",
]

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def generate(model, prompt):
    model.set_rope(VARIANT["rope_style"], VARIANT["rope_theta"])
    tokens = zr.encode_prompt(prompt, VARIANT["bos"], VARIANT["suffix"])
    ids, reason, elapsed = model.generate(
        tokens, MAX_NEW, {257}, stream=False
    )
    return {
        "text": zr.decode_tokens(ids),
        "stop_reason": reason,
        "seconds": round(elapsed, 4),
        "generated_tokens": len(ids),
    }

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    report = {
        "status": "UNVERIFIED",
        "mode": "read-only-base/in-memory-candidate",
        "variant": VARIANT,
        "max_new_tokens": MAX_NEW,
        "base_path": str(BASE),
        "candidate_path": str(CAND),
        "results": [],
    }

    if not BASE.is_file() or not CAND.is_file():
        raise FileNotFoundError("Base or Candidate file missing")

    base_before = sha(BASE)
    cand_before = sha(CAND)
    report["base_sha256_before"] = base_before
    report["candidate_sha256_before"] = cand_before

    if base_before != EXPECTED_BASE_SHA:
        raise RuntimeError("BASE_SHA_MISMATCH: refusing evaluation")
    if cand_before != EXPECTED_CAND_SHA:
        raise RuntimeError("CANDIDATE_SHA_MISMATCH: refusing evaluation")

    print("BASE_SHA_OK", base_before)
    print("CANDIDATE_SHA_OK", cand_before)

    # Load Base using runtime's read-only mmap checkpoint.
    ckpt = zr.Checkpoint(BASE)
    model = zr.ZyrquenModel(
        ckpt, zr.CONFIG,
        rope_style=VARIANT["rope_style"],
        rope_theta=VARIANT["rope_theta"],
    )

    print("BASE_MODEL_LOADED params=", ckpt.param_count())
    for i, prompt in enumerate(PROMPTS, 1):
        result = generate(model, prompt)
        report["results"].append({
            "prompt_id": i, "prompt": prompt,
            "base": result,
        })
        print(f"BASE {i}/{len(PROMPTS)} tokens={result['generated_tokens']} "
              f"time={result['seconds']}s")
        print(result["text"][:500].replace("\n", "\\n"))

    # Load candidate arrays in RAM only; do not modify the checkpoint.
    with np.load(CAND, allow_pickle=False) as data:
        meta = json.loads(str(data["meta"]))
        params = {k: np.array(data[k], dtype=np.float32, copy=True)
                  for k in trainer.PARAM_KEYS}

    if meta.get("base_checkpoint") != BASE.name:
        raise RuntimeError("Candidate base checkpoint name mismatch")
    if meta.get("base_size") != BASE.stat().st_size:
        raise RuntimeError("Candidate base checkpoint size mismatch")

    # Verify exact expected tensor names and shapes.
    expected_shapes = {
        "norm1": (768,), "q": (768,768), "k": (768,768),
        "v": (768,768), "o": (768,768), "norm2": (768,),
        "gate": (2048,768), "up": (2048,768),
        "down": (768,2048), "final_norm": (768,),
        "lm_head": (258,768),
    }
    for key, shape in expected_shapes.items():
        if params[key].shape != shape:
            raise RuntimeError(f"BAD_SHAPE {key}: {params[key].shape}")
        if not np.isfinite(params[key]).all():
            raise RuntimeError(f"NONFINITE {key}")

    # Change only in-memory model references.
    block = trainer.LastBlock(
        params, heads=model.heads, eps=model.eps
    )
    trainer.apply_block_to_model(model, block)
    print("CANDIDATE_APPLIED_IN_MEMORY_ONLY")

    for i, prompt in enumerate(PROMPTS):
        result = generate(model, prompt)
        report["results"][i]["candidate"] = result
        b = report["results"][i]["base"]["text"]
        c = result["text"]
        report["results"][i]["identical_output"] = (b == c)
        print(f"CANDIDATE {i+1}/{len(PROMPTS)} "
              f"tokens={result['generated_tokens']} "
              f"time={result['seconds']}s "
              f"identical={b == c}")
        print(c[:500].replace("\n", "\\n"))

    base_after = sha(BASE)
    cand_after = sha(CAND)
    report["base_sha256_after"] = base_after
    report["candidate_sha256_after"] = cand_after
    report["base_unchanged"] = base_before == base_after
    report["candidate_unchanged"] = cand_before == cand_after
    report["base_file_size"] = BASE.stat().st_size
    report["candidate_file_size"] = CAND.stat().st_size
    report["candidate_metadata"] = meta

    report["status"] = (
        "EVALUATED_UNVERIFIED"
        if report["base_unchanged"] and report["candidate_unchanged"]
        else "FAILED_INTEGRITY"
    )

    stamp = time.strftime("%Y%m%d_%H%M%S")
    path = OUT / f"phone_compare_{stamp}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    digest = sha(path)
    (OUT / f"phone_compare_{stamp}.sha256").write_text(
        f"{digest}  {path.name}\n"
    )

    # Read-back verification
    check = json.loads(path.read_text())
    if check["status"] != report["status"]:
        raise RuntimeError("REPORT_READBACK_FAILED")

    print("\n========== FINAL ==========")
    print("STATUS=", report["status"])
    print("BASE_UNCHANGED=", report["base_unchanged"])
    print("CANDIDATE_UNCHANGED=", report["candidate_unchanged"])
    print("REPORT=", path)
    print("REPORT_SHA256=", digest)

    if not report["base_unchanged"] or not report["candidate_unchanged"]:
        raise RuntimeError("INTEGRITY_FAILURE")

if __name__ == "__main__":
    main()
