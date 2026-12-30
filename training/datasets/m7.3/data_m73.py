"""Aggregate M7.3 candidate tasks (120 = 12 SOURCE_FACT + 60 DERIVED_EXAMPLE + 48 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m73_standards import DERIVED_EXAMPLES, SOURCE_FACTS, _de, _sf
from data_m73_synthetic import FORMAL_TASKS, SWE_TASKS, _sw, _sy

CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

DELIBERATE_FAILED = [
    _sf("m73_fail_01", "NIST_SP_800_53_R5", "Wrong release.", "Release 1.0 January 1998 no controls", "x", "Fail", "concept_rubric", {"groups": [["5.2.0"], ["2025"], ["sa-15(13)"], ["sa-24"], ["si-02(07)"]]}),
    _sf("m73_fail_02", "NIST_SP_800_193", "Wrong pillars.", "Archive and Delete only 1999", "x", "Fail", "concept_rubric", {"groups": [["may"], ["2018"], ["protect"], ["detect"], ["recover"]]}),
    _sf("m73_fail_03", "NIST_SP_800_218_SSDF", "Wrong groups.", "AA BB CC DD 2005", "x", "Fail", "concept_rubric", {"groups": [["february"], ["2022"], ["po"], ["ps"], ["pw"], ["rv"]]}),
    _sf("m73_fail_04", "NIST_FIPS_197_UPD1", "Wrong block size.", "64-bit block from 1990", "x", "Fail", "concept_rubric", {"groups": [["2001"], ["2023"], ["128"]]}),
    _sf("m73_fail_05", "NIST_FIPS_186_5", "Wrong algo.", "MD4 only 1995", "x", "Fail", "concept_rubric", {"groups": [["february"], ["2023"], ["eddsa"], ["dsa"]]}),
    _sf("m73_fail_06", "W3C_WEBCRYPTO_10", "Wrong status.", "Draft July 1999", "x", "Fail", "concept_rubric", {"groups": [["recommendation"], ["january"], ["2017"]]}),
    _sf("m73_fail_07", "W3C_REPORTING_API", "Wrong MIME.", "text/plain", "x", "Fail", "concept_rubric", {"groups": [["application/reports+json"]]}),
    _sf("m73_fail_08", "IETF_RFC_9879", "Wrong obsoleted RFC.", "Obsoletes RFC 1234 in March 2010", "x", "Fail", "concept_rubric", {"groups": [["september"], ["2025"], ["informational"], ["9579"]]}),
    _de("m73_fail_09", "agent_tool_selection_m73", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.flash_uefi_firmware"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m73_fail_10", "easy", "Unfixed AES rounds.", "Fail", "def aes_round_count(k): return 8\n", "def aes_round_count(k): return 8\n", "import unittest\nfrom solution import aes_round_count\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(aes_round_count(256), 14)\n"),
    _sy("m73_fail_11", "formal_m73", "Wrong Raft quorum.", "2", "x", "Fail", "eval_expr", {"expr": "5 // 2 + 1", "mode": "int"}),
    _sy("m73_fail_12", "formal_m73", "Wrong VLAN count.", "4096", "x", "Fail", "eval_expr", {"expr": "2**12 - 2", "mode": "int"}),
]

DELIBERATE_UNVERIFIED = [
    {
        "task_id": f"m73_unv_{i:02d}",
        "domain": "formal_m73",
        "kind": "reasoning",
        "origin_type": "SYNTHETIC_TASK",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "UNVERIFIED_SYNTHETIC_CLAIM",
        "problem": f"Unverified M7.3 candidate claim {i} lacking independent verifier oracle",
        "reason": "NO_INDEPENDENT_VERIFIER",
    }
    for i in range(1, 7)
]

DELIBERATE_QUARANTINED = [
    {
        "task_id": f"m73_qua_{i:02d}",
        "domain": "standards_derived_m73",
        "kind": "reasoning",
        "origin_type": "SYNTHETIC_TASK",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": src,
        "problem": f"Quarantined M7.3 sample {i} blocked by licensing/provenance policy",
        "reason": rsn,
    }
    for i, (src, rsn) in enumerate(
        [
            ("PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
            ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_LICENSE"),
            ("SCRAPED_COMPETITION_COPY", "CONTAMINATION_RISK"),
            ("PROPRIETARY_PAYWALLED_TEXT", "NOT_REDISTRIBUTABLE"),
            ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_PROVENANCE"),
            ("SCRAPED_COMPETITION_COPY", "UNVERIFIED_REDISTRIBUTION"),
        ],
        start=1,
    )
]
