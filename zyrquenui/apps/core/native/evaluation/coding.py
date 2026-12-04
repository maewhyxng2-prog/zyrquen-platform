"""Greedy CPU generation and sandboxed functional evaluation for coding tasks."""

from __future__ import annotations

import ast
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from apps.core.native.sft import encode_sft_prompt
from python_core.tool_center.sandbox import run_workspace_unittest


def _test_function_names(test_code: str) -> list[str]:
    tree = ast.parse(test_code, mode="exec")
    if any(
        isinstance(node, ast.AsyncFunctionDef) and node.name.startswith("test_")
        for node in tree.body
    ):
        raise ValueError("async test_* functions are not supported by the coding evaluator")
    names = [
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    ]
    if not names:
        raise ValueError("test_code must define at least one test_* function")
    return names


def _run_functional_tests(
    solution: str,
    test_code: str,
    support_files: Mapping[str, str],
    *,
    timeout_s: float,
    max_memory_mb: int,
) -> dict[str, Any]:
    test_names = _test_function_names(test_code)
    methods = "\n".join(
        f"    def test_case_{index}(self):\n        {name}()"
        for index, name in enumerate(test_names)
    )
    runner = (
        "import unittest\n"
        f"{test_code.rstrip()}\n\n"
        "class GeneratedFunctionalTests(unittest.TestCase):\n"
        f"{methods}\n"
    )
    with tempfile.TemporaryDirectory(prefix="zyrquen_coding_eval_") as scratch:
        workspace = Path(scratch)
        (workspace / "solution.py").write_text(solution, encoding="utf-8")
        for relative_name, contents in support_files.items():
            relative_path = Path(relative_name)
            if (
                relative_path.is_absolute()
                or not relative_path.parts
                or any(part in {".", ".."} for part in relative_path.parts)
                or relative_path.suffix != ".py"
                or relative_path.as_posix() == "solution.py"
            ):
                raise ValueError(f"invalid support file path: {relative_name}")
            destination = (workspace / relative_path).resolve()
            if not destination.is_relative_to(workspace.resolve()):
                raise ValueError(f"support file escapes evaluation workspace: {relative_name}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(contents, encoding="utf-8")
        (workspace / "test_generated.py").write_text(runner, encoding="utf-8")
        return run_workspace_unittest(
            workspace,
            pattern="test_*.py",
            timeout_s=timeout_s,
            max_memory_mb=max_memory_mb,
            max_output_chars=2_000,
        )


def evaluate_coding_predictions(
    records: Sequence[Mapping[str, Any]],
    predictions: Sequence[str],
    *,
    timeout_s: float = 3.0,
    max_memory_mb: int = 256,
) -> dict[str, Any]:
    """Run each prediction against its real test_code in the isolated workspace sandbox."""
    if not records or len(records) != len(predictions):
        raise ValueError("records and predictions must be non-empty and have equal lengths")

    details: list[dict[str, Any]] = []
    normalized_predictions: list[str] = []
    exact_matches = 0
    functional_passes = 0
    prompt_values: set[str] = set()
    target_values: set[str] = set()

    for index, (record, prediction) in enumerate(zip(records, predictions)):
        prompt = str(record.get("instruction") or "").strip()
        target = str(record.get("fixed_code") or "").strip()
        test_code = str(record.get("test_code") or "")
        support_files = record.get("support_files") or {}
        if not isinstance(prediction, str):
            raise ValueError(f"coding evaluation prediction {index} must be a string")
        generated = prediction.strip()
        if not prompt or not target or not test_code:
            raise ValueError(f"coding evaluation record {index} is missing prompt/target/test")
        if not isinstance(support_files, Mapping) or any(
            not isinstance(name, str) or not isinstance(contents, str)
            for name, contents in support_files.items()
        ):
            raise ValueError(f"coding evaluation record {index} has invalid support_files")

        sandbox_result = _run_functional_tests(
            generated,
            test_code,
            support_files,
            timeout_s=timeout_s,
            max_memory_mb=max_memory_mb,
        )
        exact_match = generated == target
        functional_pass = bool(sandbox_result.get("ok"))
        exact_matches += int(exact_match)
        functional_passes += int(functional_pass)
        prompt_values.add(prompt)
        target_values.add(target)
        normalized_predictions.append(generated)
        details.append(
            {
                "task_id": str(record.get("task_id") or index),
                "exact_match": exact_match,
                "functional_pass": functional_pass,
                "sandbox_status": sandbox_result.get("status"),
                "tests_run": sandbox_result.get("tests_run", 0),
                "error": sandbox_result.get("stderr", ""),
            }
        )

    prediction_counts = Counter(normalized_predictions)
    total = len(records)
    unique_predictions = len(prediction_counts)
    most_common_share = prediction_counts.most_common(1)[0][1] / total
    return {
        "schema": "zyrquen.coding_functional_evaluation.v1",
        "evaluation_status": "COMPLETED",
        "metrics": {
            "examples_evaluated": total,
            "functional_passes": functional_passes,
            "functional_pass_rate": functional_passes / total,
            "exact_matches": exact_matches,
            "exact_match_rate": exact_matches / total,
            "unique_prompts": len(prompt_values),
            "unique_targets": len(target_values),
            "unique_predictions": unique_predictions,
            "unique_prediction_rate": unique_predictions / total,
            "most_common_prediction_share": most_common_share,
            "mode_collapse_suspected": len(prompt_values) > 1 and unique_predictions == 1,
        },
        "details": details,
    }


def evaluate_coding_model(
    model: Any,
    tokenizer: Any,
    records: Sequence[Mapping[str, Any]],
    *,
    max_new_tokens: int = 512,
    timeout_s: float = 3.0,
    max_memory_mb: int = 256,
) -> dict[str, Any]:
    """Generate greedily on CPU, then run functional tests; this function never trains or saves."""
    if max_new_tokens <= 0:
        raise ValueError("max_new_tokens must be positive")
    try:
        import torch
    except ModuleNotFoundError as exc:
        raise RuntimeError("PyTorch is required for native coding evaluation") from exc

    model.to("cpu")
    was_training = bool(model.training)
    model.eval()
    predictions: list[str] = []
    try:
        with torch.no_grad():
            for record in records:
                prompt = str(record.get("instruction") or "")
                prefix = encode_sft_prompt(tokenizer, prompt)
                if len(prefix) >= model.cfg.max_seq_len:
                    raise ValueError("encoded coding prompt exceeds model context window")
                sequence = torch.tensor([prefix], dtype=torch.long, device="cpu")
                generated: list[int] = []
                budget = min(max_new_tokens, model.cfg.max_seq_len - len(prefix))
                for _ in range(budget):
                    logits, _ = model(sequence)
                    next_token = int(logits[:, -1, :].argmax(-1).item())
                    if next_token == tokenizer.eos_id:
                        break
                    generated.append(next_token)
                    sequence = torch.cat(
                        (sequence, torch.tensor([[next_token]], dtype=torch.long)), dim=1
                    )
                predictions.append(
                    tokenizer.decode(generated, skip_special=True, skip_slots=False).strip()
                )
    finally:
        model.train(was_training)

    return evaluate_coding_predictions(
        records,
        predictions,
        timeout_s=timeout_s,
        max_memory_mb=max_memory_mb,
    )