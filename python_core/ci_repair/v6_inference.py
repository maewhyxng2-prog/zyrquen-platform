"""Checkpoint-compatible V6 candidate scoring adapter.

Scores candidate patches using the exact compact input profile from training.
This is ranking only; it does not apply patches or certify correctness.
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
    mapped = []
    for item in ranked:
        original_index = ready[item["candidate_index"]][0]
        mapped.append({
            **item,
            "candidate_index": original_index,
            "label": encoded_rows[original_index]["candidate"].get("label"),
            "status": "SCORED",
        })

    return {
        "status": "SCORED" if mapped else "NO_SCORABLE_CANDIDATES",
        "ranked": mapped,
        "blocked": blocked,
        "scored_count": len(mapped),
        "blocked_count": len(blocked),
        "correctness_verified": False,
        "input_profile": "build_short:buggy_code+H/H/X",
        "tokenizer_version": "byte_utf8_v2_256_framed",
        "note": "Model score is a ranking signal, not proof that a patch is correct.",
    }
