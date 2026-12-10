"""Checkpoint-compatible V6 Ranker B V2-256 tokenizer.

Recovered contract: byte_utf8_v2_256_patch_first_compact_buggy.
PATCH is preserved first, followed by FAILURE and compact context.
Inputs exceeding 256 UTF-8 bytes are BLOCKED; never silently truncated.
"""
from __future__ import annotations

from typing import Any, Mapping

PIPELINE_VERSION = "ranker_b_v2_256"
TOKENIZER_VERSION = "byte_utf8_v2_256_patch_first_compact_buggy"
MAX_SEQ_LEN = 256
VOCAB_SIZE = 257
PAD = 0
TRUNCATION_POLICY = "BLOCKED_NO_TRUNCATION"

SEP_PATCH = "\\n<|PATCH|>\\n"
SEP_FAIL = "\\n<|FAILURE|>\\n"
SEP_CTX = "\\n<|CTX|>\\n"


def buggy_failing_line(task: Mapping[str, Any]) -> str:
    lines = [line for line in task["buggy_text"].splitlines() if line.strip()]
    return lines[-1] if lines else ""


def build_input(task: Mapping[str, Any], candidate: Mapping[str, Any]) -> str:
    required = ("patch",)
    missing = [key for key in required if key not in candidate]
    if missing:
        raise KeyError(f"Candidate missing fields: {missing}")
    for key in ("symbol", "category", "buggy_text", "failure"):
        if key not in task:
            raise KeyError(f"Task missing field: {key}")
    ctx = f"{task['symbol']}|{task['category']}|{buggy_failing_line(task)}"
    return (
        SEP_PATCH + candidate["patch"]
        + SEP_FAIL + task["failure"]
        + SEP_CTX + ctx
    )


def encode(text: str, max_len: int = MAX_SEQ_LEN):
    if not isinstance(text, str):
        raise TypeError("text must be str")
    if not 1 <= max_len <= MAX_SEQ_LEN:
        raise ValueError(f"max_len must be in 1..{MAX_SEQ_LEN}")
    raw = text.encode("utf-8")
    if len(raw) > max_len:
        return None, {
            "status": "BLOCKED",
            "reason": "INPUT_EXCEEDS_256",
            "bytes": len(raw),
            "max_len": max_len,
        }
    ids = [byte + 1 for byte in raw] + [PAD] * (max_len - len(raw))
    mask = [1] * len(raw) + [0] * (max_len - len(raw))
    return (ids, mask), {
        "status": "OK",
        "bytes": len(raw),
        "max_len": max_len,
        "tokenizer_version": TOKENIZER_VERSION,
    }


def encode_candidate(task: Mapping[str, Any], candidate: Mapping[str, Any]):
    text = build_input(task, candidate)
    encoded, metadata = encode(text)
    return {
        "candidate": candidate,
        "text": text,
        "encoded": encoded,
        "meta": metadata,
    }


def encode_candidates(task: Mapping[str, Any]) -> list[dict]:
    return [encode_candidate(task, candidate) for candidate in task["candidates"]]
