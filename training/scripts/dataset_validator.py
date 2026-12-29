"""Strict dataset validator for schema, verification status, Python syntax, and secrets."""
from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path
from typing import Any

from dataset_builder import ALLOWED_TASK_TYPES, FORBIDDEN_SOURCES, load_jsonl
from evidence_manager import sha256_file, sha256_text, utc_now, write_and_verify_json

REQUIRED_FIELDS = (
    "task_id",
    "group_id",
    "task_type",
    "prompt",
    "target",
    "source",
    "verification_status",
    "verification_evidence",
    "content_sha256",
)

SECRET_PATTERNS = (
    ("AWS_KEY", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("GITHUB_TOKEN", re.compile(r"gh[pousr]_[A-Za-z0-9_]{20,}")),
    ("API_KEY_PREFIX", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{20,})\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("PRIVATE_KEY", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("DB_CREDENTIAL", re.compile(r"postgres(?:ql)?://[^\s:@]+:[^\s@]+@", re.IGNORECASE)),
)

PYTHON_CODE_BLOCK_RE = re.compile(r"```python\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_python_snippet(text: str) -> str | None:
    match = PYTHON_CODE_BLOCK_RE.search(text)
    if match:
        return match.group(1).strip()
    stripped = text.strip()
    if any(stripped.startswith(tok) for tok in ("def ", "class ", "import ", "from ", "async def ")):
        return stripped
    return None


def validate_record(record: dict[str, Any], *, check_python_ast: bool = True) -> list[str]:
    errors: list[str] = []
    for field in REQUIRED_FIELDS:
        val = record.get(field)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"MISSING_OR_EMPTY:{field}")

    task_type = str(record.get("task_type", ""))
    if task_type and task_type not in ALLOWED_TASK_TYPES:
        errors.append(f"INVALID_TASK_TYPE:{task_type}")

    source = str(record.get("source", "")).strip().lower()
    if source in FORBIDDEN_SOURCES:
        errors.append(f"FORBIDDEN_SOURCE:{source}")

    if str(record.get("verification_status", "")).upper() != "VERIFIED":
        errors.append("NOT_VERIFIED")

    prompt = str(record.get("prompt", ""))
    target = str(record.get("target", ""))
    expected_sha = sha256_text(f"{task_type}\n{prompt.strip()}\n---\n{target.strip()}")
    if record.get("content_sha256") and record.get("content_sha256") != expected_sha:
        errors.append("CONTENT_SHA256_MISMATCH")

    combined = f"{prompt}\n{target}"
    for rule_name, pattern in SECRET_PATTERNS:
        if pattern.search(combined):
            errors.append(f"SECRET_DETECTED:{rule_name}")

    if check_python_ast and task_type in ("python_bug_repair", "python_code_gen"):
        snippet = extract_python_snippet(target)
        if snippet is not None:
            try:
                ast.parse(snippet)
            except SyntaxError as syn_err:
                errors.append(f"PYTHON_SYNTAX_ERROR:line_{syn_err.lineno}")

    return errors


def validate_dataset_file(path: Path, report_out: Path | None = None) -> dict[str, Any]:
    if not path.is_file():
        return {"status": "FAILED", "reason": "DATASET_FILE_MISSING", "valid_count": 0, "invalid_count": 0}
    records = load_jsonl(path)
    invalid: list[dict[str, Any]] = []
    valid_count = 0
    for idx, rec in enumerate(records):
        errs = validate_record(rec)
        if errs:
            invalid.append({"index": idx, "task_id": rec.get("task_id"), "errors": errs})
        else:
            valid_count += 1

    report = {
        "status": "PASS" if records and not invalid else "FAILED",
        "timestamp": utc_now(),
        "dataset_file": str(path),
        "dataset_sha256": sha256_file(path),
        "total_count": len(records),
        "valid_count": valid_count,
        "invalid_count": len(invalid),
        "invalid_examples": invalid[:100],
    }
    if report_out:
        write_and_verify_json(report_out, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate ZYRQUEN JSONL dataset")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=False)
    args = parser.parse_args()
    report = validate_dataset_file(args.input, args.report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
