#!/usr/bin/env python3
"""ZYRQUEN Code Repair Evaluator.

Evaluates candidate Python code by syntax, exact function name, signature,
execution, behavior tests, and edge-case tests. A correct function name alone
is never a pass.

This module does not train a model and does not read or write checkpoints.
Candidate code is executed with exec(), so run it only in a trusted local
environment or an isolated sandbox.
"""
from __future__ import annotations

import ast
import math
import signal
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator


@dataclass
class Task:
    id: str
    category: str
    prompt: str
    function_name: str
    args: list[str]
    tests: list[dict[str, Any]]
    edge_tests: list[dict[str, Any]] = field(default_factory=list)


class EvalTimeout(Exception):
    pass


def _timeout_handler(signum, frame):
    raise EvalTimeout()


@contextmanager
def time_limit(seconds: float) -> Iterator[None]:
    """Best-effort timeout on Unix main threads; no-op where unsupported."""
    if not hasattr(signal, "SIGALRM") or not hasattr(signal, "setitimer"):
        yield
        return
    try:
        old_handler = signal.getsignal(signal.SIGALRM)
        signal.signal(signal.SIGALRM, _timeout_handler)
        signal.setitimer(signal.ITIMER_REAL, seconds)
    except (ValueError, OSError):
        yield
        return
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old_handler)


def extract_code(text: Any) -> str:
    text = str(text).strip()
    if "```" in text:
        for part in text.split("```")[1::2]:
            part = part.strip()
            if part.startswith("python"):
                part = part[6:].strip()
            if part:
                return part
    return text


def values_equal(got: Any, expected: Any) -> bool:
    if isinstance(got, bool) != isinstance(expected, bool):
        return False
    if isinstance(got, float) or isinstance(expected, float):
        try:
            return math.isclose(got, expected, rel_tol=1e-9, abs_tol=1e-9)
        except Exception:
            return False
    return got == expected


def run_one_test(fn, test: dict[str, Any], timeout: float = 2.0):
    args = test.get("args", [])
    kwargs = test.get("kwargs", {})
    raises = test.get("raises")
    try:
        with time_limit(timeout):
            got = fn(*args, **kwargs)
    except EvalTimeout:
        return False, "TIMEOUT"
    except Exception as e:
        if raises and type(e).__name__ == raises:
            return True, ""
        return False, f"RUNTIME_ERROR:{type(e).__name__}:{e}"
    if raises:
        return False, f"EXPECTED_RAISE:{raises}"
    expected = test.get("expected")
    if not values_equal(got, expected):
        return False, f"WRONG_OUTPUT:got={got!r}:expected={expected!r}"
    return True, ""


def evaluate_code(task: Task, raw_output: Any, timeout: float = 2.0) -> dict[str, Any]:
    code = extract_code(raw_output)
    result: dict[str, Any] = {
        "id": task.id,
        "category": task.category,
        "pass": False,
        "stage": "",
        "reason": "",
        "failures": [],
    }
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        result.update(stage="syntax", reason=f"SYNTAX_ERROR:{e.msg}:line{e.lineno}")
        return result

    node = None
    found: list[str] = []
    for item in tree.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.append(item.name)
            if item.name == task.function_name:
                node = item
    if node is None:
        result.update(
            stage="function",
            reason=f"MISSING_FUNCTION:{task.function_name}:found={found}",
        )
        return result
    if isinstance(node, ast.AsyncFunctionDef):
        result.update(stage="function", reason="ASYNC_NOT_ALLOWED")
        return result

    got_args = [a.arg for a in node.args.args]
    if (
        got_args != task.args
        or node.args.vararg is not None
        or node.args.kwarg is not None
        or node.args.kwonlyargs
    ):
        result.update(
            stage="signature",
            reason=f"SIGNATURE_MISMATCH:got={got_args}:expected={task.args}",
        )
        return result

    namespace: dict[str, Any] = {"__builtins__": __builtins__}
    try:
        with time_limit(timeout):
            exec(compile(tree, "<candidate>", "exec"), namespace)
    except EvalTimeout:
        result.update(stage="exec", reason="TIMEOUT")
        return result
    except Exception as e:
        result.update(stage="exec", reason=f"EXEC_ERROR:{type(e).__name__}:{e}")
        return result

    fn = namespace.get(task.function_name)
    if not callable(fn):
        result.update(stage="exec", reason="NOT_CALLABLE")
        return result

    failures: list[str] = []
    for label, tests in [("test", task.tests), ("edge", task.edge_tests)]:
        for i, test in enumerate(tests):
            ok, reason = run_one_test(fn, test, timeout=timeout)
            if not ok:
                failures.append(f"{label}[{i}]:{reason}")
    if failures:
        result.update(stage="behavior", reason=failures[0], failures=failures)
        return result

    result["pass"] = True
    result.update(stage="done", reason="PASS")
    return result


def run_suite(tasks: list[Task], outputs: dict[str, Any], label: str = "SUITE"):
    results = []
    for task in tasks:
        r = evaluate_code(task, outputs.get(task.id, ""))
        results.append(r)
        print(
            label,
            r["id"],
            r["category"],
            "PASS" if r["pass"] else "FAIL",
            r["stage"],
            r["reason"],
            flush=True,
        )
    passed = sum(1 for r in results if r["pass"])
    print(label + "_PASS_COUNT", passed, "/", len(results), flush=True)
    by_cat: dict[str, tuple[int, int]] = {}
    for r in results:
        total, ok = by_cat.get(r["category"], (0, 0))
        by_cat[r["category"]] = (total + 1, ok + (1 if r["pass"] else 0))
    for cat in sorted(by_cat):
        total, ok = by_cat[cat]
        print(label + "_CATEGORY", cat, ok, "/", total, flush=True)
    return passed, results


def checkpoint_gate(
    foundation_pass: int,
    validation_pass: int,
    best_validation: int,
    regression_pass: int,
    regression_total: int,
    sha_ok: bool,
) -> dict[str, Any]:
    """Accept a new checkpoint only when every measured gate passes."""
    checks = {
        "foundation_6_of_6": foundation_pass == 6,
        "validation_better_than_best": validation_pass > best_validation,
        "regression_no_drop": regression_total > 0 and regression_pass == regression_total,
        "sha256_readback_ok": bool(sha_ok),
    }
    return {"pass": all(checks.values()), "checks": checks}


FOUNDATION_TASKS: list[Task] = [
    Task(
        "foundation_add", "regression",
        "Write a function add(a, b) that returns a + b.",
        "add", ["a", "b"],
        [{"args": [2, 3], "expected": 5}, {"args": [-1, 1], "expected": 0}],
        [{"args": [0, 0], "expected": 0}, {"args": [1.5, 2.5], "expected": 4.0}],
    ),
    Task(
        "foundation_reverse_text", "regression",
        "Write a function reverse_text(s) that returns s reversed.",
        "reverse_text", ["s"],
        [{"args": ["abc"], "expected": "cba"}, {"args": ["hello"], "expected": "olleh"}],
        [{"args": [""], "expected": ""}, {"args": ["a"], "expected": "a"}],
    ),
    Task(
        "foundation_divide", "regression",
        "Fix this bug and return corrected code only:\n"
        "def divide(a, b):\n    return a / b\n"
        "It crashes when b is 0. Return 0 when b is 0.",
        "divide", ["a", "b"],
        [{"args": [6, 3], "expected": 2}, {"args": [6, 0], "expected": 0}],
        [{"args": [-6, 3], "expected": -2.0}, {"args": [0, 5], "expected": 0.0}],
    ),
    Task(
        "foundation_first_item", "regression",
        "Fix this bug and return corrected code only:\n"
        "def first_item(xs):\n    return xs[0]\n"
        "It crashes when xs is empty. Return None when xs is empty.",
        "first_item", ["xs"],
        [{"args": [[10, 20]], "expected": 10}, {"args": [[]], "expected": None}],
        [{"args": [[0]], "expected": 0}, {"args": [["x", "y"]], "expected": "x"}],
    ),
    Task(
        "foundation_parse_number", "regression",
        "Fix this bug and return corrected code only:\n"
        "def parse_number(s):\n    return int(s)\n"
        "It crashes when s is not a number. Return 0 when s is not digits.",
        "parse_number", ["s"],
        [{"args": ["42"], "expected": 42}, {"args": ["abc"], "expected": 0}],
        [
            {"args": [""], "expected": 0},
            {"args": ["007"], "expected": 7},
            {"args": ["-5"], "expected": 0},
        ],
    ),
    Task(
        "foundation_get_item", "regression",
        "Fix this bug and return corrected code only:\n"
        "def get_item(xs, i):\n    return xs[i]\n"
        "It crashes when i is out of range. Return None when i is out of range.",
        "get_item", ["xs", "i"],
        [
            {"args": [[10, 20], 1], "expected": 20},
            {"args": [[10, 20], 5], "expected": None},
        ],
        [
            {"args": [[], 0], "expected": None},
            {"args": [[10, 20], 2], "expected": None},
            {"args": [[10, 20], 0], "expected": 10},
        ],
    ),
]

__all__ = [
    "Task",
    "EvalTimeout",
    "extract_code",
    "values_equal",
    "run_one_test",
    "evaluate_code",
    "run_suite",
    "checkpoint_gate",
    "FOUNDATION_TASKS",
]
