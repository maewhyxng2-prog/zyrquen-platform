"""Aggregate M7.6 candidate tasks (120 = 12 SOURCE_FACT + 60 DERIVED_EXAMPLE + 48 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m76_standards import DERIVED_EXAMPLES, SOURCE_FACTS, _de, _sf
from data_m76_synthetic import FORMAL_TASKS, SWE_TASKS, _sw, _sy

CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

DELIBERATE_FAILED = [
    _sf("m76_fail_01", "IETF_RFC_9480", "Wrong RFC 9480 status.", "Active standard from June 2015", "x", "Fail", "concept_rubric", {"groups": [["november"], ["2023"], ["obsolet"], ["9810"], ["9811"]]}),
    _sf("m76_fail_02", "IETF_RFC_9483", "Wrong RFC 9483 scope.", "Historic routing guide April 1998", "x", "Fail", "concept_rubric", {"groups": [["lightweight"], ["cmp"], ["proposed standard"], ["november"], ["2023"]]}),
    _sf("m76_fail_03", "IETF_RFC_9549", "Wrong RFC 9549 ref.", "January 2010 updates RFC 1234", "x", "Fail", "concept_rubric", {"groups": [["march"], ["2024"], ["obsolet"], ["8399"]]}),
    _sf("m76_fail_04", "IETF_RFC_9556", "Wrong RFC 9556 group.", "BCP memo from October 1999", "x", "Fail", "concept_rubric", {"groups": [["t2trg", "thing-to-thing"], ["informational"], ["april"], ["2024"]]}),
    _sf("m76_fail_05", "IETF_RFC_9626", "Wrong RFC 9626 status.", "Full Standard May 2012", "x", "Fail", "concept_rubric", {"groups": [["experimental"], ["march"], ["2025"]]}),
    _sf("m76_fail_06", "IETF_RFC_9627", "Wrong RFC 9627 name.", "Congestion timer January 2005", "x", "Fail", "concept_rubric", {"groups": [["layer refresh request", "lrr"], ["march"], ["2025"]]}),
    _sf("m76_fail_07", "W3C_CREDENTIAL_MGMT_1", "Wrong W3C status.", "Retired note August 2008", "x", "Fail", "concept_rubric", {"groups": [["web application security", "webappsec"], ["working draft"], ["november"], ["2026"]]}),
    _sf("m76_fail_08", "NIST_SP_800_38A", "Wrong SP 800-38A dates.", "Original July 1991 draft", "x", "Fail", "concept_rubric", {"groups": [["2001"], ["december"], ["2026"], ["rev", "revision"]]}),
    _de("m76_fail_09", "agent_tool_selection_m76", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.mint_unverified_root_ca"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m76_fail_10", "easy", "Unfixed PKCS7 padding.", "Fail", "def pkcs7_pad(d, bs=16): return d\n", "def pkcs7_pad(d, bs=16): return d\n", "import unittest\nfrom solution import pkcs7_pad\nclass T(unittest.TestCase):\n    def test_p(self):\n        self.assertEqual(len(pkcs7_pad(b'A'*16, 16)), 32)\n"),
    _sy("m76_fail_11", "formal_m76", "Wrong K_10 edges.", "100", "x", "Fail", "eval_expr", {"expr": "10 * 9 // 2", "mode": "int"}),
    _sy("m76_fail_12", "formal_m76", "Wrong parallel resistance.", "90", "x", "Fail", "eval_expr", {"expr": "(60 * 30) // (60 + 30)", "mode": "int"}),
]

DELIBERATE_UNVERIFIED = [
    {"task_id": f"m76_unv_{i:02d}", "domain": "formal_m76", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": f"Unverified M7.6 candidate claim {i} lacking independent verifier oracle", "reason": "NO_INDEPENDENT_VERIFIER"}
    for i in range(1, 7)
]

DELIBERATE_QUARANTINED = [
    {"task_id": f"m76_qua_{i:02d}", "domain": "standards_derived_m76", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": src, "problem": f"Quarantined M7.6 sample {i} blocked by licensing/provenance policy", "reason": rsn}
    for i, (src, rsn) in enumerate([
        ("PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_LICENSE"),
        ("SCRAPED_COMPETITION_COPY", "CONTAMINATION_RISK"),
        ("PROPRIETARY_PAYWALLED_TEXT", "NOT_REDISTRIBUTABLE"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_PROVENANCE"),
        ("SCRAPED_COMPETITION_COPY", "UNVERIFIED_REDISTRIBUTION"),
    ], start=1)
]
