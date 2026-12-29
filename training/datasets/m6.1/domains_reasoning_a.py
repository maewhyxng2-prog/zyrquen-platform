"""M6.1 Domains 1-4 (48 genuinely distinct tasks: 12 per domain).

1. general_reasoning (kind=reasoning)
2. logical_math_reasoning (kind=reasoning)
3. knowledge_comprehension (kind=factual_knowledge)
4. research_synthesis (kind=reasoning)

Every task includes expected_answer, evaluation_criteria, source_id, difficulty,
and a unique verifier_id + verifier_params executed independently by curate_m61.py.
"""
from __future__ import annotations

from typing import Any

# Domain 1: General Reasoning (12 distinct reasoning mechanisms)
GENERAL_REASONING_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m61_gr_01_syllogism_validity",
        "group_id": "m61_gr_01",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Evaluate the logical validity of the syllogism:\n"
            "Premise 1: All reproducible builds are deterministic.\n"
            "Premise 2: Some containerized jobs are NOT deterministic.\n"
            "Conclusion: Therefore, some containerized jobs are NOT reproducible builds.\n"
            "Answer with JSON containing keys: valid (bool), counterexample_exists (bool), rule (string)."
        ),
        "expected_answer": {"valid": True, "counterexample_exists": False, "rule": "modus_tollens_existential"},
        "evaluation_criteria": "Must conclude valid=true via existential instantiation + contrapositive (AIO-2 / Baroco).",
        "verifier": "exact_json_fields",
        "verifier_params": {"check_fn": "gr_syllogism_baroco"},
        "target": '{"counterexample_exists": false, "rule": "modus_tollens_existential", "valid": true}',
        "tags": ["reasoning", "syllogism", "contrapositive"],
    },
    {
        "task_id": "m61_gr_02_undistributed_middle",
        "group_id": "m61_gr_02",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Decide whether this argument is deductively valid:\n"
            "Premise 1: Every encrypted archive passes integrity checksum.\n"
            "Premise 2: Backup B passes integrity checksum.\n"
            "Conclusion: Therefore, Backup B is an encrypted archive.\n"
            "Return JSON: valid (bool), fallacy (string), minimal_counterexample (list of sets/labels)."
        ),
        "expected_answer": {"valid": False, "fallacy": "affirming_the_consequent", "counterexample_valid": True},
        "evaluation_criteria": "Must reject validity and identify affirming the consequent / undistributed middle with a concrete counterexample (plaintext archive with valid SHA-256).",
        "verifier": "gr_fallacy_check",
        "verifier_params": {"expected_valid": False, "expected_fallacy": "affirming_the_consequent"},
        "target": '{"counterexample": "Backup B is unencrypted plaintext whose SHA-256 checksum matches its manifest.", "fallacy": "affirming_the_consequent", "valid": false}',
        "tags": ["reasoning", "fallacy", "counterexample"],
    },
    {
        "task_id": "m61_gr_03_knights_knaves_three",
        "group_id": "m61_gr_03",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Three agents A, B, C are each either a Truth-Teller (T, always true) or a Liar (F, always false).\n"
            "A says: 'B and C are both Liars.'\n"
            "B says: 'A is a Truth-Teller or C is a Truth-Teller.'\n"
            "C says: 'Exactly one of A, B is a Truth-Teller.'\n"
            "Find the unique valid assignment of (A, B, C) as JSON booleans (true=T, false=F)."
        ),
        "expected_answer": {"A": False, "B": True, "C": True},
        "evaluation_criteria": "Unique solution verified by exhaustive 8-state truth-table check over all three statements.",
        "verifier": "gr_truth_tellers",
        "verifier_params": {},
        "target": '{"A": false, "B": true, "C": true}',
        "tags": ["reasoning", "constraint_puzzle", "truth_table"],
    },
    {
        "task_id": "m61_gr_04_simpsons_paradox",
        "group_id": "m61_gr_04",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Two deployment strategies (Alpha vs Beta) are compared across Easy and Hard traffic cohorts:\n"
            "- Easy: Alpha succeeds 90/100 (90%), Beta succeeds 19/20 (95%)\n"
            "- Hard: Alpha succeeds 12/20 (60%), Beta succeeds 65/100 (65%)\n"
            "Compute overall success rates for Alpha and Beta, identify which strategy wins within each cohort, "
            "which wins overall, and name the statistical phenomenon."
        ),
        "expected_answer": {
            "alpha_overall": 0.85,
            "beta_overall": 0.70,
            "cohort_winner": "Beta",
            "overall_winner": "Alpha",
            "phenomenon": "simpsons_paradox",
        },
        "evaluation_criteria": "Exact cohort/aggregate arithmetic proving reversal caused by cohort weighting imbalance (confounder).",
        "verifier": "gr_simpsons_paradox",
        "verifier_params": {},
        "target": '{"alpha_overall": 0.85, "beta_overall": 0.7, "cohort_winner": "Beta", "overall_winner": "Alpha", "phenomenon": "simpsons_paradox"}',
        "tags": ["reasoning", "statistics", "causal_inference"],
    },
    {
        "task_id": "m61_gr_05_wason_selection",
        "group_id": "m61_gr_05",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Rule: 'If a release artifact is marked PROD on one side, its other side must show SIGNED.'\n"
            "Four cards show: [PROD], [STAGING], [SIGNED], [UNSIGNED].\n"
            "Which minimal set of cards must be flipped to strictly falsify-check the rule? Return sorted JSON list."
        ),
        "expected_answer": ["PROD", "UNSIGNED"],
        "evaluation_criteria": "Must flip P (PROD) and not-Q (UNSIGNED) only; flipping SIGNED or STAGING cannot falsify P -> Q.",
        "verifier": "gr_wason",
        "verifier_params": {},
        "target": '["PROD", "UNSIGNED"]',
        "tags": ["reasoning", "logic", "falsification"],
    },
    {
        "task_id": "m61_gr_06_survivorship_bias",
        "group_id": "m61_gr_06",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "A team inspects only 40 services that stayed online for 12 months without outage and observes "
            "that 38 used caching; they conclude 'caching guarantees uptime' and skip inspecting 30 retired/failed services "
            "(of which 27 also used caching). Compute the actual caching-vs-no-caching survival rate and identify the bias."
        ),
        "expected_answer": {
            "bias": "survivorship_bias",
            "survival_with_cache": round(38 / 65, 6),
            "survival_without_cache": round(2 / 5, 6),
            "guarantee_supported": False,
        },
        "evaluation_criteria": "Must incorporate unobserved/failed denominators (65 cached, 5 uncached) and reject causal certainty.",
        "verifier": "gr_survivorship",
        "verifier_params": {},
        "target": '{"bias": "survivorship_bias", "guarantee_supported": false, "survival_with_cache": 0.584615, "survival_without_cache": 0.4}',
        "tags": ["reasoning", "bias", "evidence_evaluation"],
    },
    {
        "task_id": "m61_gr_07_base_rate_neglect",
        "group_id": "m61_gr_07",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Only 1% of incoming builds contain a subtle race condition. An automated scanner detects true races "
            "with 90% sensitivity and triggers false positives on 5% of clean builds. "
            "Given an alert fired, what is the probability the build actually has a race condition? "
            "Round to 6 decimals as JSON {'posterior': float, 'trap': 'base_rate_neglect'}."
        ),
        "expected_answer": {"posterior": 0.153846, "trap": "base_rate_neglect"},
        "evaluation_criteria": "Exact Bayes calculation (0.009 / (0.009 + 0.0495) = 9/58.5 ≈ 0.153846).",
        "verifier": "gr_base_rate",
        "verifier_params": {},
        "target": '{"posterior": 0.153846, "trap": "base_rate_neglect"}',
        "tags": ["reasoning", "probability", "base_rate"],
    },
    {
        "task_id": "m61_gr_08_transitive_ranking",
        "group_id": "m61_gr_08",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "tool_use_planning",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Five services (M, N, P, Q, R) have strictly distinct latencies (lowest to highest):\n"
            "1. N is slower than M.\n"
            "2. P is faster than Q.\n"
            "3. R is slower than N but faster than P.\n"
            "Determine the unique ordering from fastest to slowest as a JSON array."
        ),
        "expected_answer": ["M", "N", "R", "P", "Q"],
        "evaluation_criteria": "Exact unique total order satisfying all inequality constraints.",
        "verifier": "gr_transitive_order",
        "verifier_params": {},
        "target": '["M", "N", "R", "P", "Q"]',
        "tags": ["reasoning", "ordering", "constraints"],
    },
    {
        "task_id": "m61_gr_09_pigeonhole_guarantee",
        "group_id": "m61_gr_09",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Logs are routed to 7 distinct shards. How many log events must arrive at minimum to guarantee "
            "that at least one shard receives at least 4 events? Return JSON {'minimum_events': int, 'principle': str}."
        ),
        "expected_answer": {"minimum_events": 22, "principle": "pigeonhole_principle"},
        "evaluation_criteria": "Generalized pigeonhole: 7*(4-1)+1 = 22.",
        "verifier": "gr_pigeonhole",
        "verifier_params": {"buckets": 7, "target_per_bucket": 4},
        "target": '{"minimum_events": 22, "principle": "pigeonhole_principle"}',
        "tags": ["reasoning", "combinatorics", "pigeonhole"],
    },
    {
        "task_id": "m61_gr_10_monty_hall_generalized",
        "group_id": "m61_gr_10",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "In a 4-door Monty Hall game (1 prize, 3 goats), the contestant picks Door 1. "
            "The host (who knows the prize location) opens 1 goat door among the other 3 doors. "
            "Compute the exact win probability if staying vs switching to one of the 2 remaining unopened doors "
            "as simplified fraction strings {'stay': 'a/b', 'switch': 'c/d', 'best_action': 'switch'}."
        ),
        "expected_answer": {"stay": "1/4", "switch": "3/8", "best_action": "switch"},
        "evaluation_criteria": "Exact conditional probabilities verified via exact enumeration: stay=1/4, switch=(3/4)/2=3/8.",
        "verifier": "gr_monty_hall_4",
        "verifier_params": {},
        "target": '{"best_action": "switch", "stay": "1/4", "switch": "3/8"}',
        "tags": ["reasoning", "probability", "conditional"],
    },
    {
        "task_id": "m61_gr_11_counterfactual_bottleneck",
        "group_id": "m61_gr_11",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "A request hits parallel branches B1 (40 ms) and B2 (120 ms), then waits for BOTH before serial step S (30 ms). "
            "If we optimize B1 from 40 ms to 10 ms, what is the counterfactual total latency? "
            "If instead we optimize B2 from 120 ms to 60 ms, what is the total latency? "
            "Return JSON {'baseline_ms': int, 'after_b1_opt_ms': int, 'after_b2_opt_ms': int, 'effective_target': str}."
        ),
        "expected_answer": {"baseline_ms": 150, "after_b1_opt_ms": 150, "after_b2_opt_ms": 90, "effective_target": "B2"},
        "evaluation_criteria": "Must evaluate max(B1,B2)+S showing zero gain from optimizing non-critical branch B1.",
        "verifier": "gr_counterfactual_dag",
        "verifier_params": {},
        "target": '{"after_b1_opt_ms": 150, "after_b2_opt_ms": 90, "baseline_ms": 150, "effective_target": "B2"}',
        "tags": ["reasoning", "counterfactual", "critical_path"],
    },
    {
        "task_id": "m61_gr_12_thai_causal_correlation",
        "group_id": "m61_gr_12",
        "domain": "general_reasoning",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "สถิติพบว่าวันที่เปิดเครื่องทำความเย็นในศูนย์ข้อมูลสูงขึ้น มักตรงกับวันที่ทราฟฟิกเว็บพุ่งสูงและมี latency เพิ่มขึ้น "
            "จึงมีผู้เสนอให้ปิดเครื่องทำความเย็นเพื่อลด latency ข้อสรุปนี้ผิดพลาดอย่างไร? "
            "ตอบเป็น JSON: {'valid_causal_claim': bool, 'hidden_confounder': str, 'error_type': str}"
        ),
        "expected_answer": {
            "valid_causal_claim": False,
            "hidden_confounder": "high_compute_load_and_traffic",
            "error_type": "spurious_correlation_confounding",
        },
        "evaluation_criteria": "Thai-language causal reasoning distinguishing common-cause confounder (compute load) from direct intervention.",
        "verifier": "gr_thai_confounder",
        "verifier_params": {},
        "target": '{"error_type": "spurious_correlation_confounding", "hidden_confounder": "high_compute_load_and_traffic", "valid_causal_claim": false}',
        "tags": ["reasoning", "thai", "causal_inference"],
    },
]

# Domain 2: Logical & Mathematical Reasoning (12 distinct mathematical areas)
LOGICAL_MATH_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m61_lm_01_demorgan_tautology",
        "group_id": "m61_lm_01",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Classify the Boolean formula `((not (P and Q)) <-> ((not P) or (not Q)))` over all 4 truth assignments "
            "of (P, Q). Return JSON {'classification': 'tautology'|'contradiction'|'contingency', 'true_count': int}."
        ),
        "expected_answer": {"classification": "tautology", "true_count": 4},
        "evaluation_criteria": "Verified by exhaustive truth table over {False, True}^2.",
        "verifier": "lm_bool_demorgan",
        "verifier_params": {},
        "target": '{"classification": "tautology", "true_count": 4}',
        "tags": ["logic", "boolean", "de_morgan"],
    },
    {
        "task_id": "m61_lm_02_crt_smallest_positive",
        "group_id": "m61_lm_02",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Find the smallest positive integer x satisfying:\n"
            "x ≡ 2 (mod 3), x ≡ 3 (mod 5), x ≡ 2 (mod 7).\n"
            "Also give the period modulus M. Return JSON {'x': int, 'modulus': int}."
        ),
        "expected_answer": {"x": 23, "modulus": 105},
        "evaluation_criteria": "Exact Chinese Remainder Theorem solution checked against all three congruences.",
        "verifier": "lm_crt",
        "verifier_params": {"remainders": [2, 3, 2], "moduli": [3, 5, 7]},
        "target": '{"modulus": 105, "x": 23}',
        "tags": ["math", "number_theory", "crt"],
    },
    {
        "task_id": "m61_lm_03_derangements_d5",
        "group_id": "m61_lm_03",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "In how many ways can 5 distinct tasks be assigned to 5 distinct workers so that NO worker receives "
            "their own original task (derangement !5)? Return JSON {'derangements': int, 'total_permutations': int}."
        ),
        "expected_answer": {"derangements": 44, "total_permutations": 120},
        "evaluation_criteria": "Exact derangement count verified by brute-force permutation enumeration.",
        "verifier": "lm_derangements",
        "verifier_params": {"n": 5},
        "target": '{"derangements": 44, "total_permutations": 120}',
        "tags": ["math", "combinatorics", "derangements"],
    },
    {
        "task_id": "m61_lm_04_inclusion_exclusion",
        "group_id": "m61_lm_04",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Among integers 1..120 inclusive, how many are divisible by at least one of 2, 3, or 5? "
            "Return JSON {'count_divisible': int, 'count_coprime_to_30': int}."
        ),
        "expected_answer": {"count_divisible": 88, "count_coprime_to_30": 32},
        "evaluation_criteria": "Exact inclusion-exclusion checked by iterating 1..120.",
        "verifier": "lm_inc_exc",
        "verifier_params": {"upper": 120, "divs": [2, 3, 5]},
        "target": '{"count_coprime_to_30": 32, "count_divisible": 88}',
        "tags": ["math", "set_theory", "inclusion_exclusion"],
    },
    {
        "task_id": "m61_lm_05_dijkstra_shortest_path",
        "group_id": "m61_lm_05",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "tool_use_planning",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Find the shortest directed path distance and node sequence from S to T:\n"
            "Edges: S->A(4), S->B(2), B->A(1), B->C(5), A->C(2), A->D(6), C->T(3), D->T(1).\n"
            "Return JSON {'distance': int, 'path': [str,...]}."
        ),
        "expected_answer": {"distance": 8, "path": ["S", "B", "A", "C", "T"]},
        "evaluation_criteria": "Exact Dijkstra shortest path verified in Python.",
        "verifier": "lm_dijkstra",
        "verifier_params": {},
        "target": '{"distance": 8, "path": ["S", "B", "A", "C", "T"]}',
        "tags": ["math", "graph", "shortest_path"],
    },
    {
        "task_id": "m61_lm_06_kruskal_mst_weight",
        "group_id": "m61_lm_06",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "tool_use_planning",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Compute the Minimum Spanning Tree total weight for undirected graph with vertices {A,B,C,D,E} and edges:\n"
            "A-B(3), A-C(1), B-C(2), B-D(4), C-D(5), C-E(6), D-E(2).\n"
            "Return JSON {'mst_weight': int, 'edge_count': int}."
        ),
        "expected_answer": {"mst_weight": 9, "edge_count": 4},
        "evaluation_criteria": "Exact Kruskal/Union-Find MST total weight = 1+2+2+4 = 9 across 4 edges.",
        "verifier": "lm_mst",
        "verifier_params": {},
        "target": '{"edge_count": 4, "mst_weight": 9}',
        "tags": ["math", "graph", "mst"],
    },
    {
        "task_id": "m61_lm_07_matrix_determinant_inverse",
        "group_id": "m61_lm_07",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Compute the determinant and trace of 3x3 matrix M = [[2, 1, 0], [1, 3, 1], [0, 1, 2]], "
            "and state whether M is invertible. Return JSON {'determinant': int, 'trace': int, 'invertible': bool}."
        ),
        "expected_answer": {"determinant": 8, "trace": 7, "invertible": True},
        "evaluation_criteria": "Exact cofactor expansion: 2*(6-1) - 1*(2-0) = 10 - 2 = 8; trace = 2+3+2 = 7.",
        "verifier": "lm_det_3x3",
        "verifier_params": {"matrix": [[2, 1, 0], [1, 3, 1], [0, 1, 2]]},
        "target": '{"determinant": 8, "invertible": true, "trace": 7}',
        "tags": ["math", "linear_algebra", "determinant"],
    },
    {
        "task_id": "m61_lm_08_modular_exponentiation",
        "group_id": "m61_lm_08",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Compute 7^125 mod 13 using Fermat's Little Theorem (13 is prime). "
            "Return JSON {'value': int, 'reduced_exponent': int}."
        ),
        "expected_answer": {"value": 11, "reduced_exponent": 5},
        "evaluation_criteria": "125 mod 12 = 5; 7^5 mod 13 = 11 verified via pow(7, 125, 13).",
        "verifier": "lm_modexp",
        "verifier_params": {"base": 7, "exp": 125, "mod": 13},
        "target": '{"reduced_exponent": 5, "value": 11}',
        "tags": ["math", "modular_arithmetic", "fermat"],
    },
    {
        "task_id": "m61_lm_09_expected_value_variance",
        "group_id": "m61_lm_09",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "A discrete random variable X takes values {-2, 1, 4} with probabilities {1/4, 1/2, 1/4}. "
            "Compute exact expected value E[X] and variance Var(X) as exact numbers/fractions. "
            "Return JSON {'expected': str, 'variance': str}."
        ),
        "expected_answer": {"expected": "1", "variance": "9/2"},
        "evaluation_criteria": "Exact Fraction arithmetic: E[X] = -1/2 + 1/2 + 1 = 1; Var(X) = 9/4 + 0 + 9/4 = 9/2.",
        "verifier": "lm_ev_var",
        "verifier_params": {},
        "target": '{"expected": "1", "variance": "9/2"}',
        "tags": ["math", "probability", "variance"],
    },
    {
        "task_id": "m61_lm_10_stars_and_bars",
        "group_id": "m61_lm_10",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "How many non-negative integer solutions exist to a + b + c + d = 10 where a >= 2? "
            "Return JSON {'solutions': int, 'effective_sum': int}."
        ),
        "expected_answer": {"solutions": 165, "effective_sum": 8},
        "evaluation_criteria": "Substitute a'=a-2>=0 -> C(8+4-1, 4-1) = C(11,3) = 165; verified by exact nested loop.",
        "verifier": "lm_stars_bars",
        "verifier_params": {},
        "target": '{"effective_sum": 8, "solutions": 165}',
        "tags": ["math", "combinatorics", "stars_and_bars"],
    },
    {
        "task_id": "m61_lm_11_linear_system_3x3",
        "group_id": "m61_lm_11",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Solve the linear system:\n"
            "x + y + z = 6\n"
            "2x - y + z = 3\n"
            "x + 2y - z = 2\n"
            "Return JSON {'x': int, 'y': int, 'z': int}."
        ),
        "expected_answer": {"x": 1, "y": 2, "z": 3},
        "evaluation_criteria": "Plug-in verification across all three equations.",
        "verifier": "lm_linear_3x3",
        "verifier_params": {},
        "target": '{"x": 1, "y": 2, "z": 3}',
        "tags": ["math", "algebra", "linear_system"],
    },
    {
        "task_id": "m61_lm_12_euler_totient",
        "group_id": "m61_lm_12",
        "domain": "logical_math_reasoning",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Compute Euler's totient phi(360) and list the distinct prime factors of 360 in ascending order. "
            "Return JSON {'phi': int, 'prime_factors': [int,...]}."
        ),
        "expected_answer": {"phi": 96, "prime_factors": [2, 3, 5]},
        "evaluation_criteria": "Exact GCD count over 1..360 equals 360*(1/2)*(2/3)*(4/5) = 96.",
        "verifier": "lm_totient",
        "verifier_params": {"n": 360},
        "target": '{"phi": 96, "prime_factors": [2, 3, 5]}',
        "tags": ["math", "number_theory", "totient"],
    },
]

# Domain 3: Knowledge Comprehension (12 distinct factual_knowledge tasks grounded in verified open sources)
KNOWLEDGE_COMPREHENSION_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m61_kc_01_si_defining_constants",
        "group_id": "m61_kc_01",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "NIST_CODATA_2022",
        "problem": (
            "According to NIST CODATA 2022 / SI 2019 revision, state the exact defining values of: "
            "speed of light c (m/s), elementary charge e (C), and Avogadro constant N_A (mol^-1). "
            "Return JSON with keys 'c_m_per_s', 'e_coulomb', 'na_per_mol' (scientific strings for e and N_A)."
        ),
        "expected_answer": {"c_m_per_s": 299792458, "e_coulomb": "1.602176634e-19", "na_per_mol": "6.02214076e23"},
        "evaluation_criteria": "Exact match to NIST CODATA 2022 zero-uncertainty SI defining constants.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"c_m_per_s": 299792458, "e_coulomb": "1.602176634e-19", "na_per_mol": "6.02214076e23"}},
        "target": '{"c_m_per_s": 299792458, "e_coulomb": "1.602176634e-19", "na_per_mol": "6.02214076e23"}',
        "tags": ["factual", "physics", "nist_codata_2022"],
    },
    {
        "task_id": "m61_kc_02_si_uncertainty_mu0",
        "group_id": "m61_kc_02",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "NIST_CODATA_2022",
        "problem": (
            "After the 2019 SI redefinition (retained in CODATA 2022), is the vacuum magnetic permeability mu_0 "
            "still an exact defining constant equal to 4*pi*1e-7? Return JSON {'mu0_exact': bool, 'has_experimental_uncertainty': bool}."
        ),
        "expected_answer": {"mu0_exact": False, "has_experimental_uncertainty": True},
        "evaluation_criteria": "Must state mu_0 is no longer exact and now carries measured uncertainty.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"mu0_exact": False, "has_experimental_uncertainty": True}},
        "target": '{"has_experimental_uncertainty": true, "mu0_exact": false}',
        "tags": ["factual", "physics", "si_redefinition"],
    },
    {
        "task_id": "m61_kc_03_rfc9110_safe_idempotent",
        "group_id": "m61_kc_03",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "IETF_RFC_9110",
        "problem": (
            "Per RFC 9110 Section 9.2, classify GET, PUT, DELETE, and POST by (safe, idempotent). "
            "Return JSON mapping each method to {'safe': bool, 'idempotent': bool}."
        ),
        "expected_answer": {
            "GET": {"safe": True, "idempotent": True},
            "PUT": {"safe": False, "idempotent": True},
            "DELETE": {"safe": False, "idempotent": True},
            "POST": {"safe": False, "idempotent": False},
        },
        "evaluation_criteria": "Exact match to RFC 9110 Section 9.2 method property matrix.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "GET": {"safe": True, "idempotent": True},
                "PUT": {"safe": False, "idempotent": True},
                "DELETE": {"safe": False, "idempotent": True},
                "POST": {"safe": False, "idempotent": False},
            }
        },
        "target": '{"DELETE": {"idempotent": true, "safe": false}, "GET": {"idempotent": true, "safe": true}, "POST": {"idempotent": false, "safe": false}, "PUT": {"idempotent": true, "safe": false}}',
        "tags": ["factual", "http", "rfc_9110"],
    },
    {
        "task_id": "m61_kc_04_rfc9110_redirects_307_308",
        "group_id": "m61_kc_04",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "IETF_RFC_9110",
        "problem": (
            "Which HTTP status codes from RFC 9110 perform temporary and permanent redirects while STRICTLY "
            "forbidding changing the request method (e.g., keeping POST as POST)? "
            "Return JSON {'temporary_preserve_method': int, 'permanent_preserve_method': int, 'rate_limited': int}."
        ),
        "expected_answer": {"temporary_preserve_method": 307, "permanent_preserve_method": 308, "rate_limited": 429},
        "evaluation_criteria": "Exact RFC 9110 status codes 307, 308, and 429.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"temporary_preserve_method": 307, "permanent_preserve_method": 308, "rate_limited": 429}},
        "target": '{"permanent_preserve_method": 308, "rate_limited": 429, "temporary_preserve_method": 307}',
        "tags": ["factual", "http", "status_codes"],
    },
    {
        "task_id": "m61_kc_05_rfc8259_json_constraints",
        "group_id": "m61_kc_05",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "IETF_RFC_8259",
        "problem": (
            "Under RFC 8259 (JSON STD 90), answer these factual compliance questions as JSON: "
            "'leading_zero_number_valid' (e.g. 012), 'network_encoding' (str), 'generator_must_omit_bom' (bool), "
            "'ieee754_max_safe_int' (int)."
        ),
        "expected_answer": {
            "leading_zero_number_valid": False,
            "network_encoding": "UTF-8",
            "generator_must_omit_bom": True,
            "ieee754_max_safe_int": 9007199254740991,
        },
        "evaluation_criteria": "Exact RFC 8259 grammar, UTF-8/BOM rule, and 2^53 - 1 safe integer bound.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "leading_zero_number_valid": False,
                "network_encoding": "UTF-8",
                "generator_must_omit_bom": True,
                "ieee754_max_safe_int": 9007199254740991,
            }
        },
        "target": '{"generator_must_omit_bom": true, "ieee754_max_safe_int": 9007199254740991, "leading_zero_number_valid": false, "network_encoding": "UTF-8"}',
        "tags": ["factual", "json", "rfc_8259"],
    },
    {
        "task_id": "m61_kc_06_rfc3339_negative_zero_leap",
        "group_id": "m61_kc_06",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "IETF_RFC_3339",
        "problem": (
            "Per RFC 3339, what does numeric offset '-00:00' specifically mean compared to 'Z' or '+00:00', "
            "and what maximum value is allowed in time-second for a positive leap second? "
            "Return JSON {'minus_zero_local_offset_known': bool, 'max_leap_second': int, 'leap_months': [int, int]}."
        ),
        "expected_answer": {"minus_zero_local_offset_known": False, "max_leap_second": 60, "leap_months": [6, 12]},
        "evaluation_criteria": "Exact RFC 3339 semantics: -00:00 means local offset unknown; second=60 on June 30 or Dec 31.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"minus_zero_local_offset_known": False, "max_leap_second": 60, "leap_months": [6, 12]}},
        "target": '{"leap_months": [6, 12], "max_leap_second": 60, "minus_zero_local_offset_known": false}',
        "tags": ["factual", "timestamps", "rfc_3339"],
    },
    {
        "task_id": "m61_kc_07_rfc7519_jwt_claims",
        "group_id": "m61_kc_07",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "IETF_RFC_7519",
        "problem": (
            "Per RFC 7519 core specification, are the 7 registered JWT claims (iss, sub, aud, exp, nbf, iat, jti) "
            "mandatory or optional at the protocol level, and which claim prevents replay when tracked by validators? "
            "Return JSON {'core_claims_optional': bool, 'replay_tracking_claim': str, 'aud_accepts_array': bool}."
        ),
        "expected_answer": {"core_claims_optional": True, "replay_tracking_claim": "jti", "aud_accepts_array": True},
        "evaluation_criteria": "RFC 7519 Section 4.1: all 7 optional in core spec; jti identifies unique token; aud is StringOrURI or array.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"core_claims_optional": True, "replay_tracking_claim": "jti", "aud_accepts_array": True}},
        "target": '{"aud_accepts_array": true, "core_claims_optional": true, "replay_tracking_claim": "jti"}',
        "tags": ["factual", "jwt", "rfc_7519"],
    },
    {
        "task_id": "m61_kc_08_rfc7636_pkce_lengths",
        "group_id": "m61_kc_08",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "IETF_RFC_7636",
        "problem": (
            "Per RFC 7636 (PKCE), give the minimum and maximum length of code_verifier, the fixed length of an "
            "unpadded Base64url-encoded S256 code_challenge, and whether '=' padding is permitted. "
            "Return JSON {'verifier_min': int, 'verifier_max': int, 's256_challenge_len': int, 'padding_allowed': bool}."
        ),
        "expected_answer": {"verifier_min": 43, "verifier_max": 128, "s256_challenge_len": 43, "padding_allowed": False},
        "evaluation_criteria": "Exact RFC 7636 bounds verified also against SHA-256 byte length math ceil(32/3)*4=43.",
        "verifier": "kc_pkce_spec",
        "verifier_params": {},
        "target": '{"padding_allowed": false, "s256_challenge_len": 43, "verifier_max": 128, "verifier_min": 43}',
        "tags": ["factual", "oauth", "rfc_7636"],
    },
    {
        "task_id": "m61_kc_09_iupac_interval_elements",
        "group_id": "m61_kc_09",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "IUPAC_CIAAW_ATOMIC_WEIGHTS",
        "problem": (
            "Which elements among {H, C, Na, Fe, Cl} have IUPAC CIAAW standard atomic weights expressed as "
            "an interval (due to natural isotopic variation) rather than a single value with uncertainty? "
            "Return JSON {'interval_elements': sorted list, 'single_value_elements': sorted list}."
        ),
        "expected_answer": {"interval_elements": ["C", "Cl", "H"], "single_value_elements": ["Fe", "Na"]},
        "evaluation_criteria": "Exact match to IUPAC CIAAW classifications for H, C, Cl (interval) vs Na, Fe (single value).",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"interval_elements": ["C", "Cl", "H"], "single_value_elements": ["Fe", "Na"]}},
        "target": '{"interval_elements": ["C", "Cl", "H"], "single_value_elements": ["Fe", "Na"]}',
        "tags": ["factual", "chemistry", "iupac"],
    },
    {
        "task_id": "m61_kc_10_earth_standard_constants",
        "group_id": "m61_kc_10",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "WIKIPEDIA_OPEN_SCIENCE",
        "problem": (
            "Give the standard reference values: 1 standard atmosphere in Pa, standard gravity g0 in m/s^2, "
            "mean Earth radius in km, and approximate speed of sound in dry air at 20 C in m/s. "
            "Return JSON {'atm_pa': int, 'g0_m_s2': float, 'earth_radius_km': int, 'sound_20c_m_s': int}."
        ),
        "expected_answer": {"atm_pa": 101325, "g0_m_s2": 9.80665, "earth_radius_km": 6371, "sound_20c_m_s": 343},
        "evaluation_criteria": "Exact reference constants from standard atmosphere & CC-BY-SA reference tables.",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"atm_pa": 101325, "g0_m_s2": 9.80665, "earth_radius_km": 6371, "sound_20c_m_s": 343}},
        "target": '{"atm_pa": 101325, "earth_radius_km": 6371, "g0_m_s2": 9.80665, "sound_20c_m_s": 343}',
        "tags": ["factual", "earth_science", "constants"],
    },
    {
        "task_id": "m61_kc_11_nist_800_207_components",
        "group_id": "m61_kc_11",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "NIST_SP_800_207",
        "problem": (
            "In NIST SP 800-207 Zero Trust Architecture, map each responsibility to its exact logical component "
            "(PE, PA, or PEP): 'terminates_data_plane_connection', 'runs_trust_algorithm_decision', "
            "'generates_session_credentials_and_commands_pep'. Return JSON."
        ),
        "expected_answer": {
            "terminates_data_plane_connection": "PEP",
            "runs_trust_algorithm_decision": "PE",
            "generates_session_credentials_and_commands_pep": "PA",
        },
        "evaluation_criteria": "Exact mapping per NIST SP 800-207 Section 3.1.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "terminates_data_plane_connection": "PEP",
                "runs_trust_algorithm_decision": "PE",
                "generates_session_credentials_and_commands_pep": "PA",
            }
        },
        "target": '{"generates_session_credentials_and_commands_pep": "PA", "runs_trust_algorithm_decision": "PE", "terminates_data_plane_connection": "PEP"}',
        "tags": ["factual", "security", "nist_800_207"],
    },
    {
        "task_id": "m61_kc_12_owasp_2021_mapping",
        "group_id": "m61_kc_12",
        "domain": "knowledge_comprehension",
        "kind": "factual_knowledge",
        "task_type": "verification_recovery",
        "difficulty": "easy",
        "source_id": "OWASP_TOP10_2021",
        "problem": (
            "Map these OWASP Top 10:2021 identifiers to short canonical snake_case names: A01, A02, A03, A05, A10. "
            "Use: broken_access_control, cryptographic_failures, injection, security_misconfiguration, ssrf."
        ),
        "expected_answer": {
            "A01": "broken_access_control",
            "A02": "cryptographic_failures",
            "A03": "injection",
            "A05": "security_misconfiguration",
            "A10": "ssrf",
        },
        "evaluation_criteria": "Exact match to OWASP Top 10:2021 category IDs (CC-BY-SA-4.0).",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "A01": "broken_access_control",
                "A02": "cryptographic_failures",
                "A03": "injection",
                "A05": "security_misconfiguration",
                "A10": "ssrf",
            }
        },
        "target": '{"A01": "broken_access_control", "A02": "cryptographic_failures", "A03": "injection", "A05": "security_misconfiguration", "A10": "ssrf"}',
        "tags": ["factual", "security", "owasp_2021"],
    },
]

# Domain 4: Research & Information Synthesis (12 distinct multi-source synthesis tasks)
RESEARCH_SYNTHESIS_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m61_rs_01_retry_safety_http",
        "group_id": "m61_rs_01",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "tool_use_planning",
        "difficulty": "medium",
        "source_id": "IETF_RFC_9110",
        "problem": (
            "Synthesize RFC 9110 method idempotency with 503 Service Unavailable + Retry-After semantics: "
            "A client gets a network timeout (no response) after sending POST /payments vs PUT /profiles/42, "
            "and gets HTTP 503 with Retry-After: 30 on GET /status. "
            "Return JSON {'safe_auto_retry': sorted list of requests, 'unsafe_blind_retry': sorted list, 'respect_retry_after': bool}."
        ),
        "expected_answer": {
            "safe_auto_retry": ["GET /status", "PUT /profiles/42"],
            "unsafe_blind_retry": ["POST /payments"],
            "respect_retry_after": True,
        },
        "evaluation_criteria": "Must combine idempotency (GET/PUT safe to retry; POST needs idempotency key) with 503 Retry-After backoff.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "safe_auto_retry": ["GET /status", "PUT /profiles/42"],
                "unsafe_blind_retry": ["POST /payments"],
                "respect_retry_after": True,
            }
        },
        "target": '{"respect_retry_after": true, "safe_auto_retry": ["GET /status", "PUT /profiles/42"], "unsafe_blind_retry": ["POST /payments"]}',
        "tags": ["synthesis", "http", "reliability"],
    },
    {
        "task_id": "m61_rs_02_json_jwt_bigint_risk",
        "group_id": "m61_rs_02",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "hard",
        "source_id": "IETF_RFC_8259",
        "problem": (
            "Reconciling RFC 8259 (JSON IEEE-754 safe int range) and RFC 7519 (JWT numeric dates/IDs): "
            "A backend puts a 64-bit snowflake account ID 9007199254740993 as a JSON number inside a JWT payload "
            "and a Unix timestamp exp = 1800000000. Which field loses precision in JS JSON.parse, and what is the fix? "
            "Return JSON {'precision_loss_field': str, 'parsed_js_value': int, 'fix': str}."
        ),
        "expected_answer": {
            "precision_loss_field": "account_id",
            "parsed_js_value": 9007199254740992,
            "fix": "serialize_as_string",
        },
        "evaluation_criteria": "Exact synthesis of 2^53-1 bound showing 9007199254740993 rounds to 9007199254740992 while exp fits safely.",
        "verifier": "rs_ieee754_rounding",
        "verifier_params": {},
        "target": '{"fix": "serialize_as_string", "parsed_js_value": 9007199254740992, "precision_loss_field": "account_id"}',
        "tags": ["synthesis", "json", "jwt", "ieee754"],
    },
    {
        "task_id": "m61_rs_03_codata_derived_constants",
        "group_id": "m61_rs_03",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "NIST_CODATA_2022",
        "problem": (
            "Combine SI defining constants N_A = 6.02214076e23, k = 1.380649e-23, and e = 1.602176634e-19 "
            "to derive molar gas constant R = N_A * k and Faraday constant F = N_A * e. "
            "Are R and F exact by definition? Return JSON {'R_round4': float, 'F_round2': float, 'exact_by_definition': bool}."
        ),
        "expected_answer": {"R_round4": 8.3145, "F_round2": 96485.33, "exact_by_definition": True},
        "evaluation_criteria": "Verified by direct Python float multiplication of exact CODATA 2022 constants.",
        "verifier": "rs_codata_derived",
        "verifier_params": {},
        "target": '{"F_round2": 96485.33, "R_round4": 8.3145, "exact_by_definition": true}',
        "tags": ["synthesis", "physics", "codata"],
    },
    {
        "task_id": "m61_rs_04_rfc3339_audit_parser_risk",
        "group_id": "m61_rs_04",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "IETF_RFC_3339",
        "problem": (
            "Synthesize RFC 3339 with audit-log ingestion reliability for three timestamps:\n"
            "T1: '2026-12-31T23:59:60Z'\n"
            "T2: '2026-12-31T10:00:00-00:00'\n"
            "T3: '2026-12-31T10:00:00Z'\n"
            "Classify T1 validity under RFC 3339, whether T2 reveals sender timezone, and which is canonical UTC. Return JSON."
        ),
        "expected_answer": {
            "T1_rfc3339_valid": True,
            "T1_may_break_strict_parsers": True,
            "T2_sender_tz_known": False,
            "canonical_utc_example": "T3",
        },
        "evaluation_criteria": "Distinguishes RFC grammar validity from software parser limits and -00:00 unknown-offset semantics.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "T1_rfc3339_valid": True,
                "T1_may_break_strict_parsers": True,
                "T2_sender_tz_known": False,
                "canonical_utc_example": "T3",
            }
        },
        "target": '{"T1_may_break_strict_parsers": true, "T1_rfc3339_valid": true, "T2_sender_tz_known": false, "canonical_utc_example": "T3"}',
        "tags": ["synthesis", "rfc_3339", "audit_logging"],
    },
    {
        "task_id": "m61_rs_05_zta_owasp_a01_synthesis",
        "group_id": "m61_rs_05",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "NIST_SP_800_207",
        "problem": (
            "Cross-reference NIST SP 800-207 (Zero Trust) with OWASP Top 10:2021 A01 (Broken Access Control): "
            "An internal microservice trusts any request coming from the VPC CIDR 10.0.0.0/8 without checking "
            "per-request JWT or owner scope. Which ZTA tenet is violated and which OWASP category matches? Return JSON."
        ),
        "expected_answer": {
            "network_location_implies_trust_violated": True,
            "owasp_category": "A01:2021",
            "required_fix": "per_request_pdp_authorization_at_pep",
        },
        "evaluation_criteria": "Synthesizes Tenet 2/3/6 (no implicit network trust) with OWASP A01 Broken Access Control.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "network_location_implies_trust_violated": True,
                "owasp_category": "A01:2021",
                "required_fix": "per_request_pdp_authorization_at_pep",
            }
        },
        "target": '{"network_location_implies_trust_violated": true, "owasp_category": "A01:2021", "required_fix": "per_request_pdp_authorization_at_pep"}',
        "tags": ["synthesis", "security", "zero_trust", "owasp"],
    },
    {
        "task_id": "m61_rs_06_evidence_hierarchy_ranking",
        "group_id": "m61_rs_06",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Rank these four study designs from STRONGEST to WEAKEST causal evidence for an intervention effect:\n"
            "['anecdotal_case_report', 'observational_cohort', 'single_rct', 'systematic_review_of_rcts'].\n"
            "Return JSON {'ranked_strongest_first': [str,...]}."
        ),
        "expected_answer": {
            "ranked_strongest_first": [
                "systematic_review_of_rcts",
                "single_rct",
                "observational_cohort",
                "anecdotal_case_report",
            ]
        },
        "evaluation_criteria": "Standard evidence hierarchy ordering from meta-analysis/systematic review down to anecdotal report.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "ranked_strongest_first": [
                    "systematic_review_of_rcts",
                    "single_rct",
                    "observational_cohort",
                    "anecdotal_case_report",
                ]
            }
        },
        "target": '{"ranked_strongest_first": ["systematic_review_of_rcts", "single_rct", "observational_cohort", "anecdotal_case_report"]}',
        "tags": ["synthesis", "research_methods", "evidence_hierarchy"],
    },
    {
        "task_id": "m61_rs_07_statistical_vs_practical",
        "group_id": "m61_rs_07",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "An A/B test with n=1,000,000 per arm improves page latency from 200.0 ms to 199.7 ms (p = 0.0001). "
            "Migrating requires $180,000/yr extra infrastructure cost. Minimum meaningful improvement threshold is 10 ms. "
            "Return JSON {'statistically_significant': bool, 'practically_significant': bool, 'recommendation': str, 'improvement_ms': float}."
        ),
        "expected_answer": {
            "statistically_significant": True,
            "practically_significant": False,
            "recommendation": "do_not_migrate",
            "improvement_ms": 0.3,
        },
        "evaluation_criteria": "Separates tiny p-value driven by large sample size from practical threshold & cost.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "statistically_significant": True,
                "practically_significant": False,
                "recommendation": "do_not_migrate",
                "improvement_ms": 0.3,
            }
        },
        "target": '{"improvement_ms": 0.3, "practically_significant": false, "recommendation": "do_not_migrate", "statistically_significant": true}',
        "tags": ["synthesis", "statistics", "decision"],
    },
    {
        "task_id": "m61_rs_08_conflicting_sources_reconcile",
        "group_id": "m61_rs_08",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "hard",
        "source_id": "IETF_RFC_9110",
        "problem": (
            "Three documents describe HTTP redirects:\n"
            "- Legacy Blog (2014): 'Always use 302 for temporary API redirects; clients keep POST.'\n"
            "- RFC 9110 (2022, STD 97): '302 historically allows POST->GET rewriting; use 307 to guarantee method preservation.'\n"
            "- Client SDK Docs (2025): 'Our HTTP client converts 302 POST to GET automatically.'\n"
            "Synthesize the authoritative status code for temporary POST redirect and explain which source to drop."
        ),
        "expected_answer": {
            "chosen_status": 307,
            "authoritative_source": "RFC 9110 (2022)",
            "rejected_claim_source": "Legacy Blog (2014)",
        },
        "evaluation_criteria": "Prioritizes normative STD 97 RFC 9110 + matching SDK behavior over outdated blog claim.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "chosen_status": 307,
                "authoritative_source": "RFC 9110 (2022)",
                "rejected_claim_source": "Legacy Blog (2014)",
            }
        },
        "target": '{"authoritative_source": "RFC 9110 (2022)", "chosen_status": 307, "rejected_claim_source": "Legacy Blog (2014)"}',
        "tags": ["synthesis", "source_criticism", "http"],
    },
    {
        "task_id": "m61_rs_09_schema_compat_matrix",
        "group_id": "m61_rs_09",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "For JSON event schemas (where consumers ignore unknown fields and require all required fields):\n"
            "Change A: Add optional field 'region'.\n"
            "Change B: Remove required field 'event_id'.\n"
            "Change C: Add new required field 'tenant_id' with no default.\n"
            "Return JSON mapping 'A', 'B', 'C' to {'backward_compatible': bool, 'forward_compatible': bool}."
        ),
        "expected_answer": {
            "A": {"backward_compatible": True, "forward_compatible": True},
            "B": {"backward_compatible": False, "forward_compatible": True},
            "C": {"backward_compatible": False, "forward_compatible": True},
        },
        "evaluation_criteria": "Backward = new reader reads old data; Forward = old reader reads new data.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "A": {"backward_compatible": True, "forward_compatible": True},
                "B": {"backward_compatible": False, "forward_compatible": True},
                "C": {"backward_compatible": False, "forward_compatible": True},
            }
        },
        "target": '{"A": {"backward_compatible": true, "forward_compatible": true}, "B": {"backward_compatible": false, "forward_compatible": true}, "C": {"backward_compatible": false, "forward_compatible": true}}',
        "tags": ["synthesis", "schemas", "compatibility"],
    },
    {
        "task_id": "m61_rs_10_pkce_oauth_threat_model",
        "group_id": "m61_rs_10",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "medium",
        "source_id": "IETF_RFC_7636",
        "problem": (
            "Synthesizing OAuth public client threats with RFC 7636 PKCE: If an attacker intercepts the authorization "
            "code on a custom URI scheme redirect, why does 'S256' stop code exchange while 'plain' fails against "
            "an attacker who also saw the authorization request? Return JSON {'s256_protects_if_request_seen': bool, 'plain_protects_if_request_seen': bool, 'requires_client_secret': bool}."
        ),
        "expected_answer": {
            "s256_protects_if_request_seen": True,
            "plain_protects_if_request_seen": False,
            "requires_client_secret": False,
        },
        "evaluation_criteria": "S256 binds the code to SHA-256 preimage secret verifier without needing a static client secret.",
        "verifier": "kc_exact_dict",
        "verifier_params": {
            "expected": {
                "s256_protects_if_request_seen": True,
                "plain_protects_if_request_seen": False,
                "requires_client_secret": False,
            }
        },
        "target": '{"plain_protects_if_request_seen": false, "requires_client_secret": false, "s256_protects_if_request_seen": true}',
        "tags": ["synthesis", "oauth", "pkce", "threat_model"],
    },
    {
        "task_id": "m61_rs_11_weighted_benchmark_trap",
        "group_id": "m61_rs_11",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "test_failure_diagnosis",
        "difficulty": "hard",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "Benchmark report claims Model X has 85% accuracy vs Model Y 80% on 100 items split into 90 easy (weight 0.2) "
            "and 10 hard (weight 0.8) priority items:\n"
            "- Model X: 81/90 easy (90%), 4/10 hard (40%)\n"
            "- Model Y: 72/90 easy (80%), 8/10 hard (80%)\n"
            "Compute raw unweighted accuracy and priority-weighted accuracy for both. Return JSON."
        ),
        "expected_answer": {
            "x_unweighted": 0.85,
            "y_unweighted": 0.80,
            "x_weighted": 0.50,
            "y_weighted": 0.80,
            "priority_winner": "Model Y",
        },
        "evaluation_criteria": "Exact synthesis of unweighted vs weighted evaluation metrics: X=0.2*0.9+0.8*0.4=0.50 vs Y=0.80.",
        "verifier": "rs_weighted_eval",
        "verifier_params": {},
        "target": '{"priority_winner": "Model Y", "x_unweighted": 0.85, "x_weighted": 0.5, "y_unweighted": 0.8, "y_weighted": 0.8}',
        "tags": ["synthesis", "evaluation", "metrics"],
    },
    {
        "task_id": "m61_rs_12_thai_policy_reconciliation",
        "group_id": "m61_rs_12",
        "domain": "research_synthesis",
        "kind": "reasoning",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "problem": (
            "สังเคราะห์นโยบาย 3 ข้อของทีมข้อมูล:\n"
            "1. ข้อมูลที่ไม่มี license ชัดเจนให้แยกเข้า QUARANTINED\n"
            "2. ชุดข้อมูล verified ต้องผ่าน independent check เท่านั้น\n"
            "3. ห้ามสร้างข้อมูลซ้ำแบบเปลี่ยนชื่อ/ตัวเลขเพื่อให้ครบ 2,000\n"
            "พบชุดข้อมูลใหม่ 500 รายการจากบล็อกไม่ระบุ license แต่รัน regex ผ่าน คำถาม: เข้าสถานะใด และนับรวมเข้า verified ได้หรือไม่? "
            "ตอบ JSON {'status': str, 'include_in_verified': bool, 'violated_policies': [int,...]}"
        ),
        "expected_answer": {"status": "QUARANTINED", "include_in_verified": False, "violated_policies": [1, 2]},
        "evaluation_criteria": "Thai synthesis reconciling licensing gate (1) and insufficient regex-only check (2).",
        "verifier": "kc_exact_dict",
        "verifier_params": {"expected": {"status": "QUARANTINED", "include_in_verified": False, "violated_policies": [1, 2]}},
        "target": '{"include_in_verified": false, "status": "QUARANTINED", "violated_policies": [1, 2]}',
        "tags": ["synthesis", "thai", "governance"],
    },
]
