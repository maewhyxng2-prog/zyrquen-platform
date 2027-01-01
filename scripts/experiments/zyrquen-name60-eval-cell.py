# NAME60 read-only evaluation cell. Status: NOT RUN.
# Use after TARGETED2_BODY1 candidate is saved, or to re-measure BASE_CR4.
# No training and no file written. BASE_CR4 is restored in finally.
# Required Colab namespace: model, val, cr2, ev, config.
# Optional namespace variables before exec:
#     EVAL_LABEL = "BASE_CR4" or "TARGETED2_BODY1"
#     EVAL_CKPT_PATH = "/content/drive/.../checkpoint.pt"
#     ROW60_IDS = [60 validation ids]  # exact old NAME60 selection if known
# If ROW60_IDS is not provided, this cell builds ROWS60_V3_DEF_ONLY:
# deterministic round-robin over def-target validation rows only.
# ROWS60_V3_DEF_ONLY is not comparable to old NAME60 and needs its own
# BASE_CR4 baseline. Optional variables are cleared after the run.

import re, collections, torch

required = ["model", "val", "cr2", "ev", "config"]
missing = [name for name in required if name not in globals()]
assert not missing, f"MISSING_NAMESPACE {missing}"

root = globals().get("root", "/content/drive/MyDrive/ZYRQUEN_BACKUP_IMPORT_20261231")
base_path = root + "/ZYRQUEN_CANDIDATE_CR4_BEST_UNVERIFIED.pt"
base_sha = cr2.sha256_file(base_path)
print("NAME60_BASE_SHA256", base_sha)
assert base_sha == "[STRIPPED 65 bytes]"
base_ckpt = torch.load(base_path, map_location="cuda", weights_only=False)
base_state = base_ckpt.get("model_state_dict", base_ckpt.get("state_dict", base_ckpt))

eval_label = globals().get("EVAL_LABEL", "BASE_CR4")
eval_path = globals().get("EVAL_CKPT_PATH", base_path)
eval_sha = cr2.sha256_file(eval_path)
print("NAME60_EVAL_LABEL", eval_label)
print("NAME60_EVAL_CKPT_PATH", eval_path)
print("NAME60_EVAL_CKPT_SHA256", eval_sha)
if eval_label == "BASE_CR4":
    assert eval_path == base_path, "BASE_CR4 label with non-base checkpoint path"
    assert eval_sha == base_sha, "BASE_CR4 label with non-base checkpoint sha"
else:
    assert eval_path != base_path, "candidate label with base checkpoint path"
    assert eval_sha != base_sha, "candidate label with base checkpoint sha"

val_by_id = {r["id"]: r for r in val}
row60_ids = globals().get("ROW60_IDS")
if row60_ids:
    row60_ids = list(row60_ids)
    assert len(row60_ids) == 60, len(row60_ids)
    assert len(set(row60_ids)) == 60, "ROW60_IDS must be unique"
    missing_ids = [i for i in row60_ids if i not in val_by_id]
    assert not missing_ids, f"ROW60_IDS missing from validation {missing_ids}"
    rows = [val_by_id[i] for i in row60_ids]
    selection_label = "ROWS60_EXACT"
else:
    eligible = [r for r in val if r.get("target", "").lstrip().startswith("def ")]
    by_category = collections.defaultdict(list)
    for r in sorted(eligible, key=lambda x: (x.get("category", ""), x["id"])):
        by_category[r.get("category", "")].append(r)
    rows = []
    categories = sorted(by_category)
    idx = 0
    while len(rows) < 60:
        progressed = False
        for category in categories:
            bucket = by_category[category]
            if idx < len(bucket) and len(rows) < 60:
                rows.append(bucket[idx])
                progressed = True
        if not progressed:
            break
        idx += 1
    assert len(rows) == 60, len(rows)
    assert all(r.get("target", "").lstrip().startswith("def ") for r in rows)
    selection_label = "ROWS60_V3_DEF_ONLY_NOT_COMPARABLE_TO_OLD_NAME60"

print("NAME60_SELECTION", selection_label)
print("NAME60_ROW_IDS", [r["id"] for r in rows])
print("NAME60_CATEGORIES", dict(sorted(collections.Counter(r.get("category") for r in rows).items())))
print("NAME60_DEF_TARGET", sum(r.get("target", "").lstrip().startswith("def ") for r in rows), "/", len(rows))

try:
    eval_ckpt = torch.load(eval_path, map_location="cuda", weights_only=False)
    eval_state = eval_ckpt.get("model_state_dict", eval_ckpt.get("state_dict", eval_ckpt))
    model.load_state_dict(eval_state)
    model.eval()

    outputs = {r["id"]: cr2.generate_greedy(
        model, r["prompt"], min(220, len(r["target"].encode()) + 30)) for r in rows}
    tasks = [ev.Task(**{k: r[k] for k in ev.Task.__dataclass_fields__ if k in r}) for r in rows]
    passed, _ = ev.run_suite(tasks, outputs, label=f"NAME60_{eval_label}_{selection_label}")

    name_ok = args_ok = both_ok = no_def = extended = truncated = 0
    misses = []
    for r in rows:
        m = re.search(r"def\s+([A-Za-z_]\w*)\s*\(([^)]*)\)", outputs[r["id"]])
        if not m:
            no_def += 1
            misses.append((r["id"], r["function_name"], None))
            continue
        gen_name = m.group(1)
        gen_args = [a.strip().split("=")[0].strip() for a in m.group(2).split(",") if a.strip()]
        is_name_ok = gen_name == r["function_name"]
        is_args_ok = gen_args == list(r["args"])
        name_ok += int(is_name_ok)
        args_ok += int(is_args_ok)
        both_ok += int(is_name_ok and is_args_ok)
        extended += int(gen_name != r["function_name"] and gen_name.startswith(r["function_name"]))
        truncated += int(gen_name != r["function_name"] and r["function_name"].startswith(gen_name))
        if not is_name_ok:
            misses.append((r["id"], r["function_name"], gen_name))

    print("NAME60_RESULT", eval_label, selection_label, "n", len(rows),
          "executed_pass", passed, "name_ok", name_ok, "args_ok", args_ok,
          "both_ok", both_ok, "no_def", no_def,
          "name_extended", extended, "name_truncated", truncated)
    for miss in misses[:12]:
        print("NAME60_MISS", miss)
finally:
    model.load_state_dict(base_state)
    model.eval()
    for optional_name in ("EVAL_LABEL", "EVAL_CKPT_PATH", "ROW60_IDS"):
        globals().pop(optional_name, None)
    print("NAME60_RESTORED_BASE_CR4")
    print("NAME60_OPTIONAL_NAMESPACE_CLEARED")

print("NAME60_DONE READ ONLY | TRAINING: NOT RUN | NO FILE WRITTEN")
