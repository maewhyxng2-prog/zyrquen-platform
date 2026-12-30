"""Aggregate M7.4 candidate tasks (120 = 12 SOURCE_FACT + 60 DERIVED_EXAMPLE + 48 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m74_standards import DERIVED_EXAMPLES, SOURCE_FACTS, _de, _sf
from data_m74_synthetic import FORMAL_TASKS, SWE_TASKS, _sw, _sy

CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

DELIBERATE_FAILED = [
    _sf("m74_fail_01", "IETF_RFC_9438", "Wrong CUBIC date.", "May 2002 Experimental 1111", "x", "Fail", "concept_rubric", {"groups": [["august"], ["2023"], ["proposed standard"], ["8312"]]}),
    _sf("m74_fail_02", "IETF_RFC_9458", "Wrong OHTTP date.", "July 2010 Informational", "x", "Fail", "concept_rubric", {"groups": [["january"], ["2024"], ["proposed standard"]]}),
    _sf("m74_fail_03", "IETF_RFC_9497", "Wrong primitive.", "MD5 1999 Best Current Practice", "x", "Fail", "concept_rubric", {"groups": [["december"], ["2023"], ["informational"], ["oprf"]]}),
    _sf("m74_fail_04", "IETF_RFC_9520", "Wrong topic.", "IPv6 routing 1997", "x", "Fail", "concept_rubric", {"groups": [["december"], ["2023"], ["negative caching"]]}),
    _sf("m74_fail_05", "IETF_RFC_9525", "Wrong predecessor.", "April 2000 Experimental 9999", "x", "Fail", "concept_rubric", {"groups": [["november"], ["2023"], ["proposed standard"], ["6125"]]}),
    _sf("m74_fail_06", "IETF_RFC_9622", "Wrong date.", "March 2012 Historic", "x", "Fail", "concept_rubric", {"groups": [["january"], ["2025"], ["proposed standard"]]}),
    _sf("m74_fail_07", "IETF_RFC_9664", "Wrong mechanism.", "October 2001 BGP communities", "x", "Fail", "concept_rubric", {"groups": [["june"], ["2025"], ["lease"]]}),
    _sf("m74_fail_08", "IETF_RFC_9422", "Wrong protocol.", "September 1995 FTP", "x", "Fail", "concept_rubric", {"groups": [["february"], ["2024"], ["smtp"]]}),
    _de("m74_fail_09", "agent_tool_selection_m74", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.drop_ikev2_tunnels"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m74_fail_10", "easy", "Unfixed negative TTL cap.", "Fail", "def cap_negative_dns_ttl(t): return t\n", "def cap_negative_dns_ttl(t): return t\n", "import unittest\nfrom solution import cap_negative_dns_ttl\nclass T(unittest.TestCase):\n    def test_t(self):\n        self.assertEqual(cap_negative_dns_ttl(999), 300)\n"),
    _sy("m74_fail_11", "formal_m74", "Wrong fragment count.", "9", "x", "Fail", "eval_expr", {"expr": "math.ceil(4000 / 1480)", "mode": "int"}),
    _sy("m74_fail_12", "formal_m74", "Wrong port range.", "1000", "x", "Fail", "eval_expr", {"expr": "65535 - 49152 + 1", "mode": "int"}),
]

DELIBERATE_UNVERIFIED = [
    {"task_id": f"m74_unv_{i:02d}", "domain": "formal_m74", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": f"Unverified M7.4 candidate claim {i} lacking independent verifier oracle", "reason": "NO_INDEPENDENT_VERIFIER"}
    for i in range(1, 7)
]

DELIBERATE_QUARANTINED = [
    {"task_id": f"m74_qua_{i:02d}", "domain": "standards_derived_m74", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": src, "problem": f"Quarantined M7.4 sample {i} blocked by licensing/provenance policy", "reason": rsn}
    for i, (src, rsn) in enumerate([
        ("PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_LICENSE"),
        ("SCRAPED_COMPETITION_COPY", "CONTAMINATION_RISK"),
        ("PROPRIETARY_PAYWALLED_TEXT", "NOT_REDISTRIBUTABLE"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_PROVENANCE"),
        ("SCRAPED_COMPETITION_COPY", "UNVERIFIED_REDISTRIBUTION"),
    ], start=1)
]
