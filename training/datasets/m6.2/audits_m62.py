"""Deliberate FAILED (22 = 2x11), UNVERIFIED (11), and QUARANTINED (11) audit cohorts for M6.2."""
from __future__ import annotations

import json
from typing import Any


def _fail(tid: str, domain: str, src: str, tt: str, problem: str, bad_target: str, verifier: str, params: dict[str, Any], kind: str = "reasoning") -> dict[str, Any]:
    return {
        "task_id": tid, "domain": domain, "kind": kind, "task_type": tt,
        "difficulty": "medium", "source_id": src, "problem": problem,
        "target": bad_target, "expected_answer": "AUDIT_DELIBERATE_FAILURE",
        "evaluation_criteria": "Must be REJECTED by independent M6.2 verifier.",
        "verifier": verifier, "verifier_params": params,
    }


DELIBERATE_FAILED_M62: list[dict[str, Any]] = [
    _fail("m62_fail_01_gr_bayes", "general_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "False Bayes posterior audit.", "90% (ignoring base rate)", "fraction", {"num": 1, "den": 12}),
    _fail("m62_fail_02_gr_amdahl", "general_reasoning", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "Wrong Amdahl limit audit.", "10.0x", "eval_expr", {"expr": "1/0.25", "tol": 1e-6}),
    _fail("m62_fail_03_ab_catalan", "abstract_reasoning", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "Wrong Catalan C_5 audit.", "14", "eval_expr", {"expr": "math.comb(10,5)//6", "mode": "int"}),
    _fail("m62_fail_04_ab_gray", "abstract_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong Gray code audit.", "11", "eval_expr", {"expr": "11^(11>>1)", "mode": "int"}),
    _fail("m62_fail_05_lm_totient", "logical_math_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong Euler totient audit.", "20", "eval_expr", {"expr": "sum(1 for i in range(1,61) if math.gcd(i,60)==1)", "mode": "int"}),
    _fail("m62_fail_06_lm_harmonic", "logical_math_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong harmonic H_4 audit.", "19/12", "eval_expr", {"expr": "Fraction(1,1)+Fraction(1,2)+Fraction(1,3)+Fraction(1,4)", "mode": "fraction"}),
    _fail("m62_fail_07_sc_bohr", "scientific_reasoning", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "Wrong Bohr photon audit.", "10.2 eV", "eval_expr", {"expr": "(-13.6/9)-(-13.6/4)", "tol": 0.01}),
    _fail("m62_fail_08_sc_carnot", "scientific_reasoning", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "Wrong Carnot efficiency audit.", "37.5%", "eval_expr", {"expr": "(1-300/800)*100", "tol": 0.05}),
    _fail("m62_fail_09_kc_posix", "knowledge_comprehension", "POSIX_SIGNALS_REF", "verification_recovery",
          "Wrong POSIX exit code audit.", "SIGKILL is 130 and SIGTERM is 137.", "concept_rubric",
          {"groups": [["129"], ["130"], ["137"], ["143"]]}, kind="factual_knowledge"),
    _fail("m62_fail_10_kc_wcag", "knowledge_comprehension", "W3C_WCAG_22", "verification_recovery",
          "Wrong WCAG target size audit.", "16x16 dp minimum.", "concept_rubric",
          {"groups": [["24x24", "24 x 24"], ["css pixel", "px"], ["2.5.8"]]}, kind="factual_knowledge"),
    _fail("m62_fail_11_rs_tls", "research_synthesis", "IETF_RFC_8446", "verification_recovery",
          "False claim TLS 1.3 keeps static RSA.", "TLS 1.3 keeps static RSA and takes 2-RTT.", "concept_rubric",
          {"groups": [["1-rtt"], ["forward secrecy"]]}),
    _fail("m62_fail_12_rs_uuid", "research_synthesis", "IETF_RFC_9562", "verification_recovery",
          "Wrong UUIDv7 locality claim.", "UUIDv4 is strictly monotonic for B-tree keys.", "concept_rubric",
          {"groups": [["v7"], ["b-tree"]]}),
    _fail("m62_fail_13_mp_dijkstra", "multi_step_planning", "ZYRQUEN_SYNTHETIC_FORMAL", "tool_use_planning",
          "Suboptimal path audit.", "14", "eval_expr", {"expr": "2+1+5+3", "mode": "int"}),
    _fail("m62_fail_14_mp_order", "multi_step_planning", "ZYRQUEN_SYNTHETIC_FORMAL", "tool_use_planning",
          "Inverted rollback order audit.", "Rollback M1 then M2 then M3.", "ordered_seq", {"seq": ["m3", "m2", "m1"]}),
    _fail("m62_fail_15_dc_knapsack", "decision_under_constraints", "ZYRQUEN_SYNTHETIC_FORMAL", "tool_use_planning",
          "Suboptimal knapsack audit.", "35", "eval_expr", {"expr": "49", "mode": "int"}),
    _fail("m62_fail_16_dc_sla", "decision_under_constraints", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong SLA series/parallel audit.", "Series=99.99%, Parallel=98.01%.", "ordered_seq",
          {"seq": ["series", "98.01", "parallel", "99.99"]}),
    _fail("m62_fail_17_if_lipogram", "complex_instruction_following", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Lipogram violation audit.", "Every cache entry expires evenly when memory fills up fast.", "instruction_constraint",
          {"check": "lipogram", "forbidden_letter": "e", "min_words": 8}),
    _fail("m62_fail_18_if_sum", "complex_instruction_following", "ZYRQUEN_SYNTHETIC_FORMAL", "tool_use_planning",
          "Sum invariant violation audit.", "A: 30\nB: 30\nC: 20\nD: 10", "instruction_constraint",
          {"check": "sum_invariant_bullets", "count": 4, "total": 100}),
    _fail("m62_fail_19_ts_ghost_tool", "tool_selection_agent_planning", "ZYRQUEN_INTERNAL_LIVE_REPO", "tool_use_planning",
          "Hallucinated tool name audit.", json.dumps({"steps": [{"tool": "workspace.magic_nuke_all"}]}), "tool_plan",
          {"must_include": ["workspace.list_files"]}),
    _fail("m62_fail_20_ts_bad_order", "tool_selection_agent_planning", "ZYRQUEN_INTERNAL_LIVE_REPO", "tool_use_planning",
          "Mutate-before-preview violation audit.",
          json.dumps({"steps": [{"tool": "workspace.delete_files_batch"}, {"tool": "workspace.preview_delete_batch"}]}),
          "tool_plan", {"must_include": ["workspace.preview_delete_batch", "workspace.delete_files_batch"],
                        "order_constraints": [("workspace.preview_delete_batch", "workspace.delete_files_batch")]}),
    _fail("m62_fail_21_ms_entropy", "multi_step_problem_solving", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "Wrong entropy audit.", "2.50 bits", "eval_expr",
          {"expr": "-sum(p*math.log2(p) for p in [0.5,0.25,0.125,0.125])", "tol": 1e-5}),
    _fail("m62_fail_22_ms_raid", "multi_step_problem_solving", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "Wrong RAID5 capacity audit.", "RAID 5 gives 24 TB usable with 2 failures.", "concept_rubric",
          {"groups": [["20"], ["16"], ["1"], ["2"]]}),
]


DELIBERATE_UNVERIFIED_M62: list[dict[str, Any]] = [
    {"task_id": "m62_unv_01_gr", "domain": "general_reasoning", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": "Unverified heuristic claim about team productivity.", "reason": "NO_INDEPENDENT_VERIFIER"},
    {"task_id": "m62_unv_02_ab", "domain": "abstract_reasoning", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "hard", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": "Ambiguous sequence puzzle with multiple valid continuations.", "reason": "NON_UNIQUE_EXPECTED_ANSWER"},
    {"task_id": "m62_unv_03_lm", "domain": "logical_math_reasoning", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "hard", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": "Unproved conjecture without computational bound.", "reason": "MISSING_PROOF_OR_VERIFIER"},
    {"task_id": "m62_unv_04_sc", "domain": "scientific_reasoning", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": "Experimental constant lacking citation.", "reason": "MISSING_PRIMARY_SOURCE"},
    {"task_id": "m62_unv_05_kc", "domain": "knowledge_comprehension", "kind": "factual_knowledge", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": "Draft RFC proposal not yet finalized.", "reason": "UNSTABLE_SPEC_UNVERIFIED"},
    {"task_id": "m62_unv_06_rs", "domain": "research_synthesis", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "hard", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": "Opinionated benchmark comparison without dataset.", "reason": "LACKS_EMPIRICAL_EVIDENCE"},
    {"task_id": "m62_unv_07_mp", "domain": "multi_step_planning", "kind": "reasoning", "task_type": "tool_use_planning", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": "Open-ended rollout plan without objective ordering check.", "reason": "NO_EXECUTABLE_ORACLE"},
    {"task_id": "m62_unv_08_dc", "domain": "decision_under_constraints", "kind": "reasoning", "task_type": "tool_use_planning", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": "Vendor choice missing cost/weight table.", "reason": "UNDERSPECIFIED_CONSTRAINTS"},
    {"task_id": "m62_unv_09_if", "domain": "complex_instruction_following", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": "Subjective 'write engagingly' prompt.", "reason": "SUBJECTIVE_CRITERIA_ONLY"},
    {"task_id": "m62_unv_10_ts", "domain": "tool_selection_agent_planning", "kind": "reasoning", "task_type": "tool_use_planning", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": "Hypothetical plugin API not in TOOL_REGISTRY.", "reason": "EXTERNAL_TOOL_NOT_PROBEABLE"},
    {"task_id": "m62_unv_11_ms", "domain": "multi_step_problem_solving", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "hard", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": "Forecast lacking verifiable baseline parameters.", "reason": "MISSING_VERIFIABLE_INPUTS"},
]


DELIBERATE_QUARANTINED_M62: list[dict[str, Any]] = [
    {"task_id": "m62_qua_01_gr", "domain": "general_reasoning", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNKNOWN_BLOG_NO_LICENSE", "problem": "Unlicensed blog logic essay.", "reason": "MISSING_LICENSE"},
    {"task_id": "m62_qua_02_ab", "domain": "abstract_reasoning", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "hard", "source_id": "SCRAPED_COMPETITION_COPY", "problem": "Scraped competition IQ matrix copy.", "reason": "BENCHMARK_CONTAMINATION_RISK"},
    {"task_id": "m62_qua_03_lm", "domain": "logical_math_reasoning", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "hard", "source_id": "PROPRIETARY_PAYWALLED_TEXT", "problem": "Paywalled textbook problem copy.", "reason": "ALL_RIGHTS_RESERVED"},
    {"task_id": "m62_qua_04_sc", "domain": "scientific_reasoning", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "PROPRIETARY_PAYWALLED_TEXT", "problem": "Restricted journal excerpt.", "reason": "NOT_REDISTRIBUTABLE"},
    {"task_id": "m62_qua_05_kc", "domain": "knowledge_comprehension", "kind": "factual_knowledge", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNKNOWN_BLOG_NO_LICENSE", "problem": "Unattributed blog summary of HTTP spec.", "reason": "MISSING_LICENSE_AND_PRIMARY_REF"},
    {"task_id": "m62_qua_06_rs", "domain": "research_synthesis", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "hard", "source_id": "PROPRIETARY_PAYWALLED_TEXT", "problem": "Commercial analyst report excerpt.", "reason": "ALL_RIGHTS_RESERVED"},
    {"task_id": "m62_qua_07_mp", "domain": "multi_step_planning", "kind": "reasoning", "task_type": "tool_use_planning", "difficulty": "medium", "source_id": "UNKNOWN_BLOG_NO_LICENSE", "problem": "Unlicensed playbook excerpt.", "reason": "MISSING_LICENSE"},
    {"task_id": "m62_qua_08_dc", "domain": "decision_under_constraints", "kind": "reasoning", "task_type": "tool_use_planning", "difficulty": "medium", "source_id": "SCRAPED_COMPETITION_COPY", "problem": "Unlicensed scraped operations quiz.", "reason": "RESTRICTED_LICENSE"},
    {"task_id": "m62_qua_09_if", "domain": "complex_instruction_following", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "SCRAPED_COMPETITION_COPY", "problem": "Copied proprietary eval prompt.", "reason": "CONTAMINATION_QUARANTINE"},
    {"task_id": "m62_qua_10_ts", "domain": "tool_selection_agent_planning", "kind": "reasoning", "task_type": "tool_use_planning", "difficulty": "medium", "source_id": "UNKNOWN_BLOG_NO_LICENSE", "problem": "Unverified third-party agent trace.", "reason": "MISSING_PROVENANCE"},
    {"task_id": "m62_qua_11_ms", "domain": "multi_step_problem_solving", "kind": "reasoning", "task_type": "verification_recovery", "difficulty": "hard", "source_id": "PROPRIETARY_PAYWALLED_TEXT", "problem": "Restricted case study excerpt.", "reason": "ALL_RIGHTS_RESERVED"},
]
