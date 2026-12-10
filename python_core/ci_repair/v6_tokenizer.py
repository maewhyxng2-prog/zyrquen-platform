"""Exact V6 Ranker B V2-256 framed tokenizer recovered from the training notebook.

Training contract:
- TOKENIZER_VERSION=byte_utf8_v2_256_framed
- FRAMING_METHOD=length_prefixed_P_F_C
- build_short profile: buggy_code + H/H/X context
- each field is UTF-8 byte-length-prefixed, then carried losslessly via Latin-1
- >256 bytes is BLOCKED, never truncated
"""
from __future__ import annotations

from typing import Any, Mapping

PIPELINE_VERSION = "ranker_b_v2_256_framed"
TOKENIZER_VERSION = "byte_utf8_v2_256_framed"
FRAMING_METHOD = "length_prefixed_P_F_C"
MAX_SEQ_LEN = 256
VOCAB_SIZE = 257
PAD = 0
TRUNCATION_POLICY = "BLOCKED_NO_TRUNCATION"


def buggy_failing_line(task: Mapping[str, Any]) -> str:
    lines = [line for line in task["buggy_text"].splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _field(tag: str, value: str) -> bytes:
    if tag not in {"P", "F", "C"}:
        raise ValueError(f"Unsupported field tag: {tag}")
    if not isinstance(value, str):
        raise TypeError(f"Field {tag} must be str")
    raw = value.encode("utf-8")
    return f"{tag}{len(raw)}:".encode("utf-8") + raw


def build_input(task: Mapping[str, Any], candidate: Mapping[str, Any]) -> str:
    """Exact framed P/F/C builder used by the notebook."""
    for key in ("symbol", "category", "buggy_text", "failure"):
        if key not in task:
            raise KeyError(f"Task missing field: {key}")
    if "patch" not in candidate:
        raise KeyError("Candidate missing field: patch")
    ctx = f"{task['symbol']}|{task['category']}|{buggy_failing_line(task)}"
    raw = (
        _field("P", candidate["patch"])
        + _field("F", task["failure"])
        + _field("C", ctx)
    )
    return raw.decode("latin-1")


def build_short_input(task: Mapping[str, Any], candidate: Mapping[str, Any]) -> str:
    """Match the checkpoint's training/evaluation helper build_short()."""
    compact_task = dict(task)
    compact_task["buggy_text"] = compact_task.get("buggy_code", "")
    compact_task["symbol"] = "H"
    compact_task["category"] = "H"
    compact_task["failure"] = "X"
    return build_input(compact_task, candidate)


def parse_framed(text: str) -> tuple[str, str, str]:
    """Parse a framed Latin-1 carrier and return (patch, failure, context)."""
    data = text.encode("latin-1")
    fields: dict[str, str] = {}
    position = 0
    for expected_tag in ("P", "F", "C"):
        if data[position:position + 1].decode("ascii", errors="strict") != expected_tag:
            raise ValueError(f"Invalid frame tag at byte {position}")
        position += 1
        colon = data.find(b":", position)
        if colon < 0:
            raise ValueError("Missing frame length delimiter")
        length_text = data[position:colon].decode("ascii", errors="strict")
        if not length_text.isdigit():
            raise ValueError("Invalid frame byte length")
        length = int(length_text)
        position = colon + 1
        end = position + length
        if end > len(data):
            raise ValueError("Frame payload exceeds available bytes")
        fields[expected_tag] = data[position:end].decode("utf-8")
        position = end
    if position != len(data):
        raise ValueError(f"Trailing framed bytes: {len(data) - position}")
    return fields["P"], fields["F"], fields["C"]


def encode(text: str, max_len: int = MAX_SEQ_LEN):
    if not isinstance(text, str):
        raise TypeError("text must be str")
    if not 1 <= max_len <= MAX_SEQ_LEN:
        raise ValueError(f"max_len must be in 1..{MAX_SEQ_LEN}")
    raw = text.encode("latin-1")
    if len(raw) > max_len:
        return None, {
            "status": "BLOCKED",
            "reason": "INPUT_EXCEEDS_256",
            "bytes": len(raw),
            "max_len": max_len,
            "tokenizer_version": TOKENIZER_VERSION,
        }
    ids = [byte + 1 for byte in raw] + [PAD] * (max_len - len(raw))
    mask = [1] * len(raw) + [0] * (max_len - len(raw))
    return (ids, mask), {
        "status": "OK",
        "bytes": len(raw),
        "max_len": max_len,
        "tokenizer_version": TOKENIZER_VERSION,
        "framing_method": FRAMING_METHOD,
    }


def encode_candidate(task: Mapping[str, Any], candidate: Mapping[str, Any]):
    text = build_short_input(task, candidate)
    encoded, metadata = encode(text)
    return {
        "candidate": candidate,
        "text": text,
        "encoded": encoded,
        "meta": metadata,
    }


def encode_candidates(task: Mapping[str, Any]) -> list[dict]:
    return [encode_candidate(task, candidate) for candidate in task["candidates"]]
