import json
import os
import subprocess
import sys
from pathlib import Path
import numpy as np

TESTS = {
    "add": [((2, 3), 5), ((-1, 1), 0), ((0, 0), 0), ((1.5, 2.5), 4.0)],
    "reverse_text": [(("abc",), "cba"), (("hello",), "olleh"), (("",), ""), (("a",), "a")],
    "divide": [((6, 3), 2), ((6, 0), 0), ((-6, 3), -2.0), ((0, 5), 0.0)],
    "first_item": [(([10, 20],), 10), (([],), None), (([0],), 0), ((["x", "y"],), "x")],
    "parse_number": [(("42",), 42), (("abc",), 0), (("",), 0), (("007",), 7), (("-5",), 0)],
    "get_item": [(([10, 20], 1), 20), (([10, 20], 5), None), (([], 0), None), (([10, 20], 2), None), (([10, 20], 0), 10)],
}

VARIANTS = [
    ("add", "paraphrase", "Write a function add(a, b) that returns the sum of a and b."),
    ("add", "fix_style", "Fix this bug and return corrected code only:\ndef add(a, b):\n    return a - b\nIt should return a + b."),
    ("reverse_text", "paraphrase", "Write a function reverse_text(s) that returns the characters of s in reverse order."),
    ("reverse_text", "fix_style", "Fix this bug and return corrected code only:\ndef reverse_text(s):\n    return s\nIt should return s reversed."),
    ("divide", "write_style", "Write a function divide(a, b) that returns a / b, or 0 when b is 0."),
    ("divide", "fix_paraphrase", "Fix this bug and return corrected code only:\ndef divide(a, b):\n    return a / b\nReturn 0 if b equals 0 instead of crashing."),
    ("first_item", "write_style", "Write a function first_item(xs) that returns the first element of xs, or None when xs is empty."),
    ("first_item", "fix_paraphrase", "Fix this bug and return corrected code only:\ndef first_item(xs):\n    return xs[0]\nReturn None if xs has no elements instead of crashing."),
    ("parse_number", "write_style", "Write a function parse_number(s) that returns int(s), or 0 when s is not digits."),
    ("parse_number", "fix_paraphrase", "Fix this bug and return corrected code only:\ndef parse_number(s):\n    return int(s)\nReturn 0 if s contains non-digit characters instead of crashing."),
    ("get_item", "write_style", "Write a function get_item(xs, i) that returns xs[i], or None when i is out of range."),
    ("get_item", "fix_paraphrase", "Fix this bug and return corrected code only:\ndef get_item(xs, i):\n    return xs[i]\nReturn None if i is outside the list instead of crashing."),
]

prefix = Path(os.environ["PREFIX"])
model_dir = prefix / "tmp/zyrquen_model_gpu"
prompt_dir = model_dir / "stability_prompts"
prompt_dir.mkdir(parents=True, exist_ok=True)
prompt_files = []
for name, variant, prompt in VARIANTS:
    ids = [256] + list(prompt.encode("utf-8")) + [10, 10]
    path = prompt_dir / f"{name}_{variant}.bin"
    np.array(ids, dtype=np.int32).astype("<i4").tofile(path)
    prompt_files.append(str(path))
    print("GPU_STABILITY_PROMPT", name, variant, len(ids), flush=True)

cmd = [
    str(prefix / "tmp/model_prompt_generate"),
    str(prefix / "tmp/matvec_fp16_mr_ls4_rpw4.spv"),
    str(prefix / "tmp/elementwise.spv"),
    str(prefix / "tmp/decode_attention256.spv"),
    str(model_dir),
    str(prefix / "tmp/zyrquen_layer0_seq"),
    "100",
] + prompt_files
proc = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
print(proc.stdout)
print("GPU_STABILITY_PROCESS_EXIT", proc.returncode)
texts = []
for line in proc.stdout.splitlines():
    if line.startswith("PGEN_TEXT_ESCAPED "):
        raw = line[len("PGEN_TEXT_ESCAPED "):]
        texts.append(raw.replace("<257>", "").replace("\\n", "\n"))
print("GPU_STABILITY_TEXTS", len(texts))
cleanup_ok_count = proc.stdout.count("PGEN_CLEANUP_OK")
fortify_destroyed_mutex_count = proc.stdout.lower().count("destroyed mutex")
print("GPU_STABILITY_CLEANUP_OK_COUNT", cleanup_ok_count)
print("GPU_STABILITY_FORTIFY_DESTROYED_MUTEX_COUNT", fortify_destroyed_mutex_count)

passed = name_ok = 0
results = []
for i, (name, variant, prompt) in enumerate(VARIANTS):
    text = texts[i] if i < len(texts) else ""
    print(f"===== GPU {name} {variant} =====")
    print(text)
    ok = False
    has_name = False
    error = None
    try:
        ns = {}
        exec(text, ns)
        has_name = name in ns
        if has_name:
            ok = all(ns[name](*args) == expected for args, expected in TESTS[name])
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
        print("EXEC_ERROR", error)
    print(name, variant, "NAME_OK" if has_name else "NAME_FAIL", "PASS" if ok else "FAIL", flush=True)
    passed += ok
    name_ok += has_name
    results.append({
        "name": name,
        "variant": variant,
        "prompt": prompt,
        "generated_text": text,
        "name_ok": has_name,
        "pass": ok,
        "error": error,
    })

print(f"GPU_STABILITY_NAME {name_ok}/12")
print(f"GPU_STABILITY_EXEC {passed}/12")
repo = Path(__file__).resolve().parents[3]
out_path = repo / "docs/experiments/zyrquen-gpu-stability-20261231.json"
out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(json.dumps({
    "device": "Mali-G52 MC2",
    "runtime": "Termux Vulkan",
    "checkpoint_source": "ZYRQUEN_ONE.pt epoch38",
    "prompt_format": "[256] + UTF-8 prompt bytes + [10, 10]",
    "decoding": "greedy argmax, maximum 100 generated tokens, EOS 257",
    "process_exit": proc.returncode,
    "name_ok": name_ok,
    "exec_passed": passed,
    "total": 12,
    "cpu_stability_exec": "2/12",
    "pgen_cleanup_ok_count": cleanup_ok_count,
    "fortify_destroyed_mutex_count": fortify_destroyed_mutex_count,
    "runtime_warning": "Mali driver: Could not open module param file '/sys/module/mali_kbase/parameters/large_page_conf'" if "large_page_conf" in proc.stdout else None,
    "results": results,
}, indent=2) + "\n")
print("GPU_STABILITY_EVIDENCE", out_path)
sys.exit(0 if proc.returncode == 0 and len(texts) == 12 else 1)
