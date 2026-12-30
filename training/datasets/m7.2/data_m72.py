"""Aggregate M7.2 candidate tasks (120 = 12 SOURCE_FACT + 60 DERIVED_EXAMPLE + 48 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m72_standards import DERIVED_EXAMPLES, SOURCE_FACTS, _de, _sf
from data_m72_synthetic import FORMAL_TASKS, SWE_TASKS, _sw, _sy

CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

DELIBERATE_FAILED = [
    _sf("m72_fail_01", "IETF_RFC_9640", "Wrong module.", "ietf-legacy-rsa 1998 Experimental", "x", "Fail", "concept_rubric", {"groups": [["october"], ["2024"], ["proposed standard"], ["ietf-crypto-types"]]}),
    _sf("m72_fail_02", "IETF_RFC_9644", "Wrong protocol.", "January 1999 Telnet Informational", "x", "Fail", "concept_rubric", {"groups": [["october"], ["2024"], ["proposed standard"], ["ssh"]]}),
    _sf("m72_fail_03", "IETF_RFC_9683", "Wrong hardware.", "June 2010 Best Current Practice BIOS", "x", "Fail", "concept_rubric", {"groups": [["december"], ["2024"], ["informational"], ["tpm"]]}),
    _sf("m72_fail_04", "IETF_RFC_9569", "Wrong protocol family.", "BGP4+", "x", "Fail", "concept_rubric", {"groups": [["alto"]]}),
    _sf("m72_fail_05", "IETF_RFC_9577", "Wrong HTTP scheme.", "DigestAuth", "x", "Fail", "concept_rubric", {"groups": [["privatetoken"]]}),
    _sf("m72_fail_06", "IETF_RFC_9641", "Wrong module.", "ietf-netconf-old", "x", "Fail", "concept_rubric", {"groups": [["ietf-truststore"]]}),
    _sf("m72_fail_07", "IETF_RFC_9642", "Wrong module.", "ietf-secrets-v0", "x", "Fail", "concept_rubric", {"groups": [["ietf-keystore"]]}),
    _sf("m72_fail_08", "IETF_RFC_9579", "Wrong superseding RFC.", "Still active; replaced by nothing", "x", "Fail", "concept_rubric", {"groups": [["may"], ["2024"], ["informational"], ["9879"]]}),
    _de("m72_fail_09", "agent_tool_selection_m72", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.wipe_tpm_nvram"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m72_fail_10", "easy", "Unfixed port validator.", "Fail", "def is_valid_tcp_port(p): return True\n", "def is_valid_tcp_port(p): return True\n", "import unittest\nfrom solution import is_valid_tcp_port\nclass T(unittest.TestCase):\n    def test_p(self):\n        self.assertFalse(is_valid_tcp_port(70000))\n"),
    _sy("m72_fail_11", "formal_m72", "Wrong D(5).", "45", "x", "Fail", "eval_expr", {"expr": "44", "mode": "int"}),
    _sy("m72_fail_12", "formal_m72", "Wrong C(9,4).", "120", "x", "Fail", "eval_expr", {"expr": "math.comb(9, 4)", "mode": "int"}),
]

DELIBERATE_UNVERIFIED = [
    {
        "task_id": f"m72_unv_{i:02d}",
        "domain": "formal_m72",
        "kind": "reasoning",
        "origin_type": "SYNTHETIC_TASK",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "UNVERIFIED_SYNTHETIC_CLAIM",
        "problem": f"Unverified M7.2 candidate claim {i} lacking independent verifier oracle",
        "reason": "NO_INDEPENDENT_VERIFIER",
    }
    for i in range(1, 7)
]

DELIBERATE_QUARANTINED = [
    {
        "task_id": f"m72_qua_{i:02d}",
        "domain": "standards_derived_m72",
        "kind": "reasoning",
        "origin_type": "SYNTHETIC_TASK",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": src,
        "problem": f"Quarantined M7.2 sample {i} blocked by licensing/provenance policy",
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
