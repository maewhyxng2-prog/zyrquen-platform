from apps.core.native.evaluation.coding import evaluate_coding_predictions


def test_coding_predictions_run_real_tests_and_report_collapse():
    records = [
        {
            "task_id": "task-a",
            "instruction": "Implement one.",
            "fixed_code": "def solve():\n    return 1",
            "test_code": "from solution import solve\n\ndef test_solve():\n    assert solve() == 1",
        },
        {
            "task_id": "task-b",
            "instruction": "Implement two.",
            "fixed_code": "def solve():\n    return 2",
            "test_code": "from solution import solve\n\ndef test_solve():\n    assert solve() == 2",
        },
    ]
    predictions = ["def solve():\n    return 1", "def solve():\n    return 1"]

    report = evaluate_coding_predictions(records, predictions)

    assert report["evaluation_status"] == "COMPLETED"
    assert report["metrics"]["functional_passes"] == 1
    assert report["metrics"]["functional_pass_rate"] == 0.5
    assert report["metrics"]["exact_matches"] == 1
    assert report["metrics"]["unique_prediction_rate"] == 0.5
    assert report["metrics"]["mode_collapse_suspected"] is True
    assert all(detail["tests_run"] == 1 for detail in report["details"])


def test_empty_generation_is_counted_as_a_functional_failure():
    record = {
        "task_id": "empty-output",
        "instruction": "Implement a function.",
        "fixed_code": "def solve():\n    return 1",
        "test_code": "from solution import solve\n\ndef test_solve():\n    assert solve() == 1",
    }

    report = evaluate_coding_predictions([record], [""])

    assert report["evaluation_status"] == "COMPLETED"
    assert report["metrics"]["functional_passes"] == 0
    assert report["metrics"]["mode_collapse_suspected"] is False


def test_coding_predictions_support_explicit_multifile_dependencies():
    record = {
        "task_id": "multi-file",
        "instruction": "Use helper.double.",
        "fixed_code": "from helper import double\ndef solve(x):\n    return double(x)",
        "test_code": "from solution import solve\n\ndef test_solve():\n    assert solve(3) == 6",
        "support_files": {"helper.py": "def double(x):\n    return x * 2\n"},
    }

    report = evaluate_coding_predictions([record], [record["fixed_code"]])

    assert report["metrics"]["functional_passes"] == 1