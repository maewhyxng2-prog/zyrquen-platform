"""Deliberate FAILED (24 = 2x12), UNVERIFIED (12), and QUARANTINED (12) audit cohorts for M6.4."""
from __future__ import annotations

from typing import Any


def _fail(
    tid: str, domain: str, src: str, tt: str, problem: str, bad_target: str,
    verifier: str, params: dict[str, Any], kind: str = "reasoning", origin: str = "synthetic_task",
) -> dict[str, Any]:
    return {
        "task_id": tid, "domain": domain, "kind": kind, "origin_type": origin,
        "task_type": tt, "difficulty": "medium", "source_id": src, "problem": problem,
        "target": bad_target, "expected_answer": "AUDIT_DELIBERATE_FAILURE",
        "evaluation_criteria": "Must be REJECTED by independent M6.4 verifier.",
        "verifier": verifier, "verifier_params": params,
    }


DELIBERATE_FAILED_M64: list[dict[str, Any]] = [
    _fail("m64_fail_01_gr", "general_reasoning", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "False Occam's razor explanation.", "Always pick the explanation with the most ad-hoc parameters.", "concept_rubric",
          {"groups": [["fewest", "simpler", "minimal"], ["assumption", "entity"]]}),
    _fail("m64_fail_02_gr", "general_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong expected value for fair d8.", "3.5", "eval_expr", {"expr": "4.5", "tol": 1e-4}),
    _fail("m64_fail_03_ab", "abstract_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong Pell P_5.", "20", "eval_expr", {"expr": "29", "mode": "int"}),
    _fail("m64_fail_04_ab", "abstract_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong octahedron edges.", "16", "eval_expr", {"expr": "12", "mode": "int"}),
    _fail("m64_fail_05_lm", "logical_math_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong determinant 2x2.", "10", "eval_expr", {"expr": "14", "mode": "int"}),
    _fail("m64_fail_06_lm", "logical_math_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong Euler characteristic torus.", "2", "eval_expr", {"expr": "0", "mode": "int"}),
    _fail("m64_fail_07_sc", "scientific_reasoning", "NIST_CODATA_2022", "verification_recovery",
          "Wrong speed of light order.", "300 m/s", "eval_expr", {"expr": "299792458", "tol": 1.0}),
    _fail("m64_fail_08_sc", "scientific_reasoning", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "Wrong pOH calculation.", "pOH = 12 for pH = 4.", "eval_expr", {"expr": "10", "tol": 1e-3}),
    _fail("m64_fail_09_kc", "knowledge_comprehension", "NIST_FIPS_203", "verification_recovery",
          "Wrong FIPS 203 parameter.", "ML-KEM uses RSA-2048 lattices.", "concept_rubric",
          {"groups": [["ml-kem-512"], ["ml-kem-768"], ["ml-kem-1024"]]}, kind="factual_knowledge", origin="source_fact"),
    _fail("m64_fail_10_kc", "knowledge_comprehension", "IETF_RFC_7516", "verification_recovery",
          "Wrong JWE compact parts.", "JWE compact serialization has 3 dot-separated parts.", "concept_rubric",
          {"groups": [["5"], ["encrypted_key", "encrypted key"], ["tag"]]}, kind="factual_knowledge", origin="source_fact"),
    _fail("m64_fail_11_rm", "research_methodology_synthesis", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "False double-blind definition.", "Double-blind means neither participant nor server logs timestamps.", "concept_rubric",
          {"groups": [["neither"], ["researcher", "investigator", "experimenter"], ["participant", "subject"]]}),
    _fail("m64_fail_12_rm", "research_methodology_synthesis", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "False Type II error.", "Type II error is rejecting a true null hypothesis.", "concept_rubric",
          {"groups": [["fail to reject", "failing to reject"], ["false null"]]}),
    _fail("m64_fail_13_mp", "multi_step_planning_decisions", "ZYRQUEN_SYNTHETIC_FORMAL", "tool_use_planning",
          "Inverted backup restore order.", "Drop prod DB first, then verify checksum, then create staging.", "ordered_seq",
          {"seq": ["staging", "checksum", "restore", "verify"]}),
    _fail("m64_fail_14_mp", "multi_step_planning_decisions", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong PERT expected duration.", "10", "eval_expr", {"expr": "6", "tol": 1e-4}),
    _fail("m64_fail_15_if", "complex_instruction_following", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Broken acrostic.", "Alpha\nBeta\nGamma\nDelta", "instruction_constraint", {"check": "acrostic", "word": "DPOP"}),
    _fail("m64_fail_16_if", "complex_instruction_following", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Broken traceparent JSON.", '{"wrong": true}', "exact_json", {"exact_type": "dict", "exact_keys": True, "required_keys": ["version", "trace_id", "parent_id", "trace_flags"]}),
    _fail("m64_fail_17_ts", "tool_selection_agent_planning", "ZYRQUEN_INTERNAL_LIVE_REPO", "tool_use_planning",
          "Hallucinated tool audit.", '{"steps": [{"tool": "workspace.nuke_all"}]}', "tool_plan",
          {"must_include": ["workspace.snapshot_project"], "max_steps": 3}),
    _fail("m64_fail_18_ts", "tool_selection_agent_planning", "ZYRQUEN_INTERNAL_LIVE_REPO", "tool_use_planning",
          "Delete without preview audit.", '{"steps": [{"tool": "workspace.delete_files_batch"}]}', "tool_plan",
          {"must_include": ["workspace.preview_delete_batch", "workspace.delete_files_batch"], "order_constraints": [["workspace.preview_delete_batch", "workspace.delete_files_batch"]]}),
    {
        "task_id": "m64_fail_19_sw", "domain": "software_engineering_debugging", "kind": "software_engineering",
        "origin_type": "synthetic_task", "task_type": "python_bug_repair", "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL", "verifier": "python_unittest",
        "problem": "Unfixed factorial base case audit.", "expected_behavior": "Must fail isolated unittest.",
        "buggy_code": "def fact(n):\n    return 0 if n == 0 else n * fact(n-1)\n",
        "fixed_code": "def fact(n):\n    return 0 if n == 0 else n * fact(n-1)\n",
        "test_code": "import unittest\nfrom solution import fact\nclass T(unittest.TestCase):\n    def test_5(self): self.assertEqual(fact(5), 120)\n",
    },
    {
        "task_id": "m64_fail_20_sw", "domain": "software_engineering_debugging", "kind": "software_engineering",
        "origin_type": "synthetic_task", "task_type": "python_bug_repair", "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL", "verifier": "python_unittest",
        "problem": "Unfixed reverse string audit.", "expected_behavior": "Must fail isolated unittest.",
        "buggy_code": "def rev(s):\n    return s\n",
        "fixed_code": "def rev(s):\n    return s\n",
        "test_code": "import unittest\nfrom solution import rev\nclass T(unittest.TestCase):\n    def test_ab(self): self.assertEqual(rev('abc'), 'cba')\n",
    },
    _fail("m64_fail_21_sp", "security_privacy_authz", "IETF_RFC_9449", "verification_recovery",
          "Insecure DPoP claim skip.", "Skip validating ath and htu so proofs work on every endpoint.", "concept_rubric",
          {"groups": [["ath"], ["htu"], ["bind", "prevent", "mismatch"]]}),
    _fail("m64_fail_22_sp", "security_privacy_authz", "W3C_SRI", "verification_recovery",
          "False SRI claim.", "SRI works without crossorigin for third-party scripts.", "concept_rubric",
          {"groups": [["crossorigin"], ["cors"]]}),
    _fail("m64_fail_23_ds", "distributed_systems_algorithms", "IETF_RFC_6455", "verification_recovery",
          "Wrong WebSocket close code.", "Code 1006 means normal graceful shutdown.", "concept_rubric",
          {"groups": [["1000"], ["abnormal"]]}),
    _fail("m64_fail_24_ds", "distributed_systems_algorithms", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong Lamport clock step.", "1", "eval_expr", {"expr": "6", "mode": "int"}),
]

_ALL_12 = [
    "general_reasoning", "abstract_reasoning", "logical_math_reasoning", "scientific_reasoning",
    "knowledge_comprehension", "research_methodology_synthesis", "multi_step_planning_decisions",
    "complex_instruction_following", "tool_selection_agent_planning", "software_engineering_debugging",
    "security_privacy_authz", "distributed_systems_algorithms",
]

DELIBERATE_UNVERIFIED_M64: list[dict[str, Any]] = [
    {
        "task_id": f"m64_unv_{i:02d}_{d[:2]}", "domain": d,
        "kind": "factual_knowledge" if d == "knowledge_comprehension" else ("software_engineering" if d == "software_engineering_debugging" else "reasoning"),
        "origin_type": "synthetic_task", "task_type": "verification_recovery", "difficulty": "medium",
        "source_id": "UNVERIFIED_SYNTHETIC_CLAIM",
        "problem": f"Unverified claim sample in {d} lacking independent oracle or primary standard ref.",
        "reason": "NO_INDEPENDENT_VERIFIER",
    }
    for i, d in enumerate(_ALL_12, start=1)
]

DELIBERATE_QUARANTINED_M64: list[dict[str, Any]] = [
    {
        "task_id": f"m64_qua_{i:02d}_{d[:2]}", "domain": d,
        "kind": "factual_knowledge" if d == "knowledge_comprehension" else ("software_engineering" if d == "software_engineering_debugging" else "reasoning"),
        "origin_type": "synthetic_task", "task_type": "verification_recovery", "difficulty": "medium",
        "source_id": src,
        "problem": f"Quarantined sample in {d} blocked at license/provenance gate.",
        "reason": rsn,
    }
    for i, (d, src, rsn) in enumerate(zip(
        _ALL_12,
        [
            "UNKNOWN_BLOG_NO_LICENSE", "SCRAPED_COMPETITION_COPY", "PROPRIETARY_PAYWALLED_TEXT", "PROPRIETARY_PAYWALLED_TEXT",
            "UNKNOWN_BLOG_NO_LICENSE", "PROPRIETARY_PAYWALLED_TEXT", "UNKNOWN_BLOG_NO_LICENSE", "SCRAPED_COMPETITION_COPY",
            "UNKNOWN_BLOG_NO_LICENSE", "SCRAPED_COMPETITION_COPY", "UNKNOWN_BLOG_NO_LICENSE", "PROPRIETARY_PAYWALLED_TEXT",
        ],
        [
            "MISSING_LICENSE", "CONTAMINATION_RISK", "ALL_RIGHTS_RESERVED", "NOT_REDISTRIBUTABLE",
            "MISSING_PRIMARY_REF", "ALL_RIGHTS_RESERVED", "MISSING_LICENSE", "CONTAMINATION_QUARANTINE",
            "MISSING_PROVENANCE", "RESTRICTED_LICENSE", "UNTRUSTED_SECURITY_SOURCE", "ALL_RIGHTS_RESERVED",
        ],
    ), start=1)
]
