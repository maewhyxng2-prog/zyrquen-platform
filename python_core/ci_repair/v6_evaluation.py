"""V6 ranker evaluation with explicit blocked/invalid accounting.

Tasks may contain one or more accepted candidates (label=1). No labels are
inferred or fabricated; a task's gold rank is the best rank among accepted
candidates, matching the notebook's multi-acceptable-candidate fixtures.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping

from .v6_inference import rank_task_candidates
from .v6_ranker import V6Ranker


def load_tasks_jsonl(path: str | Path) -> list[dict]:
    rows = []
    for line_no, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSONL at line {line_no}: {exc}") from exc
        if not isinstance(row, dict) or not isinstance(row.get("candidates"), list):
            raise ValueError(f"Invalid task schema at line {line_no}")
        rows.append(row)
    return rows


def _metrics(ranks: list[int]) -> dict:
    count = len(ranks)
    if not count:
        return {
            "tasks": 0,
            "top1_accuracy": None,
            "top3_accuracy": None,
            "mrr": None,
        }
    return {
        "tasks": count,
        "top1_accuracy": sum(rank == 1 for rank in ranks) / count,
        "top3_accuracy": sum(rank <= 3 for rank in ranks) / count,
        "mrr": sum(1.0 / rank for rank in ranks) / count,
    }


def summarize_task_ranks(
    evaluated: list[dict],
    *,
    blocked_tasks: int = 0,
    invalid_tasks: int = 0,
    total_tasks: int | None = None,
) -> dict:
    """Summarize already computed gold ranks; useful for reproducible tests."""
    ranks = [int(row["gold_rank"]) for row in evaluated]
    by_group: dict[str, list[int]] = defaultdict(list)
    for row in evaluated:
        by_group[str(row.get("group") or "UNKNOWN")].append(int(row["gold_rank"]))
    total = total_tasks if total_tasks is not None else len(ranks) + blocked_tasks + invalid_tasks
    return {
        "schema": "zyrquen.v6.ranker_evaluation",
        "status": "EVALUATED" if ranks else "NO_EVALUABLE_TASKS",
        "total_tasks": total,
        "evaluated_tasks": len(ranks),
        "blocked_tasks": blocked_tasks,
        "invalid_tasks": invalid_tasks,
        "coverage": (len(ranks) / total) if total else None,
        **_metrics(ranks),
        "by_group": {key: _metrics(value) for key, value in sorted(by_group.items())},
        "gold_ranks": ranks,
    }


def best_accepted_rank(ranked: list[Mapping[str, Any]], labels: list[int]) -> int:
    """Return the best model rank among all accepted (label=1) candidates."""
    accepted = {i for i, label in enumerate(labels) if label == 1}
    if not accepted:
        raise ValueError("At least one accepted candidate is required")
    ranks = [
        int(item["rank"])
        for item in ranked
        if int(item["candidate_index"]) in accepted
    ]
    if len(ranks) != len(accepted):
        raise ValueError("A gold candidate is missing from ranked results")
    return min(ranks)


def evaluate_tasks(model: V6Ranker, tasks: Iterable[Mapping[str, Any]]) -> dict:
    evaluated = []
    blocked = 0
    invalid = 0
    rows = list(tasks)

    for position, task in enumerate(rows):
        candidates = task.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            invalid += 1
            continue
        labels = [candidate.get("label") for candidate in candidates]
        if any(label not in (0, 1) for label in labels) or labels.count(1) < 1:
            invalid += 1
            continue

        result = rank_task_candidates(model, task)
        if result["blocked_count"] or result["scored_count"] != len(candidates):
            blocked += 1
            continue

        gold_indices = [i for i, label in enumerate(labels) if label == 1]
        gold_rank = best_accepted_rank(result["ranked"], labels)
        gold_index = gold_indices[0]  # retained as a stable representative
        group = (
            task.get("defect_family")
            or task.get("category")
            or task.get("title")
            or "UNKNOWN"
        )
        evaluated.append({
            "task_id": str(task.get("task_id", position)),
            "group": str(group),
            "gold_index": gold_index,
            "gold_rank": int(gold_rank),
        })

    return summarize_task_ranks(
        evaluated,
        blocked_tasks=blocked,
        invalid_tasks=invalid,
        total_tasks=len(rows),
    )


def evaluate_jsonl(model: V6Ranker, dataset_path: str | Path) -> dict:
    path = Path(dataset_path)
    raw = path.read_bytes()
    tasks = load_tasks_jsonl(path)
    report = evaluate_tasks(model, tasks)
    report["dataset"] = str(path)
    report["dataset_sha256"] = hashlib.sha256(raw).hexdigest()
    report["tokenizer_version"] = "byte_utf8_v2_256_framed"
    report["input_profile"] = "build_short:buggy_code+H/H/X"
    report["correctness_verified"] = False
    return report
