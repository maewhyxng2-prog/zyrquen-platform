import time
from zyrquen_numpy import ZyrquenNumpy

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

t0 = time.time()
model = ZyrquenNumpy("weights/zyrquen_fp16.npz")
print("LOAD_SECONDS", round(time.time() - t0, 3), flush=True)

passed = 0
for name, prompt, tests in TASKS:
    ids = [256] + list(prompt.encode("utf-8")) + [10, 10]
    t0 = time.time()
    out = model.generate_ids(ids, 100)
    gen_s = time.time() - t0
    text = bytes(b for b in out if b < 256).decode("utf-8", errors="replace")
    print(f"===== {name} TOKENS {len(out)} GEN_SECONDS {gen_s:.1f} =====")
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
print(f"FOUNDATION_TERMUX {passed}/6")
