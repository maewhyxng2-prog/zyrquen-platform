"""V11 4-split DataAdapter and zero-leakage gate for ZYRQUEN NAGI v11 datasets."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from apps.core.native.dataset import SCHEMA, V11_SPLITS

_V11_ENTITY_RE = re.compile(
    r"\b(?:(?:TR|VA|UN|OO)_E[0-9A-Za-z_]+|(?:node|item|step)_(?:tr|va|un|oo)_[0-9A-Za-z_]+|rec_(?:tr|va|un|oo)_e[0-9A-Za-z_]+)\b"
)


class DatasetLeakageError(ValueError):
    """Raised when entity or text overlap is detected across V11 splits."""


@dataclass
class LeakageReport:
    passed: bool
    violations: list[str] = field(default_factory=list)


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def _extract_entities_from_row(row: dict[str, Any]) -> set[str]:
    found: set[str] = set()
    for key in ("input", "target", "text", "full_text", "prompt", "response", "answer"):
        val = row.get(key)
        if isinstance(val, str) and val:
            found.update(_V11_ENTITY_RE.findall(val))
    return found


def _extract_normalized_text(row: dict[str, Any]) -> str | None:
    for key in ("input", "full_text", "text", "prompt"):
        val = row.get(key)
        if isinstance(val, str) and val.strip():
            return _normalize_text(val)
    return None


class DataAdapter:
    """Loads and audits the 4 canonical V11 splits (train, validation, unseen, ood)."""

    def __init__(self, dataset_dir: str | Path, *, verify_on_init: bool = False) -> None:
        self.dataset_dir = Path(dataset_dir)
        if verify_on_init:
            self.verify_manifest()

    def _split_path(self, split: str) -> Path:
        if split not in V11_SPLITS:
            raise ValueError(f"Unsupported V11 split {split!r}; expected one of {V11_SPLITS}")
        path = self.dataset_dir / f"{split}.jsonl"
        if path.is_symlink():
            raise ValueError(f"Symlink split file is not allowed: {path}")
        if not path.is_file():
            raise FileNotFoundError(f"Missing V11 split file: {path}")
        return path

    def verify_manifest(self) -> dict[str, Any]:
        manifest_path = self.dataset_dir / "manifest.json"
        if manifest_path.is_symlink():
            raise ValueError(f"Symlink manifest is not allowed: {manifest_path}")
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Missing V11 manifest.json in {self.dataset_dir}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("V11 manifest.json must be a JSON object")
        if manifest.get("schema") != SCHEMA:
            raise ValueError(
                f"Unexpected manifest schema {manifest.get('schema')!r}; expected {SCHEMA!r}"
            )

        files_meta = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
        splits_meta = manifest.get("splits") if isinstance(manifest.get("splits"), dict) else {}

        split_hashes: list[str] = []
        for split in V11_SPLITS:
            split_path = self._split_path(split)
            actual_sha = _sha256_file(split_path)
            split_hashes.append(actual_sha)

            entry = files_meta.get(f"{split}.jsonl") or splits_meta.get(split)
            if isinstance(entry, dict) and entry.get("sha256"):
                expected_sha = str(entry["sha256"]).strip().lower()
                if actual_sha != expected_sha:
                    raise ValueError(
                        f"SHA-256 mismatch for {split}.jsonl: actual={actual_sha} expected={expected_sha}"
                    )

        expected_content_sha = manifest.get("content_sha256")
        if isinstance(expected_content_sha, str) and expected_content_sha.strip():
            actual_content_sha = hashlib.sha256("".join(split_hashes).encode("utf-8")).hexdigest()
            if actual_content_sha != expected_content_sha.strip().lower():
                raise ValueError(
                    f"V11 content_sha256 mismatch: actual={actual_content_sha} expected={expected_content_sha}"
                )
        return manifest

    def load_split(self, split: str) -> list[dict[str, Any]]:
        path = self._split_path(split)
        rows: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as handle:
            for line_no, raw_line in enumerate(handle, start=1):
                line = raw_line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                if not isinstance(obj, dict):
                    raise ValueError(f"{path.name}:{line_no} must be a JSON object")
                rows.append(obj)
        return rows

    def load_all_splits(self) -> dict[str, list[dict[str, Any]]]:
        return {split: self.load_split(split) for split in V11_SPLITS}

    def detect_leakage(self) -> LeakageReport:
        splits = self.load_all_splits()
        entity_sets: dict[str, set[str]] = {}
        text_sets: dict[str, set[str]] = {}

        for split, rows in splits.items():
            ents: set[str] = set()
            texts: set[str] = set()
            for row in rows:
                ents.update(_extract_entities_from_row(row))
                norm_text = _extract_normalized_text(row)
                if norm_text:
                    texts.add(norm_text)
            entity_sets[split] = ents
            text_sets[split] = texts

        violations: list[str] = []
        for idx, left in enumerate(V11_SPLITS):
            for right in V11_SPLITS[idx + 1 :]:
                ent_overlap = entity_sets[left] & entity_sets[right]
                if ent_overlap:
                    sample = ",".join(sorted(ent_overlap)[:5])
                    violations.append(
                        f"entity_leakage:{left}<->{right}:{len(ent_overlap)}({sample})"
                    )
                text_overlap = text_sets[left] & text_sets[right]
                if text_overlap:
                    violations.append(
                        f"text_leakage:{left}<->{right}:{len(text_overlap)}"
                    )

        return LeakageReport(passed=len(violations) == 0, violations=violations)

    def validate_no_leakage(self) -> LeakageReport:
        report = self.detect_leakage()
        if not report.passed:
            raise DatasetLeakageError(
                "V11 dataset leakage detected: " + "; ".join(report.violations)
            )
        return report

    def prepare_splits(self) -> tuple[dict[str, list[dict[str, Any]]], LeakageReport]:
        splits = self.load_all_splits()
        report = self.validate_no_leakage()
        return splits, report


__all__ = ["DataAdapter", "DatasetLeakageError", "LeakageReport"]
