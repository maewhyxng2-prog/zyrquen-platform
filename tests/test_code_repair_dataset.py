import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python_core"))

from build_code_repair_dataset import (
    OLD_UNSEEN_NAMES,
    PROPORTIONS,
    counts_for_total,
    generate_dataset,
)
from code_repair_evaluator import Task, evaluate_code


def test_counts_match_locked_proportions():
    counts = counts_for_total(2000)
    assert counts == {
        "bug_repair": 500,
        "specification": 400,
        "root_cause": 300,
        "edge_cases": 300,
        "regression": 200,
        "refactoring": 200,
        "repository": 100,
    }
    assert sum(PROPORTIONS.values()) == 1.0


def test_generated_dataset_splits_and_leakage():
    train, validation, manifest = generate_dataset(total=200, seed=20261231)
    assert len(train) == 170
    assert len(validation) == 30
    assert manifest["prompt_duplicates"] == 0
    assert manifest["train_validation_prompt_overlap"] == 0
    assert manifest["independent_unseen_included"] is False
    assert not ({r["prompt"] for r in train} & {r["prompt"] for r in validation})
    totals = Counter(r["category"] for r in train + validation)
    assert totals == Counter(counts_for_total(200))


def test_code_targets_pass_and_diagnosis_has_no_code():
    train, validation, _ = generate_dataset(total=200, seed=20261231)
    for record in train + validation:
        assert record["function_name"] not in OLD_UNSEEN_NAMES
        if record["output_type"] == "diagnosis":
            assert record["category"] == "root_cause"
            assert "def " not in record["target"]
            assert "```" not in record["target"]
        else:
            task = Task(
                record["id"], record["category"], record["prompt"],
                record["function_name"], record["args"],
                record["tests"], record["edge_tests"],
            )
            assert evaluate_code(task, record["target"])["pass"], record["id"]
