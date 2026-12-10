"""ZYRQUEN V6 verified repository-repair data pipeline.

This module does not train or promote a model. It converts independently
verified repair evidence into canonical JSONL records and prevents leakage
between train/validation/unseen partitions at repository+base-commit level.
Python 3.11+, standard library only.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
from typing import Iterable, Mapping


SCHEMA = "zyrquen.v6.verified_repair_pair"
SPLIT_SCHEMA = "zyrquen.v6.repository_split"


@dataclass(frozen=True)
class RepairPair:
    repo: str
    base_commit: str
    task_id: str
    defect_family: str
    before_sha256: str
    patch_sha256: str
    after_sha256: str
    test_command: str
    baseline_failure_count: int
    post_failure_count: int
    regression_exit_code: int
    verification_url: str = ""
    schema: str = SCHEMA

    @property
    def pair_id(self) -> str:
        raw = "|".join((self.repo, self.base_commit, self.task_id,
                        self.before_sha256, self.patch_sha256, self.after_sha256))
        return hashlib.sha256(raw.encode()).hexdigest()

    def validate(self) -> list[str]:
        errors: list[str] = []
        for name in ("repo", "base_commit", "task_id", "defect_family",
                     "test_command", "before_sha256", "patch_sha256", "after_sha256"):
            if not getattr(self, name):
                errors.append(f"MISSING:{name}")
        for name in ("before_sha256", "patch_sha256", "after_sha256"):
            value = getattr(self, name)
            if value and (len(value) != 64 or any(c not in "0123456789abcdef" for c in value.lower())):
                errors.append(f"INVALID_SHA256:{name}")
        if self.baseline_failure_count <= 0:
            errors.append("BASELINE_MUST_FAIL")
        if self.post_failure_count != 0:
            errors.append("POST_REPAIR_TESTS_MUST_PASS")
        if self.regression_exit_code != 0:
            errors.append("REGRESSION_TESTS_MUST_PASS")
        if self.schema != SCHEMA:
            errors.append("SCHEMA_MISMATCH")
        return errors

    def to_record(self) -> dict:
        record = asdict(self)
        record["pair_id"] = self.pair_id
        record["verification_status"] = "VERIFIED"
        return record


def load_verified_pairs(path: str | Path) -> tuple[list[RepairPair], list[dict]]:
    """Load JSONL; reject malformed or unverified rows without silently fixing them."""
    accepted: list[RepairPair] = []
    rejected: list[dict] = []
    seen: set[str] = set()
    for line_no, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
            if raw.get("verification_status") not in (None, "VERIFIED"):
                raise ValueError("NOT_VERIFIED")
            fields = {k: raw[k] for k in RepairPair.__dataclass_fields__ if k in raw}
            pair = RepairPair(**fields)
            errors = pair.validate()
            if errors:
                raise ValueError(",".join(errors))
            if pair.pair_id in seen:
                raise ValueError("DUPLICATE_PAIR")
            seen.add(pair.pair_id)
            accepted.append(pair)
        except Exception as exc:
            rejected.append({"line": line_no, "reason": str(exc)})
    return accepted, rejected


def write_canonical_jsonl(pairs: Iterable[RepairPair], destination: str | Path) -> str:
    """Write only validated, unique records; return SHA-256 of the output."""
    rows: list[str] = []
    seen: set[str] = set()
    for pair in pairs:
        errors = pair.validate()
        if errors:
            raise ValueError(f"Refusing unverified pair {pair.task_id}: {errors}")
        if pair.pair_id in seen:
            raise ValueError(f"Duplicate pair: {pair.pair_id}")
        seen.add(pair.pair_id)
        rows.append(json.dumps(pair.to_record(), sort_keys=True, separators=(",", ":")))
    payload = ("\n".join(rows) + ("\n" if rows else "")).encode()
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()


def repository_group_split(
    pairs: Iterable[RepairPair], *, train: float = 0.70, validation: float = 0.15
) -> dict:
    """Deterministic group split; repository+base commit never crosses partitions.

    A single repository is intentionally marked NO_HELD_OUT_POSSIBLE rather
    than pretending task-level random splits are independent.
    """
    if not 0 < train < 1 or not 0 <= validation < 1 or train + validation >= 1:
        raise ValueError("Invalid split fractions")
    groups: dict[str, list[str]] = {}
    for pair in pairs:
        errors = pair.validate()
        if errors:
            raise ValueError(f"Invalid pair {pair.task_id}: {errors}")
        group = f"{pair.repo}@{pair.base_commit}"
        groups.setdefault(group, []).append(pair.pair_id)
    keys = sorted(groups, key=lambda k: hashlib.sha256(k.encode()).hexdigest())
    if len({k.split("@", 1)[0] for k in keys}) < 2:
        return {
            "schema": SPLIT_SCHEMA,
            "status": "NO_HELD_OUT_POSSIBLE",
            "reason": "Need at least two independent repositories for repository-held-out evaluation.",
            "groups": groups,
            "partitions": {"train": keys, "validation": [], "unseen": []},
        }
    n = len(keys)
    n_train = max(1, int(n * train))
    n_val = max(1, int(n * validation)) if validation else 0
    if n_train + n_val >= n:
        n_train, n_val = n - 2, 1
    return {
        "schema": SPLIT_SCHEMA,
        "status": "READY",
        "groups": groups,
        "partitions": {
            "train": keys[:n_train],
            "validation": keys[n_train:n_train + n_val],
            "unseen": keys[n_train + n_val:],
        },
    }
