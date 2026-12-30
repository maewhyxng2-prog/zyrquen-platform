"""Aggregate M7.5 candidate tasks (120 = 12 SOURCE_FACT + 60 DERIVED_EXAMPLE + 48 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m75_standards import DERIVED_EXAMPLES, SOURCE_FACTS, _de, _sf
from data_m75_synthetic import FORMAL_TASKS, SWE_TASKS, _sw, _sy

CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

DELIBERATE_FAILED = [
    _sf("m75_fail_01", "NIST_SP_800_38C", "Wrong CCM date.", "July 1995 ECB mode", "x", "Fail", "concept_rubric", {"groups": [["may"], ["2004"], ["ccm"]]}),
    _sf("m75_fail_02", "NIST_SP_800_56A_R3", "Wrong scope.", "December 1990 symmetric hash", "x", "Fail", "concept_rubric", {"groups": [["april"], ["2018"], ["discrete logarithm"]]}),
    _sf("m75_fail_03", "NIST_SP_800_90A_R1", "Wrong DRBG.", "Dual_EC_DRBG only 1999", "x", "Fail", "concept_rubric", {"groups": [["june"], ["2015"], ["hash_drbg"], ["hmac_drbg"], ["ctr_drbg"]]}),
    _sf("m75_fail_04", "NIST_SP_800_132", "Wrong date.", "March 1998 network routing", "x", "Fail", "concept_rubric", {"groups": [["december"], ["2010"], ["storage"]]}),
    _sf("m75_fail_05", "W3C_SERVICE_WORKERS", "Wrong status.", "Note June 2010", "x", "Fail", "concept_rubric", {"groups": [["candidate recommendation"], ["december"], ["2026"]]}),
    _sf("m75_fail_06", "W3C_INDEXEDDB_30", "Wrong date.", "Recommendation May 2005", "x", "Fail", "concept_rubric", {"groups": [["working draft"], ["october"], ["2026"]]}),
    _sf("m75_fail_07", "W3C_WEBTRANSPORT", "Wrong status.", "Retired January 2012", "x", "Fail", "concept_rubric", {"groups": [["candidate recommendation"], ["july"], ["2026"]]}),
    _sf("m75_fail_08", "W3C_REFERRER_POLICY", "Wrong date.", "Draft April 2004", "x", "Fail", "concept_rubric", {"groups": [["candidate recommendation"], ["january"], ["2017"]]}),
    _de("m75_fail_09", "agent_tool_selection_m75", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.seed_dual_ec_backdoor"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m75_fail_10", "easy", "Unfixed CCM nonce.", "Fail", "def is_valid_ccm_nonce(n): return True\n", "def is_valid_ccm_nonce(n): return True\n", "import unittest\nfrom solution import is_valid_ccm_nonce\nclass T(unittest.TestCase):\n    def test_n(self):\n        self.assertFalse(is_valid_ccm_nonce(3))\n"),
    _sy("m75_fail_11", "formal_m75", "Wrong WAF.", "9", "x", "Fail", "eval_expr", {"expr": "360 // 120", "mode": "int"}),
    _sy("m75_fail_12", "formal_m75", "Wrong UUID random bits.", "128", "x", "Fail", "eval_expr", {"expr": "128 - 4 - 2", "mode": "int"}),
]

DELIBERATE_UNVERIFIED = [
    {"task_id": f"m75_unv_{i:02d}", "domain": "formal_m75", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": f"Unverified M7.5 candidate claim {i} lacking independent verifier oracle", "reason": "NO_INDEPENDENT_VERIFIER"}
    for i in range(1, 7)
]

DELIBERATE_QUARANTINED = [
    {"task_id": f"m75_qua_{i:02d}", "domain": "standards_derived_m75", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": src, "problem": f"Quarantined M7.5 sample {i} blocked by licensing/provenance policy", "reason": rsn}
    for i, (src, rsn) in enumerate([
        ("PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_LICENSE"),
        ("SCRAPED_COMPETITION_COPY", "CONTAMINATION_RISK"),
        ("PROPRIETARY_PAYWALLED_TEXT", "NOT_REDISTRIBUTABLE"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_PROVENANCE"),
        ("SCRAPED_COMPETITION_COPY", "UNVERIFIED_REDISTRIBUTION"),
    ], start=1)
]
