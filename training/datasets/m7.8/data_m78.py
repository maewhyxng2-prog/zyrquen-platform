"""Aggregate M7.8 candidate tasks (120 = 12 SOURCE_FACT + 60 DERIVED_EXAMPLE + 48 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m78_standards import DERIVED_EXAMPLES, SOURCE_FACTS, _de, _sf
from data_m78_synthetic import FORMAL_TASKS, SWE_TASKS, _sw, _sy

CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

DELIBERATE_FAILED = [
    _sf("m78_fail_01", "IETF_RFC_9800", "Wrong date.", "May 2012 Historic", "x", "Fail", "concept_rubric", {"groups": [["june"], ["2025"], ["proposed standard"]]}),
    _sf("m78_fail_02", "IETF_RFC_9807", "Wrong group.", "IAB BCP October 2004", "x", "Fail", "concept_rubric", {"groups": [["cfrg"], ["informational"], ["july"], ["2025"]]}),
    _sf("m78_fail_03", "IETF_RFC_9810", "Wrong refs.", "March 2000 replaces 1000", "x", "Fail", "concept_rubric", {"groups": [["july"], ["2025"], ["4210"], ["9480"]]}),
    _sf("m78_fail_04", "IETF_RFC_9811", "Wrong ref.", "April 2001 updates 2000", "x", "Fail", "concept_rubric", {"groups": [["july"], ["2025"], ["6712"]]}),
    _sf("m78_fail_05", "IETF_RFC_9814", "Wrong algo.", "March 2009 DES cipher", "x", "Fail", "concept_rubric", {"groups": [["july"], ["2025"], ["slh-dsa"]]}),
    _sf("m78_fail_06", "IETF_RFC_9839", "Wrong status.", "Experimental May 1997", "x", "Fail", "concept_rubric", {"groups": [["august"], ["2025"], ["proposed standard"]]}),
    _sf("m78_fail_07", "NIST_SP_800_90B", "Wrong date.", "July 1999 keyboard layout", "x", "Fail", "concept_rubric", {"groups": [["january"], ["2018"], ["entropy"]]}),
    _sf("m78_fail_08", "NIST_SP_800_90C", "Wrong date.", "February 2002 DNS", "x", "Fail", "concept_rubric", {"groups": [["september"], ["2025"], ["rbg"]]}),
    _de("m78_fail_09", "agent_tool_selection_m78", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.bypass_sp80090b_health_tests"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m78_fail_10", "easy", "Unfixed scalar check.", "Fail", "def is_unicode_scalar(cp): return True\n", "def is_unicode_scalar(cp): return True\n", "import unittest\nfrom solution import is_unicode_scalar\nclass T(unittest.TestCase):\n    def test_u(self):\n        self.assertFalse(is_unicode_scalar(0xD800))\n"),
    _sy("m78_fail_11", "formal_m78", "Wrong H2O mass.", "99", "x", "Fail", "eval_expr", {"expr": "2 * 1 + 16", "mode": "int"}),
    _sy("m78_fail_12", "formal_m78", "Wrong A5 pitch.", "100", "x", "Fail", "eval_expr", {"expr": "440 * 2", "mode": "int"}),
]

DELIBERATE_UNVERIFIED = [
    {"task_id": f"m78_unv_{i:02d}", "domain": "formal_m78", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": f"Unverified M7.8 candidate claim {i} lacking independent verifier oracle", "reason": "NO_INDEPENDENT_VERIFIER"}
    for i in range(1, 7)
]

DELIBERATE_QUARANTINED = [
    {"task_id": f"m78_qua_{i:02d}", "domain": "standards_derived_m78", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": src, "problem": f"Quarantined M7.8 sample {i} blocked by licensing/provenance policy", "reason": rsn}
    for i, (src, rsn) in enumerate([
        ("PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_LICENSE"),
        ("SCRAPED_COMPETITION_COPY", "CONTAMINATION_RISK"),
        ("PROPRIETARY_PAYWALLED_TEXT", "NOT_REDISTRIBUTABLE"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_PROVENANCE"),
        ("SCRAPED_COMPETITION_COPY", "UNVERIFIED_REDISTRIBUTION"),
    ], start=1)
]
