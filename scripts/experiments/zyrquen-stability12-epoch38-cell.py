"""
STABILITY12_EPOCH38_E1 training cell. Status: NOT RUN.

Base: ZYRQUEN_ONE.pt epoch38, SHA-256 3e200fb49ef420a5022a4846e0551f8c034046aa04d492980f62c222d1e233e8.
Candidate: ZYRQUEN_CANDIDATE_EPOCH38_STABILITY12_E1_UNVERIFIED.pt.
The exact 12 stability prompts are evaluation-only and are asserted absent
from targeted train/validation. Unseen alias names are asserted absent from
targeted train/validation. Candidate is saved separately, is not promoted by
this cell, and the base state is restored in the session at the end.

Required Colab namespace: model, train, val, val120, replay, batch_tensors,
teacher, cr2, ev, config.
"""

import collections
import hashlib
import json
import math
import os
import random
import re
import subprocess
from pathlib import Path

import torch
import torch.nn.functional as F

required = ["model", "train", "val", "val120", "replay", "batch_tensors",
            "teacher", "cr2", "ev", "config"]
missing = [name for name in required if name not in globals()]
assert not missing, f"MISSING_NAMESPACE {missing}"
assert torch.cuda.is_available(), "STABILITY12_FAIL_NO_GPU"
print("STABILITY12_GPU", torch.cuda.get_device_name(0), flush=True)

backup_root = Path("/content/drive/MyDrive/ZYRQUEN_BACKUP")
base_path = backup_root / "ZYRQUEN_ONE.pt"
candidate_path = backup_root / "ZYRQUEN_CANDIDATE_EPOCH38_STABILITY12_E1_UNVERIFIED.pt"
expected_size = 794563684
expected_sha = "3e200fb49ef420a5022a4846e0551f8c034046aa04d492980f62c222d1e233e8"
assert base_path.exists(), f"STABILITY12_BASE_MISSING {base_path}"
assert base_path.stat().st_size == expected_size, base_path.stat().st_size
assert not candidate_path.exists(), f"STABILITY12_CANDIDATE_ALREADY_EXISTS {candidate_path}"

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

base_sha = sha256_file(base_path)
print("STABILITY12_BASE", base_path)
print("STABILITY12_BASE_SHA256", base_sha)
assert base_sha == expected_sha
print("STABILITY12_CANDIDATE_PATH_FREE", candidate_path)

repo = Path("/content/zyrquen_stability12_repo")
branch = "feat/m44-from-zip-20261229"
if (repo / ".git").exists():
    subprocess.run(["git", "-C", str(repo), "fetch", "--depth", "1", "origin", branch], check=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "-f", "FETCH_HEAD"], check=True)
else:
    subprocess.run(["git", "clone", "--depth", "1", "--branch", branch,
                    "https://github.com/maewhyxng2-prog/zyrquen-platform.git", str(repo)], check=True)
repo_head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
print("STABILITY12_REPO_HEAD", repo_head)

data_dir = repo / "data" / "stability12_targeted_v1"
manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))

def load_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

s12_train = load_jsonl(data_dir / "train.jsonl")
s12_val = load_jsonl(data_dir / "validation.jsonl")
s12_unseen = load_jsonl(data_dir / "unseen.jsonl")
assert (len(s12_train), len(s12_val), len(s12_unseen)) == (828, 138, 24)
assert sha256_file(data_dir / "train.jsonl") == manifest["train_sha256"]
assert sha256_file(data_dir / "validation.jsonl") == manifest["validation_sha256"]
assert sha256_file(data_dir / "unseen.jsonl") == manifest["unseen_sha256"]
print("STABILITY12_DATASET_OK", len(s12_train), len(s12_val), len(s12_unseen))
print("STABILITY12_DATASET_SHA256", manifest["train_sha256"], manifest["validation_sha256"], manifest["unseen_sha256"])

def srow(id_, prompt, target, name, args, tests, edge=None):
    return {
        "id": id_, "split": "stability12_eval", "category": "specification",
        "family": name, "output_type": "code", "function_name": name,
        "args": args, "prompt": prompt, "target": target,
        "tests": [{"args": list(a), "expected": e} for a, e in tests],
        "edge_tests": [{"args": list(a), "expected": e} for a, e in (edge or [])],
    }

STABILITY12 = [
    srow("s12_add_write", "Write a function add(a, b) that returns the sum of a and b.",
         "def add(a, b):\n    return a + b", "add", ["a", "b"],
         [((2, 3), 5), ((-1, 1), 0)], [((0, 0), 0)]),
    srow("s12_add_fix", "Fix this bug and return corrected code only:\ndef add(a, b):\n    return a - b\nIt should return a + b.",
         "def add(a, b):\n    return a + b", "add", ["a", "b"],
         [((2, 3), 5), ((-1, 1), 0)], [((0, 0), 0)]),
    srow("s12_reverse_text_write", "Write a function reverse_text(s) that returns the characters of s in reverse order.",
         "def reverse_text(s):\n    return s[::-1]", "reverse_text", ["s"],
         [(("abc",), "cba"), (("hello",), "olleh")], [(("",), "")]),
    srow("s12_reverse_text_fix", "Fix this bug and return corrected code only:\ndef reverse_text(s):\n    return s\nIt should return s reversed.",
         "def reverse_text(s):\n    return s[::-1]", "reverse_text", ["s"],
         [(("abc",), "cba"), (("hello",), "olleh")], [(("",), "")]),
    srow("s12_divide_write", "Write a function divide(a, b) that returns a / b, or 0 when b is 0.",
         "def divide(a, b):\n    if b == 0:\n        return 0\n    return a / b", "divide", ["a", "b"],
         [((6, 3), 2.0), ((6, 0), 0)], [((0, 0), 0)]),
    srow("s12_divide_fix", "Fix this bug and return corrected code only:\ndef divide(a, b):\n    return a / b\nReturn 0 if b equals 0 instead of crashing.",
         "def divide(a, b):\n    if b == 0:\n        return 0\n    return a / b", "divide", ["a", "b"],
         [((6, 3), 2.0), ((6, 0), 0)], [((0, 0), 0)]),
    srow("s12_first_item_write", "Write a function first_item(xs) that returns the first element of xs, or None when xs is empty.",
         "def first_item(xs):\n    if not xs:\n        return None\n    return xs[0]", "first_item", ["xs"],
         [(([10, 20],), 10), (([],), None)], [(([0],), 0)]),
    srow("s12_first_item_fix", "Fix this bug and return corrected code only:\ndef first_item(xs):\n    return xs[0]\nReturn None if xs has no elements instead of crashing.",
         "def first_item(xs):\n    if not xs:\n        return None\n    return xs[0]", "first_item", ["xs"],
         [(([10, 20],), 10), (([],), None)], [(([0],), 0)]),
    srow("s12_parse_number_write", "Write a function parse_number(s) that returns int(s), or 0 when s is not digits.",
         "def parse_number(s):\n    if not s.isdigit():\n        return 0\n    return int(s)", "parse_number", ["s"],
         [(("42",), 42), (("abc",), 0), (("-5",), 0)], [(("",), 0)]),
    srow("s12_parse_number_fix", "Fix this bug and return corrected code only:\ndef parse_number(s):\n    return int(s)\nReturn 0 if s contains non-digit characters instead of crashing.",
         "def parse_number(s):\n    if not s.isdigit():\n        return 0\n    return int(s)", "parse_number", ["s"],
         [(("42",), 42), (("abc",), 0), (("-5",), 0)], [(("",), 0)]),
    srow("s12_get_item_write", "Write a function get_item(xs, i) that returns xs[i], or None when i is out of range.",
         "def get_item(xs, i):\n    if i < 0 or i >= len(xs):\n        return None\n    return xs[i]", "get_item", ["xs", "i"],
         [(([10, 20], 1), 20), (([10], 5), None), (([10], -1), None)], [(([], 0), None)]),
    srow("s12_get_item_fix", "Fix this bug and return corrected code only:\ndef get_item(xs, i):\n    return xs[i]\nReturn None if i is outside the list instead of crashing.",
         "def get_item(xs, i):\n    if i < 0 or i >= len(xs):\n        return None\n    return xs[i]", "get_item", ["xs", "i"],
         [(([10, 20], 1), 20), (([10], 5), None), (([10], -1), None)], [(([], 0), None)]),
]

exact_prompts = {r["prompt"] for r in STABILITY12}
train_val_prompts = {r["prompt"] for r in s12_train + s12_val}
assert not (exact_prompts & train_val_prompts), "STABILITY12_EXACT_PROMPT_LEAK"
train_val_text = "\n".join(r["prompt"] + "\n" + r["target"] for r in s12_train + s12_val)
for name in sorted({r["function_name"] for r in s12_unseen}):
    assert not re.search(r"\b" + re.escape(name) + r"\b", train_val_text), f"STABILITY12_UNSEEN_LEAK {name}"
print("STABILITY12_LEAKAGE_OK exact_prompts_excluded", len(exact_prompts), "unseen_names_absent", 6)

ckpt = torch.load(base_path, map_location="cpu", weights_only=False)
base_state = None
state_key = None
if isinstance(ckpt, dict):
    for key in ["model_state_dict", "state_dict", "model", "net", "network"]:
        value = ckpt.get(key)
        if isinstance(value, dict) and value and all(torch.is_tensor(v) for v in value.values()):
            base_state, state_key = value, key
            break
    if base_state is None and ckpt and all(torch.is_tensor(v) for v in ckpt.values()):
        base_state, state_key = ckpt, "root"
assert base_state is not None, "STABILITY12_STATE_DICT_NOT_FOUND"
model_state = model.state_dict()
missing_keys = sorted(set(model_state) - set(base_state))
extra_keys = sorted(set(base_state) - set(model_state))
shape_mismatch = sorted(k for k in set(model_state) & set(base_state)
                        if tuple(model_state[k].shape) != tuple(base_state[k].shape))
print("STABILITY12_STATE_KEY", state_key, "tensors", len(base_state),
      "params", sum(v.numel() for v in base_state.values()))
print("STABILITY12_STATE_COMPAT missing", len(missing_keys), "extra", len(extra_keys),
      "shape_mismatch", len(shape_mismatch))
if missing_keys or extra_keys or shape_mismatch:
    print("STABILITY12_MISSING_KEYS", missing_keys[:20])
    print("STABILITY12_EXTRA_KEYS", extra_keys[:20])
    print("STABILITY12_SHAPE_MISMATCH", shape_mismatch[:20])
    raise AssertionError("STABILITY12_STATE_INCOMPATIBLE_NO_TRAINING")
base_state_cpu = {k: v.detach().cpu().clone() for k, v in base_state.items()}
model.load_state_dict(base_state_cpu)
model.eval()
print("STABILITY12_BASE_LOADED")

code_replay_pool = [r for r in train if r.get("target", "").lstrip().startswith("def ")]
assert len(code_replay_pool) >= 100, len(code_replay_pool)
print("STABILITY12_CODE_REPLAY_POOL", len(code_replay_pool), "foundation_replay", len(replay))

def signature_stats(rows, outputs):
    name_ok = args_ok = both_ok = no_def = 0
    for row in rows:
        m = re.search(r"def\s+([A-Za-z_]\w*)\s*\(([^)]*)\)", outputs[row["id"]])
        if not m:
            no_def += 1
            continue
        gen_args = [a.strip().split("=")[0].strip() for a in m.group(2).split(",") if a.strip()]
        is_name = m.group(1) == row["function_name"]
        is_args = gen_args == list(row["args"])
        name_ok += int(is_name)
        args_ok += int(is_args)
        both_ok += int(is_name and is_args)
    return name_ok, args_ok, both_ok, no_def

def eval_rows(label, rows):
    model.eval()
    outputs = {r["id"]: cr2.generate_greedy(model, r["prompt"], 160) for r in rows}
    tasks = [ev.Task(**{k: r[k] for k in ev.Task.__dataclass_fields__ if k in r}) for r in rows]
    passed, _ = ev.run_suite(tasks, outputs, label=label)
    name_ok, args_ok, both_ok, no_def = signature_stats(rows, outputs)
    for r in rows:
        print(f"{label}_OUTPUT", r["id"], repr(outputs[r["id"]][:400]), flush=True)
    result = {"passed": passed, "total": len(rows), "name_ok": name_ok,
              "args_ok": args_ok, "both_ok": both_ok, "no_def": no_def,
              "outputs": outputs}
    print(label, "passed", passed, "/", len(rows), "name_ok", name_ok,
          "args_ok", args_ok, "both_ok", both_ok, "no_def", no_def, flush=True)
    return result

def evaluate_all(label):
    model.eval()
    f_outputs = {t.id: cr2.generate_greedy(model, t.prompt, 160) for t in ev.FOUNDATION_TASKS}
    f_pass, _ = ev.run_suite(ev.FOUNDATION_TASKS, f_outputs, label=f"STABILITY12_{label}_FOUNDATION")
    stability = eval_rows(f"STABILITY12_{label}_ORIGINAL12", STABILITY12)
    unseen = eval_rows(f"STABILITY12_{label}_UNSEEN24", s12_unseen)
    t_loss, t_acc, sig_acc = teacher(val120)
    try:
        s_loss, s_acc, s_sig_acc = teacher(s12_val)
    except Exception as exc:
        s_loss, s_acc, s_sig_acc = None, None, None
        print(f"STABILITY12_{label}_TEACHER_S12_VAL_FAIL", repr(exc), flush=True)
    metrics = {
        "foundation": f_pass,
        "stability12": stability["passed"],
        "stability12_name_ok": stability["name_ok"],
        "stability12_args_ok": stability["args_ok"],
        "unseen24": unseen["passed"],
        "unseen24_name_ok": unseen["name_ok"],
        "unseen24_args_ok": unseen["args_ok"],
        "teacher_val120_loss": t_loss,
        "teacher_val120_target_acc": t_acc,
        "teacher_val120_signature_acc": sig_acc,
        "teacher_s12_val_loss": s_loss,
        "teacher_s12_val_target_acc": s_acc,
        "teacher_s12_val_signature_acc": s_sig_acc,
        "stability12_outputs": stability["outputs"],
        "unseen24_outputs": unseen["outputs"],
    }
    print(f"STABILITY12_{label}_METRICS", {k: v for k, v in metrics.items() if not k.endswith("_outputs")}, flush=True)
    return metrics

def apply_body_weights(rows, labels, weights, targeted_count):
    weights = weights.clone().float()
    labels_cpu = labels.detach().cpu()
    for r_idx, row in enumerate(rows[:targeted_count]):
        positions, raw_list = [], []
        for pos, tok in enumerate(labels_cpu[r_idx].tolist()):
            if tok != -100 and 0 <= tok <= 255:
                positions.append(pos)
                raw_list.append(tok)
        raw = bytes(raw_list)
        target = row["target"].strip().encode("utf-8")
        start = raw.rfind(target)
        if start < 0:
            preview = raw[:300].decode("utf-8", errors="replace")
            raise RuntimeError(f"STABILITY12_ALIGNMENT_FAIL row={row['id']} decoded_labels={preview!r}")
        suffix = raw[start + len(target):].strip()
        if suffix:
            raise RuntimeError(f"STABILITY12_ALIGNMENT_FAIL row={row['id']} suffix_after_target={suffix[:120]!r}")
        sig_end = target.find(b"\n")
        assert sig_end >= 0, row["id"]
        for off in range(len(target)):
            weights[r_idx, positions[start + off]] = 0.25 if off <= sig_end else 1.0
        body = target[sig_end + 1:].decode("utf-8", errors="replace")
        for arg in row["args"]:
            for m in re.finditer(r"\b" + re.escape(arg) + r"\b", body):
                for off in range(sig_end + 1 + m.start(), sig_end + 1 + m.end()):
                    weights[r_idx, positions[start + off]] = 3.0
        for m in re.finditer(r"\b(return|if|else|elif|for|while|in|not|and|or|try|except)\b", body):
            for off in range(sig_end + 1 + m.start(), sig_end + 1 + m.end()):
                pos = positions[start + off]
                if float(weights[r_idx, pos]) < 1.5:
                    weights[r_idx, pos] = 1.5
    return weights

base_metrics = evaluate_all("BASE")
assert base_metrics["foundation"] == 6, f"STABILITY12_BASE_FOUNDATION_BROKEN_NO_TRAINING {base_metrics}"
print("STABILITY12_BASE_FOUNDATION_OK 6/6")
print("STABILITY12_BASE_SCORE stability12", base_metrics["stability12"], "/12 unseen24", base_metrics["unseen24"], "/24")

probe_checked = 0
for start in range(0, len(s12_train), 6):
    chunk = s12_train[start:start + 6]
    count = len(chunk)
    if count < 6:
        chunk = chunk + s12_train[:6 - count]
    rows = chunk + [replay[0], code_replay_pool[0]]
    probe_ids, probe_labels, probe_weights = batch_tensors(rows)
    probe_weights = apply_body_weights(rows, probe_labels, probe_weights, 6)
    probe_checked += count
assert probe_checked == len(s12_train)
print("STABILITY12_ALIGNMENT_ALL_OK", probe_checked, "/", len(s12_train))

EPOCHS, PEAK_LR, TARGETED_PER_BATCH = 1, 1.0e-6, 6
steps_per_epoch = math.ceil(len(s12_train) / TARGETED_PER_BATCH)
total_steps = EPOCHS * steps_per_epoch
print("STABILITY12_PLAN epochs", EPOCHS, "steps", total_steps, "peak_lr", PEAK_LR,
      "batch", "6 targeted + 1 foundation replay + 1 code_repair replay")
opt = torch.optim.AdamW(model.parameters(), lr=PEAK_LR, betas=(0.9, 0.95), weight_decay=0.0)
scaler = torch.amp.GradScaler("cuda")
global_step = 0

for epoch in range(1, EPOCHS + 1):
    model.train()
    epoch_rng = random.Random(20270121 + epoch)
    indices = list(range(len(s12_train)))
    epoch_rng.shuffle(indices)
    foundation_order = replay[:]
    epoch_rng.shuffle(foundation_order)
    code_order = code_replay_pool[:]
    epoch_rng.shuffle(code_order)
    f_idx, c_idx, losses = 0, 0, []
    for start in range(0, len(indices), TARGETED_PER_BATCH):
        global_step += 1
        if global_step <= 3:
            lr = PEAK_LR * global_step / 3
        else:
            p = (global_step - 3) / max(1, total_steps - 3)
            lr = PEAK_LR * (0.3 + 0.7 * 0.5 * (1 + math.cos(math.pi * p)))
        opt.param_groups[0]["lr"] = lr
        chunk = indices[start:start + TARGETED_PER_BATCH]
        if len(chunk) < TARGETED_PER_BATCH:
            chunk += indices[:TARGETED_PER_BATCH - len(chunk)]
        rows = [s12_train[i] for i in chunk] + [
            foundation_order[f_idx % len(foundation_order)],
            code_order[c_idx % len(code_order)],
        ]
        f_idx += 1
        c_idx += 1
        input_ids, labels, weights = batch_tensors(rows)
        weights = apply_body_weights(rows, labels, weights, TARGETED_PER_BATCH)
        opt.zero_grad(set_to_none=True)
        with torch.amp.autocast("cuda", dtype=torch.float16):
            logits = cr2.logits_from_output(model(input_ids))
            per = F.cross_entropy(
                logits[:, :-1].float().reshape(-1, logits.size(-1)),
                labels[:, 1:].reshape(-1), ignore_index=-100, reduction="none")
            w = weights[:, 1:].reshape(-1)
            mask = labels[:, 1:].reshape(-1) != -100
            loss = (per * w * mask).sum() / (w * mask).sum()
        scaler.scale(loss).backward()
        scaler.unscale_(opt)
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        scaler.step(opt)
        scaler.update()
        losses.append(float(loss.detach()))
        if global_step % 12 == 0 or global_step == total_steps:
            print("STABILITY12_STEP", global_step, "/", total_steps,
                  "loss_recent", round(sum(losses[-12:]) / len(losses[-12:]), 4),
                  "lr", lr, flush=True)

post_metrics = evaluate_all("EPOCH1")
print("STABILITY12_BASE_METRICS", {k: v for k, v in base_metrics.items() if not k.endswith("_outputs")})
print("STABILITY12_POST_METRICS", {k: v for k, v in post_metrics.items() if not k.endswith("_outputs")})
print("STABILITY12_SCORE foundation", post_metrics["foundation"], "/6",
      "stability12", post_metrics["stability12"], "/12",
      "unseen24", post_metrics["unseen24"], "/24")

if post_metrics["foundation"] == 6:
    candidate_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    torch.save({
        "config": config,
        "base_checkpoint": str(base_path),
        "base_sha256": base_sha,
        "base_epoch": ckpt.get("epoch") if isinstance(ckpt, dict) else None,
        "repo_head": repo_head,
        "dataset_manifest": manifest,
        "model_state_dict": candidate_state,
        "stability12_base_metrics": base_metrics,
        "stability12_post_metrics": post_metrics,
    }, candidate_path)
    print("STABILITY12_SAVED_NOT_PROMOTED", candidate_path)
    print("STABILITY12_SAVED_SIZE", os.path.getsize(candidate_path))
    print("STABILITY12_SAVED_SHA256", sha256_file(candidate_path))
else:
    print("STABILITY12_NO_CANDIDATE_SAVED_FOUNDATION_BROKEN")

model.load_state_dict(base_state_cpu)
model.eval()
print("STABILITY12_RESTORED_BASE_EPOCH38")
print("STABILITY12_DONE_MAIN_NOT_OVERWRITTEN")
