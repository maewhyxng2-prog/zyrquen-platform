"""Unit tests for classify_diagnosis_false_positive.py."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

PYTHON_CORE_DIR = Path(__file__).resolve().parent.parent
if str(PYTHON_CORE_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_CORE_DIR))

from tools.classify_diagnosis_false_positive import (  # noqa: E402
    classify,
    extract_embedded_exception_mentions,
    extract_name_error_symbol,
    extract_traceback_exception_types,
)


class ExceptionExtractionTests(unittest.TestCase):
    def test_extracts_real_nameerror_from_traceback(self) -> None:
        stderr = (
            "Traceback (most recent call last):\n"
            '  File "pkg/calc.py", line 3, in run\n'
            "NameError: name 'exc_typ' is not defined\n"
        )
        self.assertEqual(extract_traceback_exception_types(stderr), ["NameError"])
        self.assertEqual(extract_name_error_symbol(stderr), "exc_typ")

    def test_extracts_pytest_prefixed_zero_division(self) -> None:
        stderr = "E   ZeroDivisionError: division by zero\n"
        self.assertEqual(extract_traceback_exception_types(stderr), ["ZeroDivisionError"])
        self.assertEqual(extract_embedded_exception_mentions(stderr), [])

    def test_does_not_treat_embedded_exception_text_as_real_exception(self) -> None:
        stderr = "payload mentions ZeroDivisionError: division by zero\n"
        self.assertEqual(extract_traceback_exception_types(stderr), [])
        self.assertEqual(extract_embedded_exception_mentions(stderr), ["ZeroDivisionError"])


class NameErrorClassificationTests(unittest.TestCase):
    def test_correct_nameerror_diagnosis(self) -> None:
        stderr = "NameError: name 'exc_typ' is not defined\n"
        result = classify(stderr, diagnosed_root_cause="localized_identifier_typo")
        self.assertEqual(result["classification"], "CORRECT_DIAGNOSIS")
        self.assertEqual(result["actual_exception"], "NameError")
        self.assertEqual(result["confidence"], "high")

    def test_nameerror_misclassified_as_zero_division(self) -> None:
        stderr = (
            "NameError: name 'exc_typ' is not defined\n"
            "diagnostic payload mentions ZeroDivisionError: division by zero\n"
        )
        result = classify(stderr, diagnosed_root_cause="zero_division_unguarded")
        self.assertEqual(result["classification"], "NAMEERROR_MISCLASSIFIED_AS_ZERODIVISION")
        self.assertEqual(result["embedded_exception_mentions"], ["ZeroDivisionError"])

    def test_nameerror_without_diagnosis_is_unresolved(self) -> None:
        result = classify("NameError: name 'missing' is not defined\n")
        self.assertEqual(result["classification"], "NAMEERROR_UNRESOLVED")
        self.assertEqual(result["actual_exception"], "NameError")


class ZeroDivisionClassificationTests(unittest.TestCase):
    def test_correct_zero_division_diagnosis(self) -> None:
        stderr = "ZeroDivisionError: division by zero\n"
        result = classify(stderr, diagnosed_root_cause="zero_division_unguarded")
        self.assertEqual(result["classification"], "CORRECT_DIAGNOSIS")
        self.assertEqual(result["actual_exception"], "ZeroDivisionError")
        self.assertEqual(result["confidence"], "high")

    def test_zero_division_misclassified_as_nameerror(self) -> None:
        stderr = "ZeroDivisionError: division by zero\n"
        result = classify(stderr, diagnosed_root_cause="localized_identifier_typo")
        self.assertEqual(result["classification"], "ZERODIVISION_MISCLASSIFIED_AS_NAMEERROR")
        self.assertEqual(result["diagnosis_expected_exception"], "NameError")

    def test_zero_division_without_diagnosis_is_unresolved(self) -> None:
        result = classify("ZeroDivisionError: division by zero\n")
        self.assertEqual(result["classification"], "ZERODIVISION_UNRESOLVED")
        self.assertEqual(result["actual_exception"], "ZeroDivisionError")


class EvidenceBoundaryTests(unittest.TestCase):
    def test_explicit_actual_exception_handles_wrapper_without_traceback(self) -> None:
        result = classify(
            "tool result: name 'exc_typ' is not defined; payload mentions ZeroDivisionError\n",
            diagnosed_root_cause="localized_identifier_typo",
            actual_exception="NameError",
        )
        self.assertEqual(result["classification"], "CORRECT_DIAGNOSIS")
        self.assertEqual(result["actual_exception"], "NameError")

    def test_other_exception_is_outside_target_classes(self) -> None:
        result = classify("TypeError: unsupported operand type\n")
        self.assertEqual(result["classification"], "OTHER_EXCEPTION")
        self.assertEqual(result["actual_exception"], "TypeError")

    def test_missing_exception_evidence_is_fail_closed(self) -> None:
        result = classify("diagnostic payload mentions ZeroDivisionError only\n")
        self.assertEqual(result["classification"], "INSUFFICIENT_EVIDENCE")
        self.assertIsNone(result["actual_exception"])


if __name__ == "__main__":
    unittest.main()
