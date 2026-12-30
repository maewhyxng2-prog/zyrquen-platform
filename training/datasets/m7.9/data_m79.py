"""Aggregate M7.9 candidate tasks (120 = 12 SOURCE_FACT + 60 DERIVED_EXAMPLE + 48 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m79_standards import DERIVED_EXAMPLES, SOURCE_FACTS, _de, _sf
from data_m79_synthetic import FORMAL_TASKS, SWE_TASKS, _sw, _sy

CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

DELIBERATE_FAILED = [
    _sf("m79_fail_01", "NIST_SP_800_38B", "Wrong date.", "June 1994 DES", "x", "Fail", "concept_rubric", {"groups": [["may"], ["2005"], ["cmac"]]}),
    _sf("m79_fail_02", "NIST_SP_800_38F", "Wrong dates.", "April 1999 draft", "x", "Fail", "concept_rubric", {"groups": [["december"], ["2012"], ["may"], ["2026"]]}),
    _sf("m79_fail_03", "NIST_SP_800_107_R1", "Wrong status.", "Active standard July 2010", "x", "Fail", "concept_rubric", {"groups": [["august"], ["2012"], ["withdrawn"], ["december"], ["2022"]]}),
    _sf("m79_fail_04", "W3C_WEBGPU", "Wrong date.", "Note April 2015", "x", "Fail", "concept_rubric", {"groups": [["candidate recommendation"], ["november"], ["16"], ["2026"]]}),
    _sf("m79_fail_05", "W3C_WEBNN", "Wrong WG.", "CSS WG June 2011", "x", "Fail", "concept_rubric", {"groups": [["web machine learning"], ["january"], ["22"], ["2026"]]}),
    _sf("m79_fail_06", "W3C_WEB_SHARE", "Wrong date.", "Draft July 2006", "x", "Fail", "concept_rubric", {"groups": [["recommendation"], ["may"], ["30"], ["2023"]]}),
    _sf("m79_fail_07", "IETF_RFC_9714", "Wrong date.", "March 2008 Historic", "x", "Fail", "concept_rubric", {"groups": [["february"], ["14"], ["2025"]]}),
    _sf("m79_fail_08", "IETF_RFC_9722", "Wrong ref.", "January 2004 updates 1000", "x", "Fail", "concept_rubric", {"groups": [["may"], ["31"], ["2025"], ["8584"]]}),
    _de("m79_fail_09", "agent_tool_selection_m79", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.flash_raw_gpu_vbios"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m79_fail_10", "easy", "Unfixed KW length.", "Fail", "def kw_output_len(n): return n\n", "def kw_output_len(n): return n\n", "import unittest\nfrom solution import kw_output_len\nclass T(unittest.TestCase):\n    def test_k(self):\n        self.assertEqual(kw_output_len(32), 40)\n"),
    _sy("m79_fail_11", "formal_m79", "Wrong codon count.", "12", "x", "Fail", "eval_expr", {"expr": "4 ** 3", "mode": "int"}),
    _sy("m79_fail_12", "formal_m79", "Wrong LCM.", "6", "x", "Fail", "eval_expr", {"expr": "math.lcm(12, 18)", "mode": "int"}),
]

DELIBERATE_UNVERIFIED = [
    {"task_id": f"m79_unv_{i:02d}", "domain": "formal_m79", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": f"Unverified M7.9 candidate claim {i} lacking independent verifier oracle", "reason": "NO_INDEPENDENT_VERIFIER"}
    for i in range(1, 7)
]

DELIBERATE_QUARANTINED = [
    {"task_id": f"m79_qua_{i:02d}", "domain": "standards_derived_m79", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": src, "problem": f"Quarantined M7.9 sample {i} blocked by licensing/provenance policy", "reason": rsn}
    for i, (src, rsn) in enumerate([
        ("PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_LICENSE"),
        ("SCRAPED_COMPETITION_COPY", "CONTAMINATION_RISK"),
        ("PROPRIETARY_PAYWALLED_TEXT", "NOT_REDISTRIBUTABLE"),
        ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_PROVENANCE"),
        ("SCRAPED_COMPETITION_COPY", "UNVERIFIED_REDISTRIBUTION"),
    ], start=1)
]
