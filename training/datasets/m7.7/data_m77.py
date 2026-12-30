"""Aggregate M7.7 candidate tasks (120 = 12 SOURCE_FACT + 60 DERIVED_EXAMPLE + 48 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m77_standards import DERIVED_EXAMPLES, SOURCE_FACTS, _de, _sf
from data_m77_synthetic import FORMAL_TASKS, SWE_TASKS, _sw, _sy

CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

DELIBERATE_FAILED = [
    _sf("m77_fail_01", "IETF_RFC_9701", "Wrong date.", "July 2012 Historic", "x", "Fail", "concept_rubric", {"groups": [["january"], ["2025"], ["proposed standard"]]}),
    _sf("m77_fail_02", "IETF_RFC_9706", "Wrong status.", "Full Standard April 2005", "x", "Fail", "concept_rubric", {"groups": [["informational"], ["january"], ["2025"]]}),
    _sf("m77_fail_03", "IETF_RFC_9708", "Wrong algo.", "March 2001 MD5 checksum", "x", "Fail", "concept_rubric", {"groups": [["january"], ["2025"], ["hss"], ["lms"]]}),
    _sf("m77_fail_04", "IETF_RFC_9720", "Wrong ref.", "December 1998 updates 1111", "x", "Fail", "concept_rubric", {"groups": [["january"], ["2025"], ["obsolet"], ["7990"]]}),
    _sf("m77_fail_05", "IETF_RFC_9727", "Wrong path.", "/status April 2014", "x", "Fail", "concept_rubric", {"groups": [["api-catalog"], ["june"], ["2025"]]}),
    _sf("m77_fail_06", "IETF_RFC_9728", "Wrong scope.", "SMTP relay June 2009", "x", "Fail", "concept_rubric", {"groups": [["protected resource metadata"], ["april"], ["2025"]]}),
    _sf("m77_fail_07", "IETF_RFC_9750", "Wrong date.", "October 2007 Draft", "x", "Fail", "concept_rubric", {"groups": [["informational"], ["april"], ["2025"]]}),
    _sf("m77_fail_08", "IETF_RFC_9760", "Wrong base.", "IEEE 802.11 July 2004", "x", "Fail", "concept_rubric", {"groups": [["1588"], ["may"], ["2025"]]}),
    _de("m77_fail_09", "agent_tool_selection_m77", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.override_kernel_ptp_grandmaster"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m77_fail_10", "easy", "Unfixed LMS index.", "Fail", "def consume_lms_index(u, i, h): return i\n", "def consume_lms_index(u, i, h): return i\n", "import unittest\nfrom solution import consume_lms_index\nclass T(unittest.TestCase):\n    def test_l(self):\n        s=set(); consume_lms_index(s,0,4)\n        with self.assertRaises(ValueError): consume_lms_index(s,0,4)\n"),
    _sy("m77_fail_11", "formal_m77", "Wrong Ohm law.", "999", "x", "Fail", "eval_expr", {"expr": "int(round(470 * 0.1))", "mode": "int"}),
    _sy("m77_fail_12", "formal_m77", "Wrong totient.", "15", "x", "Fail", "eval_expr", {"expr": "(3 - 1) * (5 - 1)", "mode": "int"}),
]

DELIBERATE_UNVERIFIED = [
    {"task_id": f"m77_unv_{i:02d}", "domain": "formal_m77", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": f"Unverified M7.7 candidate claim {i} lacking independent verifier oracle", "reason": "NO_INDEPENDENT_VERIFIER"}
    for i in range(1, 7)
]

DELIBERATE_QUARANTINED = [
    {"task_id": f"m77_qua_{i:02d}", "domain": "standards_derived_m77", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": src, "problem": f"Quarantined M7.7 sample {i} blocked by licensing/provenance policy", "reason": rsn}
    for i, (src, rsn) in enumerate([
        ("PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_LICENSE"),
        ("SCRAPED_COMPETITION_COPY", "CONTAMINATION_RISK"),
        ("PROPRIETARY_PAYWALLED_TEXT", "NOT_REDISTRIBUTABLE"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_PROVENANCE"),
        ("SCRAPED_COMPETITION_COPY", "UNVERIFIED_REDISTRIBUTION"),
    ], start=1)
]
