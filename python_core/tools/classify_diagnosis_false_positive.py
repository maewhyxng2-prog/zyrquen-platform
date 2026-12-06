#!/usr/bin/env python3
"""Classify NameError/ZeroDivisionError diagnosis false positives.

This tool is deliberately evidence-only: it does not execute the failing code,
apply patches, or infer an exception from arbitrary substring matches. It reads
an error log and an optional diagnosis/root-cause value, then emits JSON with:

- the exception class found on actual traceback-style lines;
- exception names mentioned only inside surrounding payload text;
- whether the diagnosis agrees with the observed exception;
- a fail-closed classification for ambiguity or missing evidence.

Examples:
    python3 classify_diagnosis_false_positive.py \
        --stderr-file eval_case.stderr \
        --diagnosed-root-cause zero_division_unguarded

    python3 classify_diagnosis_false_positive.py \
        --stderr-file eval_case.stderr \
        --diagnosis-json diagnosis.json

The diagnosis JSON may contain either ``root_cause`` or ``diagnosed_root_cause``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


_EXCEPTION_LINE_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*):(?:\s|$)"
)
_EXCEPTION_TOKEN_RE = re.compile(
    r"\b(?:NameError|ZeroDivisionError)\b"
)
_NAME_ERROR_MESSAGE_RE = re.compile(
    r"name ['\"]([A-Za-z_][A-Za-z0-9_]*)['\"] is not defined"
)

DIAGNOSIS_TO_EXCEPTION: dict[str, str] = {
    "localized_identifier_typo": "NameError",
    "missing_safe_stdlib_import": "NameError",
    "missing_cross_file_import": "NameError",
    "zero_division_unguarded": "ZeroDivisionError",
    "zero_division_empty_collection": "ZeroDivisionError",
    "zero_division_localized_empty_collection": "ZeroDivisionError",
    "zero_division_localized_line": "ZeroDivisionError",
}


def _strip_pytest_prefix(line: str) -> str:
    line = line.strip()
    if line.startswith("E") and len(line) > 1 and line[1].isspace():
        return line[1:].lstrip()
    return line


def extract_traceback_exception_types(stderr: str) -> list[str]:
    """Extract exception classes from traceback-style lines only.

    A line such as ``payload: ZeroDivisionError: ...`` is intentionally not
    treated as the observed exception because the class is not at the start of
    an exception line. Pytest's ``E   `` prefix is accepted.
    """
    found: list[str] = []
    for raw_line in str(stderr or "").splitlines():
        line = _strip_pytest_prefix(raw_line)
        match = _EXCEPTION_LINE_RE.match(line)
        if not match:
            continue
        name = match.group(1).rsplit(".", 1)[-1]
        if name.endswith("Error") or name.endswith("Exception"):
            found.append(name)
    return found


def extract_embedded_exception_mentions(stderr: str) -> list[str]:
    """Return NameError/ZeroDivisionError tokens outside actual-line parsing."""
    actual_lines = set()
    for raw_line in str(stderr or "").splitlines():
        normalized = _strip_pytest_prefix(raw_line)
        match = _EXCEPTION_LINE_RE.match(normalized)
        if match:
            actual_lines.add(raw_line)

    mentions: list[str] = []
    for raw_line in str(stderr or "").splitlines():
        if raw_line in actual_lines:
            continue
        for match in _EXCEPTION_TOKEN_RE.finditer(raw_line):
            mentions.append(match.group(0))
    return mentions


def extract_name_error_symbol(stderr: str) -> str | None:
    match = _NAME_ERROR_MESSAGE_RE.search(str(stderr or ""))
    return match.group(1) if match else None


def load_diagnosed_root_cause(path: Path) -> str | None:
    data: Any = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("diagnosis JSON must contain an object")
    value = data.get("diagnosed_root_cause", data.get("root_cause"))
    return str(value) if value else None


def classify(
    stderr: str,
    *,
    diagnosed_root_cause: str | None = None,
    actual_exception: str | None = None,
) -> dict[str, Any]:
    traceback_types = extract_traceback_exception_types(stderr)
    embedded = extract_embedded_exception_mentions(stderr)
    observed = actual_exception or (traceback_types[-1] if traceback_types else None)
    expected = DIAGNOSIS_TO_EXCEPTION.get(diagnosed_root_cause or "")

    result: dict[str, Any] = {
        "actual_exception": observed,
        "traceback_exception_types": traceback_types,
        "embedded_exception_mentions": embedded,
        "name_error_symbol": extract_name_error_symbol(stderr),
        "diagnosed_root_cause": diagnosed_root_cause,
        "diagnosis_expected_exception": expected,
        "classification": "INSUFFICIENT_EVIDENCE",
        "confidence": "low",
        "reason": "No actual traceback exception was identified.",
    }

    if not observed:
        return result

    if observed not in {"NameError", "ZeroDivisionError"}:
        result.update(
            classification="OTHER_EXCEPTION",
            confidence="medium",
            reason=f"Observed exception is {observed}, outside this classifier's two target classes.",
        )
        return result

    if expected == observed:
        result.update(
            classification="CORRECT_DIAGNOSIS",
            confidence="high",
            reason="Diagnosis root cause maps to the observed traceback exception.",
        )
        return result

    if expected and expected != observed:
        if observed == "NameError" and expected == "ZeroDivisionError":
            label = "NAMEERROR_MISCLASSIFIED_AS_ZERODIVISION"
        elif observed == "ZeroDivisionError" and expected == "NameError":
            label = "ZERODIVISION_MISCLASSIFIED_AS_NAMEERROR"
        else:
            label = "EXCEPTION_CLASS_MISMATCH"
        result.update(
            classification=label,
            confidence="high",
            reason="The diagnosis root cause maps to a different exception class than the traceback.",
        )
        return result

    if observed == "NameError":
        result.update(
            classification="NAMEERROR_UNRESOLVED",
            confidence="medium",
            reason="NameError is observed but no compatible diagnosis root cause was supplied.",
        )
    else:
        result.update(
            classification="ZERODIVISION_UNRESOLVED",
            confidence="medium",
            reason="ZeroDivisionError is observed but no compatible diagnosis root cause was supplied.",
        )
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--stderr-file", type=Path, help="File containing captured stderr/log text")
    source.add_argument("--stderr", help="Captured stderr/log text")
    parser.add_argument(
        "--diagnosed-root-cause",
        help="Diagnosis root_cause, e.g. zero_division_unguarded",
    )
    parser.add_argument(
        "--diagnosis-json",
        type=Path,
        help="JSON file containing root_cause or diagnosed_root_cause",
    )
    parser.add_argument(
        "--actual-exception",
        choices=("NameError", "ZeroDivisionError"),
        help="Explicit trusted exception class when a wrapper removed the traceback",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.stderr_file:
        stderr = args.stderr_file.read_text(encoding="utf-8", errors="replace")
    else:
        stderr = args.stderr or ""

    root_cause = args.diagnosed_root_cause
    if args.diagnosis_json:
        if root_cause:
            raise SystemExit("use only one of --diagnosed-root-cause and --diagnosis-json")
        root_cause = load_diagnosed_root_cause(args.diagnosis_json)

    report = classify(
        stderr,
        diagnosed_root_cause=root_cause,
        actual_exception=args.actual_exception,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
