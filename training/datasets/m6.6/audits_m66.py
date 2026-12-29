"""Deliberate FAILED (12), UNVERIFIED (6), and QUARANTINED (6) audit cohorts for M6.6."""
from __future__ import annotations

from typing import Any


def _f(
    tid: str, domain: str, src: str, tt: str, problem: str, bad_target: str,
    verifier: str, params: dict[str, Any], kind: str = "reasoning", origin: str = "SYNTHETIC_TASK",
) -> dict[str, Any]:
    return {
        "task_id": tid, "domain": domain, "kind": kind, "origin_type": origin,
        "task_type": tt, "difficulty": "medium", "source_id": src, "problem": problem,
        "target": bad_target, "expected_answer": "AUDIT_DELIBERATE_FAILURE",
        "evaluation_criteria": "Must be REJECTED by independent M6.6 verifier.",
        "verifier": verifier, "verifier_params": params,
    }


DELIBERATE_FAILED_M66: list[dict[str, Any]] = [
    _f("m66_fail_01_rfc9535", "standards_source_facts_m66", "IETF_RFC_9535", "verification_recovery",
       "Wrong JSONPath root token.", "JSONPath starts with # root symbol.", "concept_rubric",
       {"groups": [["$"], ["root"]]}, kind="factual_knowledge", origin="SOURCE_FACT"),
    _f("m66_fail_02_rfc8878", "standards_source_facts_m66", "IETF_RFC_8878", "verification_recovery",
       "Wrong Zstd magic number.", "Zstandard frame magic is 0xDEADBEEF.", "concept_rubric",
       {"groups": [["0xfd2fb528"]]}, kind="factual_knowledge", origin="SOURCE_FACT"),
    _f("m66_fail_03_hpke", "crypto_pki_protocols_m66", "IETF_RFC_9180", "verification_recovery",
       "Wrong HPKE primitives.", "HPKE combines MD5 and DES only.", "concept_rubric",
       {"groups": [["kem"], ["kdf"], ["aead"]]}),
    _f("m66_fail_04_acme", "crypto_pki_protocols_m66", "IETF_RFC_8555", "verification_recovery",
       "Wrong ACME wildcard rule.", "Wildcard certificates are issued via HTTP-01 challenge only.", "concept_rubric",
       {"groups": [["dns-01"]]}),
    _f("m66_fail_05_slsa", "auth_supply_chain_m66", "SLSA_V1_0", "verification_recovery",
       "Wrong SLSA L3 claim.", "Local unauthenticated developer laptops satisfy SLSA Build L3.", "concept_rubric",
       {"groups": [["hermetic", "isolated"], ["hosted"], ["unfalsifiable", "tamper"]]}),
    _f("m66_fail_06_vc", "auth_supply_chain_m66", "W3C_VC_DATA_MODEL_20", "verification_recovery",
       "Wrong VC v2.0 time field.", "W3C VC v2.0 removed all validity timestamps.", "concept_rubric",
       {"groups": [["validfrom"], ["validuntil"]]}),
    _f("m66_fail_07_qpack", "http_transport_m66", "IETF_RFC_9204", "verification_recovery",
       "Wrong QPACK static table size.", "42", "eval_expr", {"expr": "99", "mode": "int"}),
    _f("m66_fail_08_quic_pt", "http_transport_m66", "IETF_RFC_9002", "verification_recovery",
       "Wrong QUIC packet threshold.", "50", "eval_expr", {"expr": "3", "mode": "int"}),
    _f("m66_fail_09_tool", "agent_tool_selection_m66", "ZYRQUEN_INTERNAL_LIVE_REPO", "tool_use_planning",
       "Hallucinated tool.", '{"steps": [{"tool": "workspace.deploy_prod_now"}]}', "tool_plan",
       {"must_include": ["workspace.snapshot_project"], "max_steps": 3}, origin="DERIVED_EXAMPLE"),
    {
        "task_id": "m66_fail_10_swe", "domain": "software_engineering_m66", "kind": "software_engineering",
        "origin_type": "SYNTHETIC_TASK", "task_type": "python_bug_repair", "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL", "verifier": "python_unittest",
        "problem": "Unfixed zstd magic check audit.", "expected_behavior": "Must fail isolated unittest.",
        "buggy_code": "def is_zstd(b): return False\n",
        "fixed_code": "def is_zstd(b): return False\n",
        "test_code": "import unittest\nfrom solution import is_zstd\nclass T(unittest.TestCase):\n    def test_z(self): self.assertTrue(is_zstd(bytes.fromhex('28b52ffd00')))\n",
    },
    _f("m66_fail_11_formal", "formal_cross_domain_m66", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
       "Wrong Catalan C_4.", "10", "eval_expr", {"expr": "14", "mode": "int"}),
    _f("m66_fail_12_openapi", "apis_data_formats_m66", "OPENAPI_3_1_1", "verification_recovery",
       "Wrong JSON Schema alignment.", "OpenAPI 3.1.1 targets JSON Schema Draft 04 exclusively.", "concept_rubric",
       {"groups": [["2020-12"]]}),
]

DELIBERATE_UNVERIFIED_M66: list[dict[str, Any]] = [
    {"task_id": f"m66_unv_{i:02d}", "domain": d, "kind": k, "origin_type": "SYNTHETIC_TASK",
     "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM",
     "problem": f"Unverified sample in {d} without oracle.", "reason": "NO_INDEPENDENT_VERIFIER"}
    for i, (d, k) in enumerate([
        ("standards_source_facts_m66", "factual_knowledge"),
        ("crypto_pki_protocols_m66", "reasoning"),
        ("auth_supply_chain_m66", "reasoning"),
        ("http_transport_m66", "reasoning"),
        ("software_engineering_m66", "software_engineering"),
        ("formal_cross_domain_m66", "reasoning"),
    ], start=1)
]

DELIBERATE_QUARANTINED_M66: list[dict[str, Any]] = [
    {"task_id": f"m66_qua_{i:02d}", "domain": d, "kind": k, "origin_type": "SYNTHETIC_TASK",
     "task_type": "verification_recovery", "difficulty": "medium", "source_id": src,
     "problem": f"Quarantined sample in {d} blocked at license gate.", "reason": rsn}
    for i, (d, k, src, rsn) in enumerate([
        ("standards_source_facts_m66", "factual_knowledge", "PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
        ("crypto_pki_protocols_m66", "reasoning", "UNKNOWN_BLOG_NO_LICENSE", "MISSING_LICENSE"),
        ("auth_supply_chain_m66", "reasoning", "SCRAPED_COMPETITION_COPY", "CONTAMINATION_RISK"),
        ("http_transport_m66", "reasoning", "PROPRIETARY_PAYWALLED_TEXT", "NOT_REDISTRIBUTABLE"),
        ("apis_data_formats_m66", "reasoning", "UNKNOWN_BLOG_NO_LICENSE", "MISSING_PROVENANCE"),
        ("formal_cross_domain_m66", "reasoning", "SCRAPED_COMPETITION_COPY", "RESTRICTED_LICENSE"),
    ], start=1)
]
