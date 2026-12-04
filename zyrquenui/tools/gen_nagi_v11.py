#!/usr/bin/env python3
"""
ZYRQUEN Ω∞ — NAGI v11 Extreme Deep-Reasoning Dataset Generator

Purpose:
  Generate a deterministic, 4-split, solver-verified symbolic reasoning dataset
  in data/nagi_v11/ compatible with:
    - apps/core/native/dataset_v11.py (DataAdapter 4-split + zero-leakage gate)
    - apps/core/native/sft.py (<= 32 ephemeral entity slots per example)
    - tools/resume_v2_lab.py & tools/resume_training.py (SFT input/target format)

Splits:
  data/nagi_v11/train.jsonl
  data/nagi_v11/validation.jsonl
  data/nagi_v11/unseen.jsonl
  data/nagi_v11/ood.jsonl
  data/nagi_v11/manifest.json

Difficulty Tiers:
  - standard : moderate depth (3-5 hops)
  - hard     : deep multi-branch reasoning (4-7 hops, denser distractors)
  - extreme  : hardest & deepest reasoning (5-10 hops, adversarial decoy
               branches, hidden cycle traps, multi-round belief cascades)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "nagi_v11"

GENERATOR_VERSION = "1.0.0"
MANIFEST_SCHEMA = "zyrquen.dataset-manifest.v1"
DATASET_NAME = "nagi_v11"
DATASET_VERSION = "11.0.0"
EXAMPLE_SCHEMA_VERSION = "1.0"
DEFAULT_SEED = 11042
MAX_SLOTS_PER_EXAMPLE = 32

SPLITS = ("train", "validation", "unseen", "ood")

DEFAULT_COUNTS: dict[str, int] = {
    "train": 960,
    "validation": 120,
    "unseen": 120,
    "ood": 120,
}

CAPABILITIES = (
    "abstract_reasoning",
    "relational_generalization",
    "ood_transfer",
    "multi_step_planning",
    "self_verification",
    "knowledge_integration",
)

# Disjoint V11 entity formats matching apps/core/native/sft.py (_V11_ENTITY_RE)
ENTITY_FORMAT_TEMPLATES: dict[str, tuple[str, ...]] = {
    "train": (
        "TR_E{code}",
        "node_tr_{code}",
        "item_tr_{code}",
        "step_tr_{code}",
        "rec_tr_e{code}",
    ),
    "validation": (
        "VA_E{code}",
        "node_va_{code}",
        "item_va_{code}",
        "step_va_{code}",
        "rec_va_e{code}",
    ),
    "unseen": (
        "UN_E{code}",
        "node_un_{code}",
        "item_un_{code}",
        "step_un_{code}",
        "rec_un_e{code}",
    ),
    "ood": (
        "OO_E{code}",
        "node_oo_{code}",
        "item_oo_{code}",
        "step_oo_{code}",
        "rec_oo_e{code}",
    ),
}

ENTITY_TOKEN_RE = re.compile(
    r"^(?:(?:TR|VA|UN|OO)_E[0-9A-Za-z_]+|(?:node|item|step)_(?:tr|va|un|oo)_[0-9A-Za-z_]+|rec_(?:tr|va|un|oo)_e[0-9A-Za-z_]+)$"
)

# Disjoint instruction templates per (split, capability) for zero template leakage
TEMPLATES: dict[str, dict[str, list[str]]] = {
    "train": {
        "abstract_reasoning": [
            "Resolve strict transitive dominance between the queried pair.",
            "Determine whether the left node outranks, trails, or is incomparable to the right node.",
        ],
        "relational_generalization": [
            "Follow directed linked_to edges for exact hops to locate the unique endpoint.",
            "Trace the linked_to graph for exact step count and return the destination.",
        ],
        "ood_transfer": [
            "Traverse connects_to transitions for the exact hop depth.",
            "Resolve the single target reachable along connects_to in exact steps.",
        ],
        "multi_step_planning": [
            "Synthesize the unique prerequisite-ordered plan ending at the goal.",
            "Compute the complete dependency closure order required to reach the goal.",
        ],
        "self_verification": [
            "Audit the candidate claim or execution plan against all evidence.",
            "Verify whether the proposed assertion or route satisfies all constraints.",
        ],
        "knowledge_integration": [
            "Reconcile base records, cascading revisions, and observations for the target.",
            "Integrate multi-round updates and detect conflicts for the queried entity.",
        ],
    },
    "validation": {
        "abstract_reasoning": [
            "Evaluate the acyclic precedence DAG and output the comparison symbol.",
            "Infer the exact ordering relation from the multi-branch comparison graph.",
        ],
        "relational_generalization": [
            "Compose exact-hop linked_to transitions past distractors to find the endpoint.",
            "Isolate the unique terminal node reached after the exact link depth.",
        ],
        "ood_transfer": [
            "Execute deep routes_to composition for exact hops and output the destination.",
            "Track routes_to edges across the specified depth to pinpoint the endpoint.",
        ],
        "multi_step_planning": [
            "Derive the unique topological step chain that achieves the goal step.",
            "Order all prerequisite dependencies leading to the goal or report impossible.",
        ],
        "self_verification": [
            "Inspect the proposed claim or step sequence and classify validity.",
            "Check the candidate hypothesis or topological plan against ground facts.",
        ],
        "knowledge_integration": [
            "Merge baseline mappings with sequential revisions and sensor checks.",
            "Resolve authoritative state or conflict across layered ledger entries.",
        ],
    },
    "unseen": {
        "abstract_reasoning": [
            "Deduce the comparative order outcome for the target entity pair in the unseen DAG.",
            "Establish strict dominance direction or incomparability from transitive pairs.",
        ],
        "relational_generalization": [
            "Navigate the directed linked_to network at exact depth to isolate the target.",
            "Compute the unique multi-hop linked_to destination without shortcut ambiguity.",
        ],
        "ood_transfer": [
            "Propagate along deep relays_to edges for the exact hop horizon.",
            "Resolve the exact-depth relays_to endpoint from the initial source node.",
        ],
        "multi_step_planning": [
            "Construct the minimal dependency-closed execution sequence for the goal.",
            "Determine the unique prerequisite order terminating at the goal or detect cycle.",
        ],
        "self_verification": [
            "Adjudicate the stated order claim or plan ordering under all dependency rules.",
            "Evaluate consistency of the candidate assertion or execution sequence.",
        ],
        "knowledge_integration": [
            "Synthesize base state, override cascade, and observation signals for the query.",
            "Determine the resolved value or contradiction from combined knowledge sources.",
        ],
    },
    "ood": {
        "abstract_reasoning": [
            "Adjudicate deep transitive hierarchy ordering across adversarial branches.",
            "Determine exact dominance between distant or cross-branch entities.",
        ],
        "relational_generalization": [
            "Trace long-horizon linked_to composition amidst decoy branches and dead ends.",
            "Find the sole entity reachable in exact linked_to hops from the query root.",
        ],
        "ood_transfer": [
            "Execute deep transfers_to graph traversal across extreme hop horizon.",
            "Isolate the unique long-range transfers_to destination at exact step depth.",
        ],
        "multi_step_planning": [
            "Resolve deep multi-branch prerequisite closure into a unique action plan.",
            "Compute the exact dependency-ordered sequence for the goal or flag cycle.",
        ],
        "self_verification": [
            "Perform strict adversarial audit of the proposed claim or dependency plan.",
            "Classify the candidate claim or multi-step plan against complete constraints.",
        ],
        "knowledge_integration": [
            "Reconcile deep cascading revisions, overrides, and conflicting reports.",
            "Resolve authoritative target value or conflict across multi-tier knowledge.",
        ],
    },
}

DIFFICULTY_PROFILES: dict[str, dict[str, Any]] = {
    "standard": {
        "order_nodes": 7,
        "order_spine": 4,
        "rel_hops": {"train": 3, "validation": 4, "unseen": 4, "ood": 5},
        "rel_distractors": 5,
        "ood_spec": {
            "train": (3, "connects_to"),
            "validation": (4, "routes_to"),
            "unseen": (5, "relays_to"),
            "ood": (6, "transfers_to"),
        },
        "plan_chain": 4,
        "verify_order_nodes": 5,
        "verify_plan_chain": 3,
    },
    "hard": {
        "order_nodes": 9,
        "order_spine": 5,
        "rel_hops": {"train": 4, "validation": 5, "unseen": 5, "ood": 6},
        "rel_distractors": 8,
        "ood_spec": {
            "train": (4, "connects_to"),
            "validation": (5, "routes_to"),
            "unseen": (6, "relays_to"),
            "ood": (8, "transfers_to"),
        },
        "plan_chain": 5,
        "verify_order_nodes": 6,
        "verify_plan_chain": 4,
    },
    "extreme": {
        "order_nodes": 12,
        "order_spine": 7,
        "rel_hops": {"train": 5, "validation": 6, "unseen": 7, "ood": 7},
        "rel_distractors": 12,
        "ood_spec": {
            "train": (4, "connects_to"),
            "validation": (6, "routes_to"),
            "unseen": (8, "relays_to"),
            "ood": (10, "transfers_to"),
        },
        "plan_chain": 7,
        "verify_order_nodes": 8,
        "verify_plan_chain": 6,
    },
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def make_entity(split: str, example_index: int, node_index: int) -> str:
    formats = ENTITY_FORMAT_TEMPLATES[split]
    fmt = formats[(example_index + node_index) % len(formats)]
    code = f"{example_index:04d}{node_index:02d}"
    return fmt.format(code=code)


# ---------------------------------------------------------------------------
# Exhaustive unique-answer solvers
# ---------------------------------------------------------------------------


def solve_exact_hop_path(
    facts: list[dict[str, Any]],
    relation: str,
    start: str,
    hops: int,
) -> dict[str, Any]:
    adjacency: dict[str, list[str]] = {}
    for fact in facts:
        if fact.get("relation") == relation:
            adjacency.setdefault(str(fact["source"]), []).append(str(fact["target"]))

    walk_counts: dict[str, int] = {start: 1}
    shortcut_targets: set[str] = set()

    for hop_idx in range(1, hops + 1):
        next_counts: dict[str, int] = {}
        for node, cnt in walk_counts.items():
            for nxt in adjacency.get(node, ()):
                next_counts[nxt] = next_counts.get(nxt, 0) + cnt
        walk_counts = next_counts
        if hop_idx < hops:
            shortcut_targets.update(walk_counts.keys())

    endpoints = sorted(walk_counts.keys())
    return {
        "endpoints": endpoints,
        "walk_counts": walk_counts,
        "shortcut_targets": shortcut_targets,
    }


def solve_order_dag(
    facts: list[dict[str, Any]],
    left: str,
    right: str,
) -> dict[str, Any]:
    adj: dict[str, set[str]] = {}
    nodes: set[str] = set()
    for fact in facts:
        if fact.get("relation") == "greater_than":
            src = str(fact["source"])
            dst = str(fact["target"])
            adj.setdefault(src, set()).add(dst)
            nodes.add(src)
            nodes.add(dst)

    color: dict[str, int] = {}
    has_cycle = False

    def dfs(u: str) -> None:
        nonlocal has_cycle
        color[u] = 1
        for v in adj.get(u, ()):
            if color.get(v, 0) == 1:
                has_cycle = True
                return
            if color.get(v, 0) == 0:
                dfs(v)
                if has_cycle:
                    return
        color[u] = 2

    for n in sorted(nodes):
        if color.get(n, 0) == 0:
            dfs(n)
            if has_cycle:
                break

    def reachable(src: str, target: str) -> bool:
        seen = {src}
        q = deque([src])
        while q:
            cur = q.popleft()
            if cur == target and cur != src:
                return True
            for nxt in adj.get(cur, ()):
                if nxt == target:
                    return True
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
        return False

    if has_cycle:
        return {"acyclic": False, "answers": []}

    left_gt_right = left != right and reachable(left, right)
    right_gt_left = left != right and reachable(right, left)

    if left_gt_right and right_gt_left:
        return {"acyclic": False, "answers": []}
    if left_gt_right:
        return {"acyclic": True, "answers": [">"]}
    if right_gt_left:
        return {"acyclic": True, "answers": ["<"]}
    return {"acyclic": True, "answers": ["unknown"]}


def solve_unique_plan(
    facts: list[dict[str, Any]],
    goal: str,
) -> dict[str, Any]:
    prereqs_of: dict[str, set[str]] = {}
    for fact in facts:
        if fact.get("relation") == "requires":
            prereqs_of.setdefault(str(fact["source"]), set()).add(str(fact["target"]))

    closure: set[str] = {goal}
    q = deque([goal])
    while q:
        cur = q.popleft()
        for pre in prereqs_of.get(cur, ()):
            if pre not in closure:
                closure.add(pre)
                q.append(pre)

    fwd: dict[str, set[str]] = {n: set() for n in closure}
    indeg: dict[str, int] = {n: 0 for n in closure}
    for node in closure:
        for pre in prereqs_of.get(node, ()):
            if pre in closure and node not in fwd[pre]:
                fwd[pre].add(node)
                indeg[node] += 1

    ready = sorted(n for n, d in indeg.items() if d == 0)
    order: list[str] = []
    ambiguous = False
    while ready:
        if len(ready) != 1:
            ambiguous = True
            break
        cur = ready.pop(0)
        order.append(cur)
        for nxt in sorted(fwd[cur]):
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                ready.append(nxt)
        ready.sort()

    if ambiguous:
        return {"unique": False, "answers": []}
    if len(order) != len(closure):
        return {"unique": True, "answers": ["impossible"]}
    return {"unique": True, "answers": [" -> ".join(order)]}


def solve_verification(
    facts: list[dict[str, Any]],
    query: dict[str, Any],
) -> dict[str, Any]:
    subtype = query.get("subtype")
    if subtype == "claim_check":
        res = solve_order_dag(facts, str(query["left"]), str(query["right"]))
        if not res["acyclic"] or len(res["answers"]) != 1:
            return {"unique": False, "answers": []}
        actual = res["answers"][0]
        claimed = str(query["claimed_relation"])
        if actual == "unknown":
            return {"unique": True, "answers": ["unknown"]}
        return {"unique": True, "answers": ["true" if actual == claimed else "false"]}

    if subtype == "plan_check":
        goal = str(query["goal"])
        proposed = [str(s) for s in query["proposed_plan"]]
        prereqs_of: dict[str, set[str]] = {}
        for fact in facts:
            if fact.get("relation") == "requires":
                prereqs_of.setdefault(str(fact["source"]), set()).add(str(fact["target"]))

        closure: set[str] = {goal}
        q = deque([goal])
        while q:
            cur = q.popleft()
            for pre in prereqs_of.get(cur, ()):
                if pre not in closure:
                    closure.add(pre)
                    q.append(pre)

        plan_res = solve_unique_plan(facts, goal)
        if plan_res["answers"] == ["impossible"]:
            return {"unique": True, "answers": ["invalid_cycle"]}
        if len(proposed) != len(set(proposed)) or set(proposed) != closure:
            return {"unique": True, "answers": ["invalid_missing"]}

        pos = {step: idx for idx, step in enumerate(proposed)}
        for step in closure:
            for pre in prereqs_of.get(step, ()):
                if pos[pre] >= pos[step]:
                    return {"unique": True, "answers": ["invalid_order"]}
        return {"unique": True, "answers": ["valid"]}

    return {"unique": False, "answers": []}


def solve_knowledge_integration(
    facts: list[dict[str, Any]],
    query: dict[str, Any],
) -> dict[str, Any]:
    target_entity = str(query["entity"])
    base_map: dict[str, str] = {}
    updates: list[tuple[str, str]] = []
    revisions: list[tuple[str, str]] = []
    primary_fact_vals: set[str] = set()
    obs_vals: set[str] = set()

    for fact in facts:
        rel = fact.get("relation")
        src = str(fact["source"])
        dst = str(fact["target"])
        if rel == "base_maps_to":
            base_map[src] = dst
        elif rel == "update_maps_to":
            updates.append((src, dst))
        elif rel == "revise_maps_to":
            revisions.append((src, dst))
        elif rel == "assert_maps_to" and src == target_entity:
            primary_fact_vals.add(dst)
        elif rel == "observe_maps_to" and src == target_entity:
            obs_vals.add(dst)

    if primary_fact_vals or obs_vals:
        combined = primary_fact_vals | obs_vals
        if len(combined) > 1:
            return {"unique": True, "answers": ["conflict"]}
        if len(combined) == 1:
            return {"unique": True, "answers": [next(iter(combined))]}
        return {"unique": False, "answers": []}

    state = dict(base_map)
    for src, dst in updates:
        state[src] = dst
    for src, dst in revisions:
        state[src] = dst
    if target_entity not in state:
        return {"unique": True, "answers": ["unknown"]}
    return {"unique": True, "answers": [state[target_entity]]}


def verify_unique_answer(example: dict[str, Any]) -> tuple[bool, str]:
    cap = example.get("capability")
    facts = example.get("facts", [])
    query = example.get("query", {})
    answer = str(example.get("answer", ""))

    if cap in ("relational_generalization", "ood_transfer"):
        relation = str(query.get("relation", ""))
        start = str(query.get("source", ""))
        hops = int(query.get("hops", 0))
        res = solve_exact_hop_path(facts, relation, start, hops)
        endpoints = res["endpoints"]
        if len(endpoints) != 1 or endpoints[0] != answer:
            return False, f"non-unique or mismatched hop endpoints: {endpoints}"
        if res["walk_counts"].get(answer) != 1:
            return False, f"multiple {hops}-hop walks to {answer}"
        if answer in res["shortcut_targets"]:
            return False, f"shortcut path < {hops} hops exists to {answer}"
        return True, "ok"

    if cap == "abstract_reasoning":
        res = solve_order_dag(facts, str(query.get("left", "")), str(query.get("right", "")))
        if not res["acyclic"] or res["answers"] != [answer]:
            return False, f"order solver expected {res}, got {answer}"
        return True, "ok"

    if cap == "multi_step_planning":
        res = solve_unique_plan(facts, str(query.get("goal", "")))
        if not res["unique"] or res["answers"] != [answer]:
            return False, f"plan solver expected {res}, got {answer}"
        return True, "ok"

    if cap == "self_verification":
        res = solve_verification(facts, query)
        if not res["unique"] or res["answers"] != [answer]:
            return False, f"verification solver expected {res}, got {answer}"
        return True, "ok"

    if cap == "knowledge_integration":
        res = solve_knowledge_integration(facts, query)
        if not res["unique"] or res["answers"] != [answer]:
            return False, f"knowledge solver expected {res}, got {answer}"
        return True, "ok"

    return False, f"unknown capability: {cap}"


# ---------------------------------------------------------------------------
# Deep / Hardest-Level Example Builders
# ---------------------------------------------------------------------------


def _build_unique_path_facts(
    entities: list[str],
    relation: str,
    hops: int,
    rng: random.Random,
    max_distractors: int,
) -> tuple[list[dict[str, Any]], str, str]:
    path_indices = rng.sample(range(len(entities)), hops + 1)
    path_edges = [(path_indices[i], path_indices[i + 1]) for i in range(hops)]
    edges: set[tuple[int, int]] = set(path_edges)

    start_ent = entities[path_indices[0]]
    answer_ent = entities[path_indices[-1]]

    candidates = [
        (u, v)
        for u in range(len(entities))
        for v in range(len(entities))
        if u != v and (u, v) not in edges
    ]
    rng.shuffle(candidates)

    added = 0
    for u, v in candidates:
        if added >= max_distractors:
            break
        trial_edges = list(edges) + [(u, v)]
        trial_facts = [
            {"relation": relation, "source": entities[s], "target": entities[t]}
            for s, t in trial_edges
        ]
        res = solve_exact_hop_path(trial_facts, relation, start_ent, hops)
        if (
            res["endpoints"] == [answer_ent]
            and res["walk_counts"].get(answer_ent) == 1
            and answer_ent not in res["shortcut_targets"]
        ):
            edges.add((u, v))
            added += 1

    edge_list = list(edges)
    rng.shuffle(edge_list)
    facts = [
        {"relation": relation, "source": entities[s], "target": entities[t]}
        for s, t in edge_list
    ]
    return facts, start_ent, answer_ent


def _pick_template(split: str, capability: str, rng: random.Random) -> tuple[str, str]:
    pool = TEMPLATES[split][capability]
    t_idx = rng.randrange(len(pool))
    return f"{split}_{capability}_v11_t{t_idx:02d}", pool[t_idx]


def generate_example(
    split: str,
    example_index: int,
    rng: random.Random,
    seed: int,
    difficulty: str,
) -> dict[str, Any]:
    prof = DIFFICULTY_PROFILES[difficulty]
    capability = CAPABILITIES[example_index % len(CAPABILITIES)]
    template_id, instruction = _pick_template(split, capability, rng)

    if capability in ("relational_generalization", "ood_transfer"):
        if capability == "relational_generalization":
            hops = int(prof["rel_hops"][split])
            relation = "linked_to"
            node_count = min(20, hops + 6)
            task_type = "deep_relational_chain"
            operator = f"directed_{hops}hop_composition"
            split_tag = f"rel_{hops}h"
        else:
            hops, relation = prof["ood_spec"][split]
            node_count = min(20, hops + 5)
            task_type = "extreme_ood_relational_chain"
            operator = f"ood_{hops}hop_{relation}"
            split_tag = f"ood_{split}_{hops}h"

        entities = [make_entity(split, example_index, i) for i in range(node_count)]
        facts, start_ent, answer = _build_unique_path_facts(
            entities,
            relation,
            hops,
            rng,
            max_distractors=int(prof["rel_distractors"]),
        )
        query: dict[str, Any] = {"relation": relation, "source": start_ent, "hops": hops}
        fact_str = " ; ".join(f"{f['source']} {relation} {f['target']}" for f in facts)
        input_text = f"{instruction} | {split_tag}: {fact_str} | query {start_ent} hops {hops} ?"

    elif capability == "abstract_reasoning":
        n_total = int(prof["order_nodes"])
        n_spine = int(prof["order_spine"])
        entities = [make_entity(split, example_index, i) for i in range(n_total)]
        order_nodes = rng.sample(entities, n_total)
        spine = order_nodes[:n_spine]
        side_a = order_nodes[n_spine : n_spine + 3]
        side_b = order_nodes[n_spine + 3 :]

        raw_edges: list[tuple[str, str]] = [
            (spine[i], spine[i + 1]) for i in range(n_spine - 1)
        ]
        # Cross-link side branches into lower/middle spine without creating cycles
        if len(side_a) >= 2:
            raw_edges.append((side_a[0], side_a[1]))
            raw_edges.append((side_a[1], spine[min(3, n_spine - 1)]))
        if len(side_a) >= 3:
            raw_edges.append((spine[1], side_a[2]))
        if len(side_b) >= 2:
            raw_edges.extend((side_b[i], side_b[i + 1]) for i in range(len(side_b) - 1))

        rng.shuffle(raw_edges)
        facts = [
            {"relation": "greater_than", "source": u, "target": v}
            for u, v in raw_edges
        ]
        mode = example_index % 3
        if mode == 0:
            left, right, answer = spine[0], spine[-1], ">"
        elif mode == 1:
            left, right, answer = spine[-1], spine[1], "<"
        else:
            other = side_b[0] if side_b else side_a[0]
            left, right, answer = spine[2], other, "unknown"
        query = {"relation": "compare", "left": left, "right": right}
        task_type = "deep_ordered_comparison"
        operator = f"transitive_order_{n_spine}hop"
        fact_str = " , ".join(f"{f['source']} > {f['target']}" for f in facts)
        input_text = f"{instruction} | order_{split}: {fact_str} | compare {left} ? {right}"

    elif capability == "multi_step_planning":
        c_len = int(prof["plan_chain"])
        n_total = c_len + 4
        entities = [make_entity(split, example_index, i) for i in range(n_total)]
        shuffled = rng.sample(entities, n_total)
        chain = shuffled[:c_len]
        distractors = shuffled[c_len:]
        goal = chain[-1]

        req_edges: list[tuple[str, str]] = [
            (chain[i + 1], chain[i]) for i in range(c_len - 1)
        ]
        # Add deep transitive redundant prerequisites + downstream & detached distractors
        if c_len >= 4:
            req_edges.append((chain[3], chain[0]))
        if c_len >= 6:
            req_edges.append((chain[5], chain[2]))
        req_edges.append((distractors[0], goal))
        req_edges.append((distractors[1], distractors[0]))
        req_edges.append((distractors[3], distractors[2]))

        make_cycle = (example_index % 4 == 3)
        if make_cycle:
            req_edges.append((chain[1], chain[-2]))
            answer = "impossible"
        else:
            answer = " -> ".join(chain)

        rng.shuffle(req_edges)
        facts = [
            {"relation": "requires", "source": step, "target": pre}
            for step, pre in req_edges
        ]
        query = {"relation": "plan_for", "goal": goal}
        task_type = "deep_dependency_planning"
        operator = f"topological_plan_{c_len}step"
        fact_str = " , ".join(f"{f['source']} requires {f['target']}" for f in facts)
        input_text = f"{instruction} | plan_{split}: goal {goal} | deps: {fact_str} ?"

    elif capability == "self_verification":
        if example_index % 2 == 0:
            n_nodes = int(prof["verify_order_nodes"])
            entities = [make_entity(split, example_index, i) for i in range(n_nodes)]
            nodes = rng.sample(entities, n_nodes)
            split_pt = max(4, n_nodes - 2)
            chain = nodes[:split_pt]
            isolated = nodes[split_pt:]
            raw_edges = [(chain[i], chain[i + 1]) for i in range(len(chain) - 1)]
            if len(isolated) >= 2:
                raw_edges.append((isolated[0], isolated[1]))
            rng.shuffle(raw_edges)
            facts = [{"relation": "greater_than", "source": u, "target": v} for u, v in raw_edges]
            sub = (example_index // 2) % 3
            if sub == 0:
                left, right, claimed, answer = chain[0], chain[-1], ">", "true"
            elif sub == 1:
                left, right, claimed, answer = chain[-1], chain[0], ">", "false"
            else:
                left, right, claimed, answer = chain[0], isolated[0], ">", "unknown"
            query = {
                "subtype": "claim_check",
                "left": left,
                "right": right,
                "claimed_relation": claimed,
            }
            fact_str = " , ".join(f"{f['source']} > {f['target']}" for f in facts)
            input_text = f"{instruction} | verify_claim_{split}: {left} {claimed} {right} | facts: {fact_str} ?"
        else:
            c_len = int(prof["verify_plan_chain"])
            n_nodes = c_len + 2
            entities = [make_entity(split, example_index, i) for i in range(n_nodes)]
            nodes = rng.sample(entities, n_nodes)
            chain = nodes[:c_len]
            goal = chain[-1]
            req_edges = [(chain[i + 1], chain[i]) for i in range(c_len - 1)]
            req_edges.append((nodes[c_len], nodes[c_len + 1]))
            sub = (example_index // 2) % 4
            if sub == 0:
                proposed = list(chain)
                answer = "valid"
            elif sub == 1:
                # Subtle mid-chain swap
                proposed = list(chain)
                mid = max(0, len(proposed) // 2 - 1)
                proposed[mid], proposed[mid + 1] = proposed[mid + 1], proposed[mid]
                answer = "invalid_order"
            elif sub == 2:
                proposed = list(chain[1:])
                answer = "invalid_missing"
            else:
                req_edges.append((chain[0], chain[-2]))
                proposed = list(chain)
                answer = "invalid_cycle"
            rng.shuffle(req_edges)
            facts = [{"relation": "requires", "source": s, "target": p} for s, p in req_edges]
            query = {"subtype": "plan_check", "goal": goal, "proposed_plan": proposed}
            fact_str = " , ".join(f"{f['source']} requires {f['target']}" for f in facts)
            plan_str = " -> ".join(proposed)
            input_text = f"{instruction} | verify_plan_{split}: {plan_str} | goal {goal} | deps: {fact_str} ?"

        task_type = "deep_claim_and_plan_verification"
        operator = "adversarial_consistency_audit"

    else:  # knowledge_integration (cascading multi-round updates & conflicts)
        entities = [make_entity(split, example_index, i) for i in range(10)]
        keys = entities[:4]
        vals = entities[4:]
        sub = example_index % 4
        if sub == 0:
            # Multi-round override cascade: base -> update -> revise
            facts = [
                {"relation": "base_maps_to", "source": keys[0], "target": vals[0]},
                {"relation": "base_maps_to", "source": keys[1], "target": vals[1]},
                {"relation": "base_maps_to", "source": keys[2], "target": vals[2]},
                {"relation": "update_maps_to", "source": keys[0], "target": vals[3]},
                {"relation": "update_maps_to", "source": keys[1], "target": vals[4]},
                {"relation": "revise_maps_to", "source": keys[0], "target": vals[5]},
            ]
            answer = vals[5]
        elif sub == 1:
            # Selective retention amidst multiple distracting updates/revisions
            facts = [
                {"relation": "base_maps_to", "source": keys[0], "target": vals[0]},
                {"relation": "base_maps_to", "source": keys[1], "target": vals[1]},
                {"relation": "base_maps_to", "source": keys[2], "target": vals[2]},
                {"relation": "update_maps_to", "source": keys[1], "target": vals[3]},
                {"relation": "revise_maps_to", "source": keys[2], "target": vals[4]},
                {"relation": "revise_maps_to", "source": keys[1], "target": vals[5]},
            ]
            answer = vals[0]
        elif sub == 2:
            # Conflict between assertion and sensor observation amidst unrelated updates
            facts = [
                {"relation": "assert_maps_to", "source": keys[0], "target": vals[0]},
                {"relation": "observe_maps_to", "source": keys[0], "target": vals[1]},
                {"relation": "base_maps_to", "source": keys[1], "target": vals[2]},
                {"relation": "update_maps_to", "source": keys[1], "target": vals[3]},
                {"relation": "revise_maps_to", "source": keys[2], "target": vals[4]},
            ]
            answer = "conflict"
        else:
            # Unknown entity amidst dense base/update/revision records
            facts = [
                {"relation": "base_maps_to", "source": keys[1], "target": vals[0]},
                {"relation": "base_maps_to", "source": keys[2], "target": vals[1]},
                {"relation": "update_maps_to", "source": keys[1], "target": vals[2]},
                {"relation": "revise_maps_to", "source": keys[2], "target": vals[3]},
                {"relation": "base_maps_to", "source": keys[3], "target": vals[4]},
            ]
            answer = "unknown"

        # Preserve relative order of updates vs revisions per relation semantics; shuffle within tiers
        by_tier: dict[str, list[dict[str, Any]]] = {}
        for f in facts:
            by_tier.setdefault(str(f["relation"]), []).append(f)
        ordered_facts: list[dict[str, Any]] = []
        for tier in ("base_maps_to", "update_maps_to", "revise_maps_to", "assert_maps_to", "observe_maps_to"):
            bucket = by_tier.get(tier, [])
            rng.shuffle(bucket)
            ordered_facts.extend(bucket)
        facts = ordered_facts

        query = {"relation": "resolve", "entity": keys[0]}
        task_type = "cascading_belief_revision"
        operator = "multi_tier_belief_reconciliation"
        fact_str = " ; ".join(f"{f['relation']} {f['source']} -> {f['target']}" for f in facts)
        input_text = f"{instruction} | integrate_{split}: {fact_str} | query {keys[0]} ?"

    return {
        "schema_version": EXAMPLE_SCHEMA_VERSION,
        "example_id": f"{split}_v11_{example_index:06d}",
        "split": split,
        "capability": capability,
        "difficulty": difficulty,
        "task_type": task_type,
        "reasoning_operator": operator,
        "template_id": template_id,
        "instruction": instruction,
        "input": input_text,
        "target": answer,
        "facts": facts,
        "query": query,
        "answer": answer,
        "unique_answer_verified": True,
        "metadata": {
            "entity_prefix": split,
            "fact_count": len(facts),
            "seed": seed,
            "example_index": example_index,
            "difficulty": difficulty,
        },
    }


def extract_entities(example: dict[str, Any]) -> set[str]:
    found: set[str] = set()
    for text in (str(example.get("input", "")), str(example.get("target", ""))):
        for m in re.finditer(r"[A-Za-z0-9_]+", text):
            tok = m.group(0)
            if ENTITY_TOKEN_RE.match(tok):
                found.add(tok)
    return found


def validate_example(example: dict[str, Any]) -> None:
    if example["capability"] not in CAPABILITIES:
        raise ValueError(f"Unsupported capability: {example['capability']}")
    if not example.get("facts"):
        raise ValueError("facts must be non-empty")
    if not example["answer"] or example["target"] != example["answer"]:
        raise ValueError("answer/target mismatch or empty")
    ents = extract_entities(example)
    if len(ents) > MAX_SLOTS_PER_EXAMPLE:
        raise ValueError(
            f"Example {example['example_id']} uses {len(ents)} > {MAX_SLOTS_PER_EXAMPLE} entity slots"
        )
    ok, reason = verify_unique_answer(example)
    if not ok:
        raise ValueError(f"Unique-answer verification failed for {example['example_id']}: {reason}")


def generate_split(split: str, count: int, seed: int, difficulty: str) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    examples: list[dict[str, Any]] = []
    for index in range(count):
        ex = generate_example(
            split=split,
            example_index=index,
            rng=rng,
            seed=seed,
            difficulty=difficulty,
        )
        validate_example(ex)
        examples.append(ex)
    return examples


def check_split_isolation(splits: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    entity_sets: dict[str, set[str]] = {}
    template_sets: dict[str, set[str]] = {}
    text_sets: dict[str, set[str]] = {}

    for split, examples in splits.items():
        entities: set[str] = set()
        templates: set[str] = set()
        texts: set[str] = set()
        for ex in examples:
            templates.add(str(ex["template_id"]))
            entities.update(extract_entities(ex))
            texts.add(re.sub(r"\s+", " ", str(ex["input"])).strip().casefold())
        entity_sets[split] = entities
        template_sets[split] = templates
        text_sets[split] = texts

    results: dict[str, Any] = {}
    names = list(splits)
    for idx, left in enumerate(names):
        for right in names[idx + 1 :]:
            ent_ov = entity_sets[left] & entity_sets[right]
            tpl_ov = template_sets[left] & template_sets[right]
            txt_ov = text_sets[left] & text_sets[right]
            key = f"{left}__{right}"
            results[key] = {
                "entity_overlap_count": len(ent_ov),
                "template_overlap_count": len(tpl_ov),
                "text_overlap_count": len(txt_ov),
                "isolation_pass": not (ent_ov or tpl_ov or txt_ov),
            }
            if ent_ov or tpl_ov or txt_ov:
                raise ValueError(f"Split isolation failed for {key}")
    return results


def write_jsonl(path: Path, examples: list[dict[str, Any]]) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        for example in examples:
            handle.write(json.dumps(example, ensure_ascii=False, sort_keys=True))
            handle.write("\n")


def generate_dataset(
    output_dir: Path,
    *,
    seed: int = DEFAULT_SEED,
    counts: dict[str, int] | None = None,
    difficulty: str = "extreme",
    overwrite: bool = False,
) -> dict[str, Any]:
    if difficulty not in DIFFICULTY_PROFILES:
        raise ValueError(f"Unsupported difficulty {difficulty!r}; choose from {tuple(DIFFICULTY_PROFILES)}")
    resolved_counts = counts or dict(DEFAULT_COUNTS)
    if seed < 0 or any(resolved_counts.get(s, 0) <= 0 for s in SPLITS):
        raise ValueError("seed must be >= 0 and all split counts must be positive")

    if output_dir.exists():
        if not overwrite:
            raise FileExistsError(f"Output directory already exists: {output_dir}")
        for split in SPLITS:
            p = output_dir / f"{split}.jsonl"
            if p.exists():
                p.unlink()
        mp = output_dir / "manifest.json"
        if mp.exists():
            mp.unlink()

    seed_offsets = {"train": 0, "validation": 100_000, "unseen": 200_000, "ood": 300_000}
    splits: dict[str, list[dict[str, Any]]] = {}
    for split in SPLITS:
        splits[split] = generate_split(
            split,
            resolved_counts[split],
            seed + seed_offsets[split],
            difficulty=difficulty,
        )

    isolation = check_split_isolation(splits)

    output_dir.mkdir(parents=True, exist_ok=True)
    output_files: dict[str, Path] = {}
    split_records: dict[str, Any] = {}
    file_records: dict[str, Any] = {}

    for split in SPLITS:
        path = output_dir / f"{split}.jsonl"
        write_jsonl(path, splits[split])
        output_files[split] = path
        digest = sha256_file(path)
        count = len(splits[split])
        size_bytes = path.stat().st_size
        entry = {
            "path": path.name,
            "file": path.name,
            "example_count": count,
            "count": count,
            "documents": count,
            "sha256": digest,
            "bytes": size_bytes,
        }
        split_records[split] = entry
        file_records[path.name] = entry

    content_sha256 = hashlib.sha256(
        "".join(split_records[s]["sha256"] for s in SPLITS).encode("utf-8")
    ).hexdigest()

    max_bytes = max(
        len(f"{ex['input']}\n{ex['target']}".encode("utf-8"))
        for exs in splits.values()
        for ex in exs
    )

    manifest = {
        "schema": MANIFEST_SCHEMA,
        "schema_version": EXAMPLE_SCHEMA_VERSION,
        "version": DATASET_VERSION,
        "project": "ZYRQUEN Ω∞",
        "dataset": DATASET_NAME,
        "difficulty": difficulty,
        "generator": "gen_nagi_v11.py",
        "generator_version": GENERATOR_VERSION,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "total_examples": sum(len(v) for v in splits.values()),
        "max_sft_utf8_bytes": max_bytes,
        "capabilities": list(CAPABILITIES),
        "split_isolation": isolation,
        "splits": split_records,
        "files": file_records,
        "content_sha256": content_sha256,
        "sources": {
            "nagi_v11_deterministic_generator": {
                "path": "tools/gen_nagi_v11.py",
                "license": "internal-native-research",
                "sha256": sha256_file(Path(__file__).resolve()),
                "generator_version": GENERATOR_VERSION,
                "seed": seed,
                "difficulty": difficulty,
            }
        },
        "integrity": {
            "algorithm": "SHA-256",
            "content_sha256": content_sha256,
        },
    }

    manifest_path = output_dir / "manifest.json"
    with manifest_path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")

    # Verify immediately using the canonical V11 DataAdapter if importable
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))
    from apps.core.native.dataset_v11 import DataAdapter

    adapter = DataAdapter(output_dir, verify_on_init=True)
    adapter.validate_no_leakage()
    return manifest


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate the ZYRQUEN NAGI v11 4-split extreme reasoning dataset.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output directory (default: data/nagi_v11)")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument(
        "--difficulty",
        choices=tuple(DIFFICULTY_PROFILES),
        default="extreme",
        help="Reasoning depth & adversarial complexity (default: extreme)",
    )
    parser.add_argument("--train-count", type=int, default=DEFAULT_COUNTS["train"])
    parser.add_argument("--validation-count", type=int, default=DEFAULT_COUNTS["validation"])
    parser.add_argument("--unseen-count", type=int, default=DEFAULT_COUNTS["unseen"])
    parser.add_argument("--ood-count", type=int, default=DEFAULT_COUNTS["ood"])
    parser.add_argument("--overwrite", action="store_true", help="Allow overwriting an existing output directory")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    counts = {
        "train": args.train_count,
        "validation": args.validation_count,
        "unseen": args.unseen_count,
        "ood": args.ood_count,
    }
    output_dir = args.output.expanduser().resolve()
    try:
        manifest = generate_dataset(
            output_dir,
            seed=args.seed,
            counts=counts,
            difficulty=args.difficulty,
            overwrite=args.overwrite,
        )
    except FileExistsError as exc:
        print(f"BLOCKED: {exc}. Pass --overwrite to replace existing dataset.", file=sys.stderr)
        return 3
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(f"NAGI v11 ({manifest['difficulty'].upper()}) DATASET GENERATION COMPLETED")
    print(f"Output          : {output_dir}")
    print(f"Total examples  : {manifest['total_examples']}")
    print(f"Max SFT bytes   : {manifest['max_sft_utf8_bytes']}")
    print(f"Content SHA-256 : {manifest['content_sha256']}")
    for split, record in manifest["splits"].items():
        print(f"  {split:10s}    : {record['example_count']} examples | sha256={record['sha256']}")
    print("V11 DataAdapter leakage audit: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
