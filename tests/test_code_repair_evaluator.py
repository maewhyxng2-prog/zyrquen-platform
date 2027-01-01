import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python_core"))

from code_repair_evaluator import (
    FOUNDATION_TASKS,
    Task,
    checkpoint_gate,
    evaluate_code,
    run_suite,
)

GOOD_FOUNDATION_OUTPUTS = {
    "foundation_add": "def add(a, b):\n    return a + b",
    "foundation_reverse_text": "def reverse_text(s):\n    return s[::-1]",
    "foundation_divide": "def divide(a, b):\n    if b == 0:\n        return 0\n    return a / b",
    "foundation_first_item": "def first_item(xs):\n    if not xs:\n        return None\n    return xs[0]",
    "foundation_parse_number": "def parse_number(s):\n    if not s.isdigit():\n        return 0\n    return int(s)",
    "foundation_get_item": "def get_item(xs, i):\n    if i < 0 or i >= len(xs):\n        return None\n    return xs[i]",
}


def test_foundation_good_outputs_pass_6_of_6():
    passed, results = run_suite(FOUNDATION_TASKS, GOOD_FOUNDATION_OUTPUTS, "TEST_FOUNDATION")
    assert passed == 6
    assert all(r["pass"] for r in results)


def test_correct_name_with_missing_argument_fails_signature():
    task = Task(
        "demo_group_records", "specification", "",
        "group_records", ["records", "key"],
        [{"args": [[{"k": 1}], "k"], "expected": {1: [{"k": 1}]}}],
    )
    result = evaluate_code(task, "def group_records(records):\n    return {}")
    assert result["pass"] is False
    assert result["stage"] == "signature"
    assert result["reason"].startswith("SIGNATURE_MISMATCH")


def test_wrong_function_name_fails():
    task = Task(
        "demo_transpose", "specification", "",
        "transpose", ["matrix"],
        [{"args": [[[1, 2], [3, 4]]], "expected": [[1, 3], [2, 4]]}],
    )
    result = evaluate_code(task, "def transpose_mat(matrix):\n    return matrix")
    assert result["pass"] is False
    assert result["stage"] == "function"
    assert result["reason"].startswith("MISSING_FUNCTION:transpose")


def test_syntax_error_fails():
    task = FOUNDATION_TASKS[0]
    result = evaluate_code(task, "def add(a, b)\n    return a + b")
    assert result["pass"] is False
    assert result["stage"] == "syntax"


def test_wrong_output_fails_behavior():
    task = FOUNDATION_TASKS[0]
    result = evaluate_code(task, "def add(a, b):\n    return a - b")
    assert result["pass"] is False
    assert result["stage"] == "behavior"
    assert "WRONG_OUTPUT" in result["reason"]


def test_edge_case_crash_fails_behavior():
    task = [t for t in FOUNDATION_TASKS if t.id == "foundation_divide"][0]
    result = evaluate_code(task, "def divide(a, b):\n    return a / b")
    assert result["pass"] is False
    assert result["stage"] == "behavior"
    assert "ZeroDivisionError" in result["reason"]


def test_expected_exception_can_pass():
    task = Task(
        "demo_raise", "edge_cases", "",
        "must_positive", ["x"],
        [{"args": [1], "expected": 1}],
        [{"args": [0], "raises": "ValueError"}],
    )
    code = "def must_positive(x):\n    if x <= 0:\n        raise ValueError('x')\n    return x"
    result = evaluate_code(task, code)
    assert result["pass"] is True


def test_checkpoint_gate_requires_every_gate():
    assert checkpoint_gate(6, 11, 10, 6, 6, True)["pass"] is True
    assert checkpoint_gate(6, 10, 10, 6, 6, True)["pass"] is False
    assert checkpoint_gate(5, 11, 10, 6, 6, True)["pass"] is False
    assert checkpoint_gate(6, 11, 10, 5, 6, True)["pass"] is False
    assert checkpoint_gate(6, 11, 10, 6, 6, False)["pass"] is False
