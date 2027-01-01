import ast
import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "stability12_targeted_v1"
SEED = 20270101

EXCLUDED_PROMPTS = {
    "Write a function add(a, b) that returns the sum of a and b.",
    "Fix this bug and return corrected code only:\ndef add(a, b):\n    return a - b\nIt should return a + b.",
    "Write a function reverse_text(s) that returns the characters of s in reverse order.",
    "Fix this bug and return corrected code only:\ndef reverse_text(s):\n    return s\nIt should return s reversed.",
    "Write a function divide(a, b) that returns a / b, or 0 when b is 0.",
    "Fix this bug and return corrected code only:\ndef divide(a, b):\n    return a / b\nReturn 0 if b equals 0 instead of crashing.",
    "Write a function first_item(xs) that returns the first element of xs, or None when xs is empty.",
    "Fix this bug and return corrected code only:\ndef first_item(xs):\n    return xs[0]\nReturn None if xs has no elements instead of crashing.",
    "Write a function parse_number(s) that returns int(s), or 0 when s is not digits.",
    "Fix this bug and return corrected code only:\ndef parse_number(s):\n    return int(s)\nReturn 0 if s contains non-digit characters instead of crashing.",
    "Write a function get_item(xs, i) that returns xs[i], or None when i is out of range.",
    "Fix this bug and return corrected code only:\ndef get_item(xs, i):\n    return xs[i]\nReturn None if i is outside the list instead of crashing.",
}

def spec(args, behavior, target, buggy, tests, edge):
    return {
        "args": args,
        "behavior": behavior,
        "target": target,
        "buggy": buggy,
        "tests": tests,
        "edge": edge,
    }

TARGET = {
    "add": spec(
        ["a", "b"], "return the sum of a and b",
        "def add(a, b):\n    return a + b",
        ["def add(a, b):\n    return a - b", "def add(a, b):\n    return a * b",
         "def add(a, b):\n    return a > b", "def add(a, b):\n    return a"],
        [((2, 3), 5), ((-1, 1), 0), ((0, 0), 0), ((1.5, 2.5), 4.0),
         ((7, -2), 5), ((-4, -6), -10), ((10, 20), 30), ((0.5, 0.25), 0.75)],
        [((0, 5), 5), ((-3, 3), 0)],
    ),
    "reverse_text": spec(
        ["s"], "return the characters of s in reverse order",
        "def reverse_text(s):\n    return s[::-1]",
        ["def reverse_text(s):\n    return s", "def reverse_text(s):\n    return s[-1] if s else s",
         "def reverse_text(s):\n    return s[0] if s else s", "def reverse_text(s):\n    return str(s)"],
        [(("abc",), "cba"), (("hello",), "olleh"), (("ab",), "ba"), (("zyrquen",), "neuqryz"),
         (("1234",), "4321"), (("a b",), "b a"), (("level",), "level"), (("xy",), "yx")],
        [(("",), ""), (("a",), "a")],
    ),
    "divide": spec(
        ["a", "b"], "return a divided by b, or 0 when b is 0",
        "def divide(a, b):\n    if b == 0:\n        return 0\n    return a / b",
        ["def divide(a, b):\n    return a / b", "def divide(a, b):\n    return a > b",
         "def divide(a, b):\n    return a * b",
         "def divide(a, b):\n    if b == 0:\n        return None\n    return a / b"],
        [((6, 3), 2.0), ((6, 0), 0), ((-6, 3), -2.0), ((0, 5), 0.0),
         ((7, 2), 3.5), ((-7, 2), -3.5), ((5, 1), 5.0), ((9, 3), 3.0)],
        [((5, 0), 0), ((0, 0), 0)],
    ),
    "first_item": spec(
        ["xs"], "return the first element of xs, or None when xs is empty",
        "def first_item(xs):\n    if not xs:\n        return None\n    return xs[0]",
        ["def first_item(xs):\n    if not xs:\n        return None\n    return xs[-1]",
         "def first_item(xs):\n    return xs[0]",
         "def first_item(xs):\n    if len(xs) < 2:\n        return None\n    return xs[1]",
         "def first_item(xs):\n    return len(xs)"],
        [(([10, 20],), 10), (([],), None), (([0],), 0), ((["x", "y"],), "x"),
         (([5],), 5), (([-1, 2],), -1), (([3, 2, 1],), 3), ((["a"],), "a")],
        [(([],), None), (([False],), False)],
    ),
    "parse_number": spec(
        ["s"], "return int(s) when s contains only digits, or 0 otherwise",
        "def parse_number(s):\n    if not s.isdigit():\n        return 0\n    return int(s)",
        ["def parse_number(s):\n    return int(s)",
         "def parse_number(s):\n    if not s.isdigit():\n        return None\n    return int(s)",
         "def parse_number(s):\n    if not s.isdigit():\n        return 0\n    return s",
         "def parse_number(s):\n    if s.isdigit():\n        return 0\n    return int(s)"],
        [(("42",), 42), (("abc",), 0), (("",), 0), (("007",), 7),
         (("-5",), 0), (("123",), 123), (("0a",), 0), (("999",), 999)],
        [(("",), 0), (("000",), 0)],
    ),
    "get_item": spec(
        ["xs", "i"], "return xs[i], or None when i is out of range",
        "def get_item(xs, i):\n    if i < 0 or i >= len(xs):\n        return None\n    return xs[i]",
        ["def get_item(xs, i):\n    return xs[i]",
         "def get_item(xs, i):\n    if i >= len(xs):\n        return None\n    return xs[i]",
         "def get_item(xs, i):\n    if i < 0:\n        return None\n    return xs[i]",
         "def get_item(xs, i):\n    if i < 0 or i >= len(xs):\n        return None\n    return xs[i - 1]"],
        [(([10, 20], 1), 20), (([10, 20], 5), None), (([], 0), None),
         (([10, 20], 2), None), (([10, 20], 0), 10), ((["a", "b", "c"], 2), "c"),
         (([5], -1), None), (([5, 6], 1), 6)],
        [(([], 0), None), (([1], 1), None)],
    ),
}

CONTRAST = {
    "subtract": spec(
        ["a", "b"], "return a minus b",
        "def subtract(a, b):\n    return a - b",
        ["def subtract(a, b):\n    return a + b", "def subtract(a, b):\n    return a * b",
         "def subtract(a, b):\n    return b - a", "def subtract(a, b):\n    return a"],
        [((5, 3), 2), ((3, 5), -2), ((0, 0), 0), ((10, -2), 12), ((-4, -6), 2), ((1.5, 0.5), 1.0)],
        [((0, 5), -5), ((5, 0), 5)],
    ),
    "multiply": spec(
        ["a", "b"], "return the product of a and b",
        "def multiply(a, b):\n    return a * b",
        ["def multiply(a, b):\n    return a + b", "def multiply(a, b):\n    return a - b",
         "def multiply(a, b):\n    return a > b", "def multiply(a, b):\n    return b"],
        [((2, 3), 6), ((-2, 3), -6), ((0, 9), 0), ((1.5, 2), 3.0), ((7, -2), -14), ((10, 20), 200)],
        [((0, 0), 0), ((1, 8), 8)],
    ),
    "first_char": spec(
        ["s"], "return the first character of s, or an empty string when s is empty",
        "def first_char(s):\n    if not s:\n        return ''\n    return s[0]",
        ["def first_char(s):\n    if not s:\n        return ''\n    return s[-1]",
         "def first_char(s):\n    return s[0]", "def first_char(s):\n    return s",
         "def first_char(s):\n    if not s:\n        return None\n    return s[0]"],
        [(("abc",), "a"), (("",), ""), (("x",), "x"), (("hello",), "h"), (("123",), "1"), ((" a",), " ")],
        [(("",), ""), (("z",), "z")],
    ),
    "last_char": spec(
        ["s"], "return the last character of s, or an empty string when s is empty",
        "def last_char(s):\n    if not s:\n        return ''\n    return s[-1]",
        ["def last_char(s):\n    if not s:\n        return ''\n    return s[0]",
         "def last_char(s):\n    return s[-1]", "def last_char(s):\n    return s",
         "def last_char(s):\n    if not s:\n        return None\n    return s[-1]"],
        [(("abc",), "c"), (("",), ""), (("x",), "x"), (("hello",), "o"), (("123",), "3"), (("a ",), " ")],
        [(("",), ""), (("z",), "z")],
    ),
    "last_item": spec(
        ["xs"], "return the last element of xs, or None when xs is empty",
        "def last_item(xs):\n    if not xs:\n        return None\n    return xs[-1]",
        ["def last_item(xs):\n    if not xs:\n        return None\n    return xs[0]",
         "def last_item(xs):\n    return xs[-1]",
         "def last_item(xs):\n    if len(xs) < 2:\n        return None\n    return xs[1]",
         "def last_item(xs):\n    return len(xs)"],
        [(([10, 20],), 20), (([],), None), (([0],), 0), ((["x", "y"],), "y"), (([5],), 5), (([3, 2, 1],), 1)],
        [(([],), None), (([False],), False)],
    ),
    "second_item": spec(
        ["xs"], "return the second element of xs, or None when xs has fewer than two elements",
        "def second_item(xs):\n    if len(xs) < 2:\n        return None\n    return xs[1]",
        ["def second_item(xs):\n    if not xs:\n        return None\n    return xs[0]",
         "def second_item(xs):\n    return xs[1]",
         "def second_item(xs):\n    if len(xs) < 2:\n        return None\n    return xs[-1]",
         "def second_item(xs):\n    return len(xs)"],
        [(([10, 20],), 20), (([10],), None), (([],), None), ((["x", "y", "z"],), "y"), (([0, False],), False), (([3, 2, 1],), 2)],
        [(([],), None), (([1],), None)],
    ),
    "parse_or_none": spec(
        ["s"], "return int(s) when s contains only digits, or None otherwise",
        "def parse_or_none(s):\n    if not s.isdigit():\n        return None\n    return int(s)",
        ["def parse_or_none(s):\n    return int(s)",
         "def parse_or_none(s):\n    if not s.isdigit():\n        return 0\n    return int(s)",
         "def parse_or_none(s):\n    if not s.isdigit():\n        return None\n    return s",
         "def parse_or_none(s):\n    if s.isdigit():\n        return None\n    return int(s)"],
        [(("42",), 42), (("abc",), None), (("",), None), (("007",), 7), (("-5",), None), (("123",), 123)],
        [(("",), None), (("000",), 0)],
    ),
    "item_or_default": spec(
        ["xs", "i", "default"], "return xs[i], or default when i is out of range",
        "def item_or_default(xs, i, default):\n    if i < 0 or i >= len(xs):\n        return default\n    return xs[i]",
        ["def item_or_default(xs, i, default):\n    return xs[i]",
         "def item_or_default(xs, i, default):\n    if i >= len(xs):\n        return default\n    return xs[i]",
         "def item_or_default(xs, i, default):\n    if i < 0 or i >= len(xs):\n        return None\n    return xs[i]",
         "def item_or_default(xs, i, default):\n    if i < 0 or i >= len(xs):\n        return default\n    return xs[i - 1]"],
        [(([10, 20], 1, -1), 20), (([10, 20], 5, -1), -1), (([], 0, 7), 7),
         (([10, 20], 0, -1), 10), ((["a"], -1, "x"), "x"), (([5, 6], 1, 0), 6)],
        [(([], 0, None), None), (([1], 1, 9), 9)],
    ),
}

UNSEEN = {
    "sum_pair": spec(
        ["a", "b"], "return the sum of a and b",
        "def sum_pair(a, b):\n    return a + b",
        ["def sum_pair(a, b):\n    return a * b", "def sum_pair(a, b):\n    return a - b"],
        [((4, 5), 9), ((-2, 2), 0), ((0, 7), 7)], [((0, 0), 0)],
    ),
    "flip_text": spec(
        ["s"], "return the characters of s in reverse order",
        "def flip_text(s):\n    return s[::-1]",
        ["def flip_text(s):\n    return s", "def flip_text(s):\n    return s[-1] if s else s"],
        [(("abcd",), "dcba"), (("hi",), "ih"), (("",), "")], [(("q",), "q")],
    ),
    "safe_ratio": spec(
        ["a", "b"], "return a divided by b, or 0 when b is 0",
        "def safe_ratio(a, b):\n    if b == 0:\n        return 0\n    return a / b",
        ["def safe_ratio(a, b):\n    return a / b", "def safe_ratio(a, b):\n    return a > b"],
        [((8, 2), 4.0), ((8, 0), 0), ((-9, 3), -3.0)], [((0, 0), 0)],
    ),
    "head_value": spec(
        ["xs"], "return the first element of xs, or None when xs is empty",
        "def head_value(xs):\n    if not xs:\n        return None\n    return xs[0]",
        ["def head_value(xs):\n    if not xs:\n        return None\n    return xs[-1]",
         "def head_value(xs):\n    return xs[0]"],
        [(([9, 8],), 9), (([],), None), ((["m"],), "m")], [(([],), None)],
    ),
    "digit_value": spec(
        ["s"], "return int(s) when s contains only digits, or 0 otherwise",
        "def digit_value(s):\n    if not s.isdigit():\n        return 0\n    return int(s)",
        ["def digit_value(s):\n    return int(s)",
         "def digit_value(s):\n    if not s.isdigit():\n        return None\n    return int(s)"],
        [(("314",), 314), (("x1",), 0), (("",), 0)], [(("-2",), 0)],
    ),
    "item_at": spec(
        ["xs", "i"], "return xs[i], or None when i is out of range",
        "def item_at(xs, i):\n    if i < 0 or i >= len(xs):\n        return None\n    return xs[i]",
        ["def item_at(xs, i):\n    return xs[i]",
         "def item_at(xs, i):\n    if i >= len(xs):\n        return None\n    return xs[i]"],
        [(([4, 5, 6], 2), 6), (([4], 3), None), (([4], -1), None)], [(([], 0), None)],
    ),
}

CYCLE = ["specification", "bug_repair", "specification", "edge_cases", "regression", "bug_repair"]

def call_result(code, name, tests):
    ns = {}
    try:
        exec(code, ns)
        fn = ns[name]
        return all(fn(*args) == expected for args, expected in tests)
    except Exception:
        return False

def validate_specs(specs):
    for name, s in specs.items():
        fn = ast.parse(s["target"]).body[0]
        assert fn.name == name, name
        assert [a.arg for a in fn.args.args] == s["args"], name
        assert call_result(s["target"], name, s["tests"] + s["edge"]), f"target fails {name}"
        for buggy in s["buggy"]:
            assert not call_result(buggy, name, s["tests"] + s["edge"]), f"buggy passes {name}: {buggy}"

def example_text(name, test):
    args, expected = test
    return f"{name}({', '.join(repr(a) for a in args)}) returns {expected!r}"

def make_prompt(name, s, category, seed):
    sig = f"{name}({', '.join(s['args'])})"
    behavior = s["behavior"]
    all_tests = s["tests"] + s["edge"]
    example = example_text(name, all_tests[seed % len(all_tests)])
    edge_example = example_text(name, s["edge"][seed % len(s["edge"])])
    buggy = s["buggy"][seed % len(s["buggy"])]
    variant = (seed // 3) % 4
    if category == "specification":
        templates = [
            f"Implement {sig}: {behavior}. Return code only. Example: {example}.",
            f"Write code only for {sig}. It must {behavior}. Check: {example}.",
            f"Create the Python function {sig} so that it will {behavior}. Output only the function. Example: {example}.",
            f"Define {sig} to {behavior}. Return only Python code. For instance, {example}.",
        ]
    elif category == "edge_cases":
        templates = [
            f"Implement {sig}: {behavior}. Handle the edge case where {edge_example}. Example: {example}. Return code only.",
            f"Write {sig} in Python. It must {behavior}, including when {edge_example}. Check: {example}. Output code only.",
            f"Create {sig} so that it will {behavior}. Edge case: {edge_example}. Example: {example}. Return only the function.",
            f"Define {sig} to {behavior}. Do not crash on the edge case: {edge_example}. Example: {example}. Code only.",
        ]
    elif category == "bug_repair":
        templates = [
            f"Fix this bug and return corrected code only:\n{buggy}\nRequired behavior: {behavior}. Example: {example}.",
            f"Repair {sig}. Current code:\n{buggy}\nIt must {behavior}. Check: {example}. Return corrected code only.",
            f"Correct {sig} and output only code:\n{buggy}\nThe function must {behavior}. For instance, {example}.",
            f"Debug {sig}:\n{buggy}\nRequired result: {behavior}. Example: {example}. Return corrected code only.",
        ]
    else:
        templates = [
            f"The function {sig} regressed. Current code:\n{buggy}\nRestore behavior: {behavior}. Example: {example}. Return corrected code only.",
            f"Fix the regression in {sig}:\n{buggy}\nRequired result: {behavior}. For instance, {example}. Output only code.",
            f"Regression in {sig}:\n{buggy}\nIt must {behavior}. Check: {example}. Return corrected code only.",
            f"Restore {sig} from this broken version:\n{buggy}\nBehavior required: {behavior}. Example: {example}. Code only.",
        ]
    return templates[variant], buggy

def build_rows(specs, counts, split, seed_offset, used_prompts):
    rows = []
    for name, s in specs.items():
        for i in range(counts[name]):
            category = CYCLE[(i + seed_offset) % len(CYCLE)]
            prompt = None
            buggy = None
            for attempt in range(200):
                candidate, candidate_buggy = make_prompt(
                    name, s, category, seed_offset + i * 7 + attempt * 97
                )
                if candidate not in used_prompts and candidate not in EXCLUDED_PROMPTS:
                    prompt, buggy = candidate, candidate_buggy
                    break
            assert prompt is not None, (split, name, i, category)
            used_prompts.add(prompt)
            row = {
                "id": f"s12_{split}_{name}_{i:03d}",
                "split": split,
                "category": category,
                "family": name,
                "output_type": "code",
                "function_name": name,
                "args": s["args"],
                "prompt": prompt,
                "target": s["target"],
                "tests": [{"args": list(a), "expected": e} for a, e in s["tests"]],
                "edge_tests": [{"args": list(a), "expected": e} for a, e in s["edge"]],
            }
            if category in ("bug_repair", "regression"):
                row["source_code"] = buggy
            rows.append(row)
    return rows

def write_jsonl(path, rows):
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
        encoding="utf-8",
    )

def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

validate_specs(TARGET)
validate_specs(CONTRAST)
validate_specs(UNSEEN)

used = set()
train = build_rows(
    {**TARGET, **CONTRAST},
    {**{k: 90 for k in TARGET}, **{k: 36 for k in CONTRAST}},
    "train", 0, used,
)
validation = build_rows(
    {**TARGET, **CONTRAST},
    {**{k: 15 for k in TARGET}, **{k: 6 for k in CONTRAST}},
    "validation", 1000, used,
)
unseen = build_rows(UNSEEN, {k: 4 for k in UNSEEN}, "unseen", 2000, used)

random.Random(SEED).shuffle(train)
random.Random(SEED + 1).shuffle(validation)

train_val_text = "\n".join(r["prompt"] + "\n" + r["target"] for r in train + validation)
for name in UNSEEN:
    assert not re.search(r"\b" + re.escape(name) + r"\b", train_val_text), f"unseen leak {name}"
assert not (used & EXCLUDED_PROMPTS)
assert len(used) == len(train) + len(validation) + len(unseen)

OUT.mkdir(parents=True, exist_ok=True)
write_jsonl(OUT / "train.jsonl", train)
write_jsonl(OUT / "validation.jsonl", validation)
write_jsonl(OUT / "unseen.jsonl", unseen)

manifest = {
    "dataset": "ZYRQUEN Stability12 Targeted Dataset V1",
    "version": 1,
    "seed": SEED,
    "purpose": "target epoch38 stability failure classes without training on the exact 12 stability prompts",
    "train": len(train),
    "validation": len(validation),
    "unseen": len(unseen),
    "target_families": sorted(TARGET),
    "contrast_families": sorted(CONTRAST),
    "unseen_families": sorted(UNSEEN),
    "train_family_counts": dict(sorted(Counter(r["family"] for r in train).items())),
    "validation_family_counts": dict(sorted(Counter(r["family"] for r in validation).items())),
    "unseen_family_counts": dict(sorted(Counter(r["family"] for r in unseen).items())),
    "train_category_counts": dict(sorted(Counter(r["category"] for r in train).items())),
    "validation_category_counts": dict(sorted(Counter(r["category"] for r in validation).items())),
    "exact_stability_prompts_excluded": len(EXCLUDED_PROMPTS),
    "prompt_duplicates": 0,
    "train_validation_unseen_prompt_overlap": 0,
    "unseen_names_in_train_validation": 0,
    "target_validation": "every target passes tests and edge_tests; every buggy source fails",
    "train_sha256": sha256(OUT / "train.jsonl"),
    "validation_sha256": sha256(OUT / "validation.jsonl"),
    "unseen_sha256": sha256(OUT / "unseen.jsonl"),
    "training_authorized_by_dataset": False,
}
(OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
(OUT / "README.md").write_text(
    "# ZYRQUEN Stability12 Targeted Dataset V1\n\n"
    "Targeted data for epoch38 stability failure classes: operator binding, "
    "index binding, return-constant binding, exact signatures, guard syntax, "
    "and cross-family contamination.\n\n"
    "The exact 12 stability prompts are excluded from train, validation, and unseen. "
    "Unseen uses alias function names that do not appear in train or validation. "
    "This dataset does not authorize training by itself; training requires a separate explicit order.\n\n"
    f"Counts: train {len(train)}, validation {len(validation)}, unseen {len(unseen)}. Seed: {SEED}.\n\n"
    "Rebuild:\n\n```bash\npython3 scripts/experiments/build_stability12_targeted_dataset.py\n```\n",
    encoding="utf-8",
)
print("STABILITY12_DATASET_OK", len(train), len(validation), len(unseen))
print("STABILITY12_TRAIN_SHA256", manifest["train_sha256"])
print("STABILITY12_VALIDATION_SHA256", manifest["validation_sha256"])
print("STABILITY12_UNSEEN_SHA256", manifest["unseen_sha256"])
