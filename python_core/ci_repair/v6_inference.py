"""End-to-end V6 candidate scoring adapter.

This is ranking only. It does not apply patches, execute tests, or certify
correctness. Oversized candidates remain BLOCKED and are never truncated.
"""
from __future__ import annotations

from typing import Any, Mapping

from .v6_ranker import V6Ranker, rank_encoded_candidates
from .v6_tokenizer import encode_candidates


def rank_task_candidates(model: V6Ranker, task: Mapping[str, Any]) -> dict:
    encoded_rows = encode_candidates(task)
    ready = []
    blocked = []
    for index, row in enumerate(encoded_rows):
        if row["meta"]["status"] != "OK":
            blocked.append({
                "candidate_index": index,
                "label": row["candidate"].get("label"),
                "status": "BLOCKED",
                "reason": row["meta"].get("reason"),
                "bytes": row["meta"].get("bytes"),
            })
            continue
        ids, mask = row["encoded"]
        ready.append((index, ids, mask))

    ranked = rank_encoded_candidates(
        model,
        [(ids, mask) for _, ids, mask in ready],
    )
    mapped = [
        {
            **item,
            "candidate_index": ready[item["candidate_index"]][0],
            "label": encoded_rows[ready[item["candidate_index"]][0]]["candidate"].get("label"),
            "status": "SCORED",
        }
        for item in ranked
    ]
    return {
        "status": "SCORED" if mapped else "NO_SCORABLE_CANDIDATES",
        "ranked": mapped,
        "blocked": blocked,
        "scored_count": len(mapped),
        "blocked_count": len(blocked),
        "correctness_verified": False,
        "note": "Model score is a ranking signal, not proof that a patch is correct.",
    }
