"""Prompt-diversity preview builder. Status: PREVIEW_NOT_TRAINING.

Builds no-example prompt variants from existing train rows only.
Does not train, does not modify code_repair_v1, and does not change
the BIG1 / TARGETED2 measurement order.
"""
import collections, hashlib, importlib.util, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "python_core"))
TRAIN = ROOT / "data/code_repair_v1/train.jsonl"
VAL = ROOT / "data/code_repair_v1/validation.jsonl"
OUT = ROOT / "data/prompt_diversity_preview.jsonl"
MANIFEST = ROOT / "docs/experiments/prompt-diversity-preview-20261231.json"
SEED = "prompt-diversity-preview-20261231"

spec_mod = importlib.util.spec_from_file_location(
    "builder", ROOT / "python_core/build_code_repair_dataset.py")
builder = importlib.util.module_from_spec(spec_mod)
spec_mod.loader.exec_module(builder)
FAMILY_SPEC = {f["id"]: f["spec"] for f in builder.FAMILIES}

def load(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

def instantiate_spec(row):
    text = FAMILY_SPEC[row["family"]].replace("$name", row["function_name"])
    for i in range(len(row["args"]) - 1, -1, -1):
        text = text.replace(f"$a{i}", row["args"][i])
    assert "$" not in text, (row["id"], text)
    return text

def pick(rows, family, category, count):
    priorities = (["specification", "edge_cases", "regression", "bug_repair", "repository", "refactoring"]
                  if category == "specification"
                  else ["bug_repair", "regression", "repository"])
    rank = {c: i for i, c in enumerate(priorities)}
    pool = [r for r in rows if r["family"] == family and r["category"] in rank
            and r.get("target", "").lstrip().startswith("def ")]
    if category == "bug_repair":
        pool = [r for r in pool if r.get("source_code")
                and r["source_code"].strip() != r["target"].strip()]
    pool.sort(key=lambda r: (rank[r["category"]],
              hashlib.sha256((SEED + r["id"]).encode()).hexdigest()))
    picked, seen = [], set()
    for r in pool:
        key = (r["function_name"], tuple(r["args"]), r["target"],
               r.get("source_code", "") if category == "bug_repair" else "")
        if key in seen:
            continue
        seen.add(key)
        picked.append(r)
        if len(picked) == count:
            break
    return picked

def write_prompt(variant, sig, spec):
    if variant == "write_should":
        return f"Write a function {sig}. It should {spec}."
    if variant == "write_returns":
        if spec.startswith("return "):
            return f"Write a function {sig} that returns {spec[7:]}."
        return f"Create a function {sig}. It should {spec}."
    if variant == "write_implement":
        return f"Implement {sig} so it will {spec}."
    if variant == "write_create":
        return f"Create a function {sig} that will {spec}. Return code only."
    raise ValueError(variant)

def fix_prompt(variant, sig, spec, source):
    if variant == "fix_should":
        return f"Fix this bug and return corrected code only:\n{source}\nIt should {spec}."
    if variant == "fix_corrected_should":
        return f"Fix this bug and return corrected code only:\n{source}\nThe corrected function should {spec}."
    if variant == "fix_expected_should":
        return f"Repair {sig}. Current code:\n{source}\nExpected behavior: it should {spec}. Return corrected code only."
    if variant == "fix_debug_should":
        return f"Debug and fix {sig}:\n{source}\nIt should {spec}."
    raise ValueError(variant)

def target_passes(row):
    ns = {}
    exec(row["target"], ns)
    fn = ns[row["function_name"]]
    for t in row.get("tests", []) + row.get("edge_tests", []):
        if fn(*t["args"]) != t["expected"]:
            return False
    return True

train, val = load(TRAIN), load(VAL)
families = sorted(FAMILY_SPEC)
write_variants = ["write_should", "write_returns", "write_implement", "write_create"]
fix_variants = ["fix_should", "fix_corrected_should", "fix_expected_should", "fix_debug_should"]
preview, shortages = [], []

for family in families:
    for category, variants in [("specification", write_variants), ("bug_repair", fix_variants)]:
        picked = pick(train, family, category, len(variants))
        if len(picked) < len(variants):
            shortages.append({"family": family, "category": category,
                              "picked": len(picked), "wanted": len(variants)})
        for variant, src in zip(variants, picked):
            sig = f"{src['function_name']}({', '.join(src['args'])})"
            spec = instantiate_spec(src)
            prompt = (write_prompt(variant, sig, spec) if category == "specification"
                      else fix_prompt(variant, sig, spec, src["source_code"]))
            row = dict(src)
            row.update(id=f"pd_preview_{family}_{variant}", source_id=src["id"],
                       variant=variant, source_category=src["category"], prompt=prompt, split="preview_not_training")
            preview.append(row)

preview.sort(key=lambda r: (r["family"], r["variant"]))
prompts = [r["prompt"] for r in preview]
train_prompts = {r["prompt"] for r in train}
val_prompts = {r["prompt"] for r in val}
test_failures = [r["id"] for r in preview if not target_passes(r)]
phrases = ["that returns", "It should", "it should", "Create a function",
           "The corrected function should", "Example:", "Return code only",
           "return corrected code only"]

manifest = {
    "experiment": "PROMPT_DIVERSITY_PREVIEW",
    "status": "PREVIEW_NOT_TRAINING",
    "seed": SEED,
    "rows": len(preview),
    "families": len({r["family"] for r in preview}),
    "rows_per_family": dict(sorted(collections.Counter(r["family"] for r in preview).items())),
    "variants": dict(sorted(collections.Counter(r["variant"] for r in preview).items())),
    "categories": dict(sorted(collections.Counter(r["category"] for r in preview).items())),
    "source_categories": dict(sorted(collections.Counter(r["source_category"] for r in preview).items())),
    "shortages": shortages,
    "prompt_duplicates": len(prompts) - len(set(prompts)),
    "train_prompt_overlap": sum(p in train_prompts for p in prompts),
    "validation_prompt_overlap": sum(p in val_prompts for p in prompts),
    "target_test_failures": test_failures,
    "phrase_counts": {p: sum(p in x for x in prompts) for p in phrases},
    "spec_start_return_families": sum(s.startswith("return ") for s in FAMILY_SPEC.values()),
    "source_ids": [r["source_id"] for r in preview],
}
OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in preview), encoding="utf-8")
manifest["output_sha256"] = hashlib.sha256(OUT.read_bytes()).hexdigest()
MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

print("PD_PREVIEW_ROWS", manifest["rows"], "FAMILIES", manifest["families"])
print("PD_VARIANTS", manifest["variants"])
print("PD_SOURCE_CATEGORIES", manifest["source_categories"])
print("PD_SHORTAGES", shortages)
print("PD_DUPLICATES", manifest["prompt_duplicates"],
      "TRAIN_OVERLAP", manifest["train_prompt_overlap"],
      "VAL_OVERLAP", manifest["validation_prompt_overlap"])
print("PD_TARGET_TEST_FAILURES", test_failures)
print("PD_PHRASES", manifest["phrase_counts"])
print("PD_OUTPUT_SHA256", manifest["output_sha256"])
assert not shortages and not test_failures
assert manifest["prompt_duplicates"] == 0
assert manifest["train_prompt_overlap"] == 0 and manifest["validation_prompt_overlap"] == 0
assert manifest["phrase_counts"]["Example:"] == 0
print("PD_PREVIEW_OK_NOT_TRAINING")
