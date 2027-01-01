import time
from zyrquen_numpy import ZyrquenNumpy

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

t0 = time.time()
model = ZyrquenNumpy("weights/zyrquen_fp16.npz")
print("LOAD_SECONDS", round(time.time() - t0, 3), flush=True)

passed = name_ok = 0
for name, variant, prompt in VARIANTS:
    ids = [256] + list(prompt.encode("utf-8")) + [10, 10]
    t0 = time.time()
    out = model.generate_ids(ids, 100)
    gen_s = time.time() - t0
    text = bytes(b for b in out if b < 256).decode("utf-8", errors="replace")
    print(f"===== {name} {variant} TOKENS {len(out)} GEN_SECONDS {gen_s:.1f} =====")
    print(text)
    ok = False
    has_name = False
    try:
        ns = {}
        exec(text, ns)
        has_name = name in ns
        if has_name:
            ok = all(ns[name](*args) == expected for args, expected in TESTS[name])
    except Exception as e:
        print("EXEC_ERROR", type(e).__name__, e)
    print(name, variant, "NAME_OK" if has_name else "NAME_FAIL",
          "PASS" if ok else "FAIL", flush=True)
    passed += ok
    name_ok += has_name
print(f"STABILITY_NAME {name_ok}/12")
print(f"STABILITY_EXEC {passed}/12")
