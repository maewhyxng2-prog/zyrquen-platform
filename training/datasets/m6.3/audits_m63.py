"""Deliberate FAILED (24 = 2x12), UNVERIFIED (12), and QUARANTINED (12) audit cohorts for M6.3."""
from __future__ import annotations

from typing import Any


def _fail(tid: str, domain: str, src: str, tt: str, problem: str, bad_target: str, verifier: str, params: dict[str, Any], kind: str = "reasoning") -> dict[str, Any]:
    return {
        "task_id": tid, "domain": domain, "kind": kind, "task_type": tt,
        "difficulty": "medium", "source_id": src, "problem": problem,
        "target": bad_target, "expected_answer": "AUDIT_DELIBERATE_FAILURE",
        "evaluation_criteria": "Must be REJECTED by independent M6.3 verifier.",
        "verifier": verifier, "verifier_params": params,
    }


DELIBERATE_FAILED_M63: list[dict[str, Any]] = [
    _fail("m63_fail_01_gr", "general_reasoning", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "False anchoring explanation.", "Anchoring means deleting logs before outage.", "concept_rubric",
          {"groups": [["anchoring"], ["initial", "first"]]}),
    _fail("m63_fail_02_gr", "general_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong dice expectation.", "3.0", "eval_expr", {"expr": "3.5", "tol": 1e-4}),
    _fail("m63_fail_03_ab", "abstract_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong Lucas L_6.", "15", "eval_expr", {"expr": "18", "mode": "int"}),
    _fail("m63_fail_04_ab", "abstract_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong cube vertices+edges+faces.", "20", "eval_expr", {"expr": "8+12+6", "mode": "int"}),
    _fail("m63_fail_05_lm", "logical_math_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong sum of squares 1..10.", "300", "eval_expr", {"expr": "10*11*21//6", "mode": "int"}),
    _fail("m63_fail_06_lm", "logical_math_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong catalan C_4.", "12", "eval_expr", {"expr": "14", "mode": "int"}),
    _fail("m63_fail_07_sc", "scientific_reasoning", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "Wrong pH of 0.001 M HCl.", "pH = 5.0", "eval_expr", {"expr": "3.0", "tol": 1e-3}),
    _fail("m63_fail_08_sc", "scientific_reasoning", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
          "Wrong photon wavelength check.", "800 nm", "eval_expr", {"expr": "400", "tol": 1.0}),
    _fail("m63_fail_09_kc", "knowledge_comprehension", "NIST_SP_800_38D", "verification_recovery",
          "Wrong GCM IV length.", "AES-GCM recommends a 256-bit nonce.", "concept_rubric",
          {"groups": [["96-bit", "96 bit", "12-byte"]]}, kind="factual_knowledge"),
    _fail("m63_fail_10_kc", "knowledge_comprehension", "IETF_RFC_9000", "verification_recovery",
          "Wrong QUIC amplification limit.", "QUIC allows 10x amplification before validation.", "concept_rubric",
          {"groups": [["3x", "three times"]]}, kind="factual_knowledge"),
    _fail("m63_fail_11_rs", "research_synthesis", "WHATWG_FETCH_CORS", "verification_recovery",
          "Unsafe CORS claim.", "Always return wildcard * with Access-Control-Allow-Credentials: true.", "concept_rubric",
          {"groups": [["cannot", "forbid", "ban", "not"]], "forbidden": ["always return wildcard"]}),
    _fail("m63_fail_12_rs", "research_synthesis", "NIST_FIPS_180_4_202", "verification_recovery",
          "False SHA-3 length extension claim.", "SHA-3 is vulnerable to length extension just like SHA-256.", "concept_rubric",
          {"groups": [["immune", "resistant"], ["capacity"]]}),
    _fail("m63_fail_13_sa", "security_authorization_reasoning", "IETF_RFC_6265BIS", "verification_recovery",
          "Insecure __Host- cookie.", "__Host-sid=1; Domain=.example.com; Path=/admin", "concept_rubric",
          {"groups": [["no domain", "without domain", "omit domain"], ["secure"], ["path=/"]]}),
    _fail("m63_fail_14_sa", "security_authorization_reasoning", "W3C_CSP_L3", "verification_recovery",
          "False CSP claim.", "CSP strict-dynamic enables unsafe-inline for all scripts.", "concept_rubric",
          {"groups": [["ignore"], ["nonce", "hash"]]}),
    {
        "task_id": "m63_fail_15_sw", "domain": "software_engineering_debugging", "kind": "software_engineering",
        "task_type": "python_bug_repair", "difficulty": "easy", "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "verifier": "python_unittest", "problem": "Unfixed off-by-one clamp audit.",
        "expected_behavior": "Must fail isolated unittest because bug remains unfixed.",
        "buggy_code": "def clamp(x, lo, hi):\n    if x < lo: return lo\n    if x >= hi: return hi - 1\n    return x\n",
        "fixed_code": "def clamp(x, lo, hi):\n    if x < lo: return lo\n    if x >= hi: return hi - 1\n    return x\n",
        "test_code": "import unittest\nfrom solution import clamp\nclass T(unittest.TestCase):\n    def test_hi(self): self.assertEqual(clamp(10, 0, 10), 10)\n",
    },
    {
        "task_id": "m63_fail_16_sw", "domain": "software_engineering_debugging", "kind": "software_engineering",
        "task_type": "python_bug_repair", "difficulty": "easy", "source_id": "ZYRQUEN_SYNTHETIC_FORMAL",
        "verifier": "python_unittest", "problem": "Broken fix audit.",
        "expected_behavior": "Must fail isolated unittest.",
        "buggy_code": "def is_even(n):\n    return n % 2 == 1\n",
        "fixed_code": "def is_even(n):\n    return n % 2 == 1\n",
        "test_code": "import unittest\nfrom solution import is_even\nclass T(unittest.TestCase):\n    def test_e(self): self.assertTrue(is_even(4))\n",
    },
    _fail("m63_fail_17_mp", "multi_step_planning", "ZYRQUEN_SYNTHETIC_FORMAL", "tool_use_planning",
          "Inverted TLS migration order.", "Remove TLS 1.2 first, then enable TLS 1.3, then test.", "ordered_seq",
          {"seq": ["enable tls 1.3", "test", "remove tls 1.2"]}),
    _fail("m63_fail_18_mp", "multi_step_planning", "ZYRQUEN_SYNTHETIC_FORMAL", "tool_use_planning",
          "Wrong DAG makespan.", "5", "eval_expr", {"expr": "15", "mode": "int"}),
    _fail("m63_fail_19_dc", "decision_under_constraints", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong quorum count for N=5.", "2", "eval_expr", {"expr": "3", "mode": "int"}),
    _fail("m63_fail_20_dc", "decision_under_constraints", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Wrong NPV sign.", "-500", "eval_expr", {"expr": "100", "tol": 1e-4}),
    _fail("m63_fail_21_if", "complex_instruction_following", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Broken acrostic audit.", "Alpha\nBeta\nGamma", "instruction_constraint", {"check": "acrostic", "word": "TLS"}),
    _fail("m63_fail_22_if", "complex_instruction_following", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
          "Broken JSON keys audit.", '{"wrong": 1}', "exact_json", {"exact_type": "dict", "exact_keys": True, "required_keys": ["type", "title", "status"]}),
    _fail("m63_fail_23_ms", "multi_step_problem_solving", "IETF_RFC_9000", "verification_recovery",
          "Wrong QUIC 3x byte limit.", "Receive 1200 bytes -> send 6000 bytes.", "eval_expr", {"expr": "3600", "mode": "int"}),
    _fail("m63_fail_24_ms", "multi_step_problem_solving", "IETF_RFC_9293", "verification_recovery",
          "Wrong slow start cwnd.", "After 3 RTT from 1 MSS -> 3 MSS.", "eval_expr", {"expr": "8", "mode": "int"}),
]


DELIBERATE_UNVERIFIED_M63: list[dict[str, Any]] = [
    {"task_id": f"m63_unv_{i:02d}_{d[:2]}", "domain": d, "kind": "factual_knowledge" if d == "knowledge_comprehension" else "reasoning",
     "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM",
     "problem": f"Unverified claim sample in {d} without independent oracle.", "reason": "NO_INDEPENDENT_VERIFIER"}
    for i, d in enumerate([
        "general_reasoning", "abstract_reasoning", "logical_math_reasoning", "scientific_reasoning",
        "knowledge_comprehension", "research_synthesis", "security_authorization_reasoning",
        "software_engineering_debugging", "multi_step_planning", "decision_under_constraints",
        "complex_instruction_following", "multi_step_problem_solving",
    ], start=1)
]

DELIBERATE_QUARANTINED_M63: list[dict[str, Any]] = [
    {"task_id": f"m63_qua_{i:02d}_{d[:2]}", "domain": d, "kind": "factual_knowledge" if d == "knowledge_comprehension" else "reasoning",
     "task_type": "verification_recovery", "difficulty": "medium", "source_id": src,
     "problem": f"Quarantined sample in {d} rejected on license/provenance gate.", "reason": rsn}
    for i, (d, src, rsn) in enumerate([
        ("general_reasoning", "UNKNOWN_BLOG_NO_LICENSE", "MISSING_LICENSE"),
        ("abstract_reasoning", "SCRAPED_COMPETITION_COPY", "CONTAMINATION_RISK"),
        ("logical_math_reasoning", "PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
        ("scientific_reasoning", "PROPRIETARY_PAYWALLED_TEXT", "NOT_REDISTRIBUTABLE"),
        ("knowledge_comprehension", "UNKNOWN_BLOG_NO_LICENSE", "MISSING_PRIMARY_REF"),
        ("research_synthesis", "PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
        ("security_authorization_reasoning", "UNKNOWN_BLOG_NO_LICENSE", "UNTRUSTED_SECURITY_SOURCE"),
        ("software_engineering_debugging", "SCRAPED_COMPETITION_COPY", "RESTRICTED_LICENSE"),
        ("multi_step_planning", "UNKNOWN_BLOG_NO_LICENSE", "MISSING_LICENSE"),
        ("decision_under_constraints", "PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
        ("complex_instruction_following", "SCRAPED_COMPETITION_COPY", "CONTAMINATION_QUARANTINE"),
        ("multi_step_problem_solving", "UNKNOWN_BLOG_NO_LICENSE", "MISSING_PROVENANCE"),
    ], start=1)
]
