"""Regression tests for preserving structured repository-repair examples."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.resume_v2_lab import (
    MAX_CUDA_BATCH_SIZE,
    MAX_CUDA_RESUME_STEPS,
    MAX_CUDA_SEQUENCE_LENGTH,
    _extract_text_entry,
    load_texts_from_file,
)


class ResumeDatasetExtractionTests(unittest.TestCase):
    def test_repository_repair_record_preserves_instruction_and_both_code_versions(self) -> None:
        record = {
            "instruction": "Fix the unsafe path handling.",
            "buggy_code": "open(user_path)",
            "fixed_code": "open(resolve_safe_path(user_path))",
            "test_vals": [{"input": "../secret", "expected": "blocked"}],
        }

        extracted = _extract_text_entry(record)

        self.assertIsNotNone(extracted)
        assert extracted is not None
        self.assertIn("TASK:\\nFix the unsafe path handling.", extracted)
        self.assertIn("BUG:\\nopen(user_path)", extracted)
        self.assertIn("FIX:\\nopen(resolve_safe_path(user_path))", extracted)
        self.assertIn(
            'TEST:\\n[{"input":"../secret","expected":"blocked"}]',
            extracted,
        )

    def test_jsonl_loader_keeps_complete_repository_repair_pair(self) -> None:
        record = {
            "instruction": "Repair the parser.",
            "buggy_code": "parse(data)",
            "fixed_code": "parse_validated(data)",
            "test_vals": ["valid", "invalid"],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "repair.jsonl"
            path.write_text(json.dumps(record) + "\\n", encoding="utf-8")

            texts = load_texts_from_file(path)

        self.assertEqual(len(texts), 1)
        self.assertIn("BUG:\\nparse(data)", texts[0])
        self.assertIn("FIX:\\nparse_validated(data)", texts[0])
        self.assertIn('TEST:\\n["valid","invalid"]', texts[0])

    def test_incomplete_repair_pair_keeps_legacy_prompt_answer_fallback(self) -> None:
        extracted = _extract_text_entry(
            {"instruction": "Explain the fix.", "response": "Validate input first."}
        )
        self.assertEqual(extracted, "Explain the fix.\\nValidate input first.")

    def test_dataset_builder_to_training_loader_preserves_both_versions(self) -> None:
        from tools.build_expanded_repo_repair_dataset import _make_repair_record

        record = _make_repair_record(
            "unit_repair",
            "wrong_operator",
            "math/ops.py::subtract",
            "def subtract(a, b):\\n    return a + b",
            "def subtract(a, b):\\n    return a - b",
            "assert subtract(7, 2) == 5",
        )
        self.assertIn("BUG:\\ndef subtract(a, b):", record["text"])
        self.assertIn("FIX:\\ndef subtract(a, b):", record["text"])
        self.assertEqual(record["buggy_code"], "def subtract(a, b):\\n    return a + b")
        self.assertEqual(record["fixed_code"], "def subtract(a, b):\\n    return a - b")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "built_repair.jsonl"
            path.write_text(json.dumps(record) + "\\n", encoding="utf-8")
            loaded = load_texts_from_file(path)

        self.assertEqual(loaded, [record["text"]])
        self.assertLessEqual(len(loaded[0].encode("utf-8")), 240)

    def test_cuda_resume_limits_remain_unchanged(self) -> None:
        self.assertEqual(MAX_CUDA_BATCH_SIZE, 64)
        self.assertEqual(MAX_CUDA_RESUME_STEPS, 50_000)
        self.assertEqual(MAX_CUDA_SEQUENCE_LENGTH, 2048)


if __name__ == "__main__":
    unittest.main()
