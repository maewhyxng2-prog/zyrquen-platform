import os
import subprocess
import sys
from pathlib import Path
import numpy as np

TASKS = [
    ("add", "Write a function add(a, b) that returns a + b.",
     [((2, 3), 5), ((-1, 1), 0), ((0, 0), 0), ((1.5, 2.5), 4.0)]),
    ("reverse_text", "Write a function reverse_text(s) that returns s reversed.",
     [(("abc",), "cba"), (("hello",), "olleh"), (("",), ""), (("a",), "a")]),
    ("divide", "Fix this bug and return corrected code only:\ndef divide(a, b):\n    return a / b\nIt crashes when b is 0. Return 0 when b is 0.",
     [((6, 3), 2), ((6, 0), 0), ((-6, 3), -2.0), ((0, 5), 0.0)]),
    ("first_item", "Fix this bug and return corrected code only:\ndef first_item(xs):\n    return xs[0]\nIt crashes when xs is empty. Return None when xs is empty.",
     [(([10, 20],), 10), (([],), None), (([0],), 0), ((["x", "y"],), "x")]),
    ("parse_number", "Fix this bug and return corrected code only:\ndef parse_number(s):\n    return int(s)\nIt crashes when s is not a number. Return 0 when s is not digits.",
     [(("42",), 42), (("abc",), 0), (("",), 0), (("007",), 7), (("-5",), 0)]),
    ("get_item", "Fix this bug and return corrected code only:\ndef get_item(xs, i):\n    return xs[i]\nIt crashes when i is out of range. Return None when i is out of range.",
     [(([10, 20], 1), 20), (([10, 20], 5), None), (([], 0), None), (([10, 20], 2), None), (([10, 20], 0), 10)]),
]

prefix = Path(os.environ["PREFIX"])
model_dir = prefix / "tmp/zyrquen_model_gpu"
prompt_dir = model_dir / "prompts"
prompt_dir.mkdir(parents=True, exist_ok=True)
prompt_files = []
for name, prompt, _tests in TASKS:
    ids = [256] + list(prompt.encode("utf-8")) + [10, 10]
    path = prompt_dir / f"{name}.bin"
    np.array(ids, dtype=np.int32).astype("<i4").tofile(path)
    prompt_files.append(str(path))
    print("GPU_FOUNDATION_PROMPT", name, len(ids), flush=True)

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
print("GPU_FOUNDATION_PROCESS_EXIT", proc.returncode)
texts = []
for line in proc.stdout.splitlines():
    if line.startswith("PGEN_TEXT_ESCAPED "):
        raw = line[len("PGEN_TEXT_ESCAPED "):]
        texts.append(raw.replace("<257>", "").replace("\\n", "\n"))
print("GPU_FOUNDATION_TEXTS", len(texts))
passed = 0
for i, (name, _prompt, tests) in enumerate(TASKS):
    text = texts[i] if i < len(texts) else ""
    print(f"===== GPU {name} =====")
    print(text)
    ok = True
    try:
        ns = {}
        exec(text, ns)
        fn = ns[name]
        for args, expected in tests:
            got = fn(*args)
            if got != expected:
                ok = False
                print("FAIL_CASE", args, "got", got, "expected", expected)
    except Exception as e:
        ok = False
        print("EXEC_ERROR", type(e).__name__, e)
    print(name, "PASS" if ok else "FAIL", flush=True)
    passed += ok
print(f"GPU_FOUNDATION {passed}/6")
sys.exit(0 if passed == 6 and proc.returncode == 0 else 1)
