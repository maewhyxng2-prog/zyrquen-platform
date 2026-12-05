"""Cross-split dataset leakage detection: exact, near-duplicate (simhash + Jaccard), structural."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+|[^\sA-Za-z0-9_]")
_WORD_RE = re.compile(r"\w+", re.UNICODE)
_NUM_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
_IDENT_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")
_KEYWORDS = frozenset(
    "def class return if elif else for while in not and or is import from as with try except finally raise "
    "lambda None True False pass break continue yield assert del global nonlocal".split()
)


def _entry_text(x: Any) -> str:
    if isinstance(x, dict):
        for k in ("text", "content", "prompt", "input", "code", "claim"):
            if isinstance(x.get(k), str):
                return x[k]
        return " ".join(str(v) for v in x.values() if isinstance(v, str))
    return str(x)


def _norm(text: Any) -> str:
    return " ".join(str(text).lower().split())


_CODE_HINT_RE = re.compile(r"\bdef\s|\bclass\s|\breturn\b|[=(){}\[\]:]\s*\S")


def _is_code_like(text: Any) -> bool:
    return bool(_CODE_HINT_RE.search(str(text)))


def _structural(text: Any) -> str:
    s = str(text)
    s = _NUM_RE.sub("N", s)
    s = _IDENT_RE.sub(lambda m: m.group(0) if m.group(0) in _KEYWORDS else "I", s)
    return " ".join(s.split())


def _simhash(text: str) -> int:
    weights = [0] * 64
    words = _WORD_RE.findall(text.lower())
    grams = [" ".join(words[i:i + 2]) for i in range(max(len(words) - 1, 1))] or words
    for g in grams:
        h = int.from_bytes(hashlib.blake2b(g.encode("utf-8"), digest_size=8).digest(), "big")
        for b in range(64):
            weights[b] += 1 if (h >> b) & 1 else -1
    return sum(1 << b for b in range(64) if weights[b] > 0)


def _jaccard(a: str, b: str) -> float:
    sa, sb = set(_WORD_RE.findall(a.lower())), set(_WORD_RE.findall(b.lower()))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


@dataclass
class LeakageMatch:
    kind: str
    split_a: str
    index_a: int
    split_b: str
    index_b: int
    similarity: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class LeakageReport:
    matches: list[LeakageMatch] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.matches

    @property
    def exact_matches(self) -> int:
        return sum(1 for m in self.matches if m.kind == "exact")

    @property
    def near_duplicate_matches(self) -> int:
        return sum(1 for m in self.matches if m.kind == "near_duplicate")

    @property
    def structural_matches(self) -> int:
        return sum(1 for m in self.matches if m.kind == "structural")

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "exact_matches": self.exact_matches,
            "near_duplicate_matches": self.near_duplicate_matches,
            "structural_matches": self.structural_matches,
            "violations": list(self.violations),
            "matches": [m.to_dict() for m in self.matches[:50]],
        }


class DatasetLeakageDetector:
    def __init__(self, simhash_max_hamming: int = 12, min_semantic_similarity: float = 0.75) -> None:
        self.simhash_max_hamming = simhash_max_hamming
        self.min_semantic_similarity = min_semantic_similarity

    def check_entries(
        self,
        splits: dict[str, Iterable[Any]],
        *,
        reference_splits: dict[str, Iterable[Any]] | None = None,
        reference_conn: Any = None,  # sqlite3 connection: compare against previously ingested READY datasets
        check_internal_splits: bool = True,
        raise_on_leakage: bool = False,
    ) -> LeakageReport:
        report = LeakageReport()
        target = {k: [_entry_text(x) for x in v] for k, v in splits.items()}
        ref = {k: [_entry_text(x) for x in v] for k, v in (reference_splits or {}).items()}
        if reference_conn is not None:
            ref.update(self._load_db_reference(reference_conn))
        pairs: list[tuple[str, str]] = [(a, b) for a in target for b in ref if a != b]
        if check_internal_splits:
            names = list(target)
            pairs += [(names[i], names[j]) for i in range(len(names)) for j in range(i + 1, len(names))]
        for a, b in pairs:
            ea = target[a]
            eb = target[b] if b in target else ref[b]
            self._compare(a, ea, b, eb, report)
        report.violations = sorted({f"{m.kind}:{m.split_a}<->{m.split_b}" for m in report.matches})
        if raise_on_leakage and report.matches:
            raise ValueError(f"Dataset leakage detected: {report.violations}")
        return report

    @staticmethod
    def _load_db_reference(conn: Any, max_datasets: int = 20) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        try:
            rows = conn.execute(
                "SELECT id, records_json FROM datasets WHERE status != 'LEAKAGE_BLOCKED' "
                "ORDER BY created_at DESC LIMIT ?",
                (max_datasets,),
            ).fetchall()
        except Exception:
            return out
        for row in rows:
            try:
                obj = json.loads(row[1])
            except (TypeError, ValueError):
                continue
            for sp in ("train", "val", "test"):
                vals = obj.get(sp) if isinstance(obj, dict) else None
                if isinstance(vals, list) and vals:
                    out[f"db:{row[0]}:{sp}"] = [_entry_text(x) for x in vals]
        return out

    def _compare(self, a: str, ea: list[str], b: str, eb: list[str], report: LeakageReport) -> None:
        norm_b: dict[str, int] = {}
        struct_b: dict[str, int] = {}
        for j, t in enumerate(eb):
            norm_b.setdefault(_norm(t), j)
            struct_b.setdefault(_structural(t), j)
        sims_b = [_simhash(t) for t in eb]
        for i, t in enumerate(ea):
            n = _norm(t)
            if n in norm_b:
                report.matches.append(LeakageMatch("exact", a, i, b, norm_b[n]))
                continue
            sh = _simhash(t)
            found = False
            for j, h in enumerate(sims_b):
                if bin(sh ^ h).count("1") <= self.simhash_max_hamming:
                    sim = _jaccard(t, eb[j])
                    if sim >= self.min_semantic_similarity:
                        report.matches.append(LeakageMatch("near_duplicate", a, i, b, j, round(sim, 4)))
                        found = True
                        break
            if found:
                continue
            s = _structural(t)
            if len(s) >= 20 and _is_code_like(t) and s in struct_b and _is_code_like(eb[struct_b[s]]):
                report.matches.append(LeakageMatch("structural", a, i, b, struct_b[s], 1.0))
