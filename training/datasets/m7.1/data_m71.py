"""Aggregate M7.1 candidate tasks (120 = 12 SOURCE_FACT + 60 DERIVED_EXAMPLE + 48 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m71_standards import DERIVED_EXAMPLES, SOURCE_FACTS, _de, _sf
from data_m71_synthetic import FORMAL_TASKS, SWE_TASKS, _sw, _sy

CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

DELIBERATE_FAILED = [
    _sf("m71_fail_01", "IETF_RFC_9051", "Wrong date.", "January 1999 Experimental", "x", "Fail", "concept_rubric", {"groups": [["august"], ["2021"], ["proposed standard"]]}),
    _sf("m71_fail_02", "IETF_RFC_9142", "Swapped MUST/SHOULD.", "curve25519 is MUST ONLY", "x", "Fail", "concept_rubric", {"groups": [["diffie-hellman-group14-sha256"], ["curve25519-sha256"], ["must"], ["should"]]}),
    _sf("m71_fail_03", "IETF_RFC_9459", "Wrong modes.", "AES-GCM only", "x", "Fail", "concept_rubric", {"groups": [["aes-ctr"], ["aes-cbc"]]}),
    _sf("m71_fail_04", "IETF_RFC_9553", "Wrong type.", "X509Cert", "x", "Fail", "concept_rubric", {"groups": [["card"]]}),
    _sf("m71_fail_05", "IETF_RFC_9568", "Wrong proto.", "UDP 500 10.0.0.1", "x", "Fail", "concept_rubric", {"groups": [["112"], ["224.0.0.18"]]}),
    _sf("m71_fail_06", "IETF_RFC_9578", "Wrong token types.", "0x9999 HMAC", "x", "Fail", "concept_rubric", {"groups": [["0x0001"], ["voprf"], ["0x0002"], ["blind rsa"]]}),
    _sf("m71_fail_07", "IETF_RFC_9597", "Wrong header label.", "42", "x", "Fail", "eval_expr", {"expr": "15", "mode": "int"}),
    _sf("m71_fail_08", "IETF_RFC_9637", "Wrong prefix.", "10.0.0.0/8", "x", "Fail", "concept_rubric", {"groups": [["3fff::/20"]]}),
    _de("m71_fail_09", "agent_tool_selection_m71", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.destroy_ssh"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m71_fail_10", "easy", "Unfixed VRRP MAC.", "Fail", "def vrrp_virtual_mac(v, ipv6=False): return '00-00-5E-00-01-00'\n", "def vrrp_virtual_mac(v, ipv6=False): return '00-00-5E-00-01-00'\n", "import unittest\nfrom solution import vrrp_virtual_mac\nclass T(unittest.TestCase):\n    def test_m(self):\n        self.assertEqual(vrrp_virtual_mac(42), '00-00-5E-00-01-2A')\n"),
    _sy("m71_fail_11", "formal_m71", "Wrong F_3.", "129", "x", "Fail", "eval_expr", {"expr": "2**(2**3) + 1", "mode": "int"}),
    _sy("m71_fail_12", "formal_m71", "Wrong T_8.", "84", "x", "Fail", "eval_expr", {"expr": "math.comb(10, 3)", "mode": "int"}),
]

DELIBERATE_UNVERIFIED = [
    {
        "task_id": f"m71_unv_{i:02d}",
        "domain": "formal_m71",
        "kind": "reasoning",
        "origin_type": "SYNTHETIC_TASK",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "UNVERIFIED_SYNTHETIC_CLAIM",
        "problem": f"Unverified M7.1 candidate claim {i} lacking independent verifier oracle",
        "reason": "NO_INDEPENDENT_VERIFIER",
    }
    for i in range(1, 7)
]

DELIBERATE_QUARANTINED = [
    {
        "task_id": f"m71_qua_{i:02d}",
        "domain": "standards_derived_m71",
        "kind": "reasoning",
        "origin_type": "SYNTHETIC_TASK",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": src,
        "problem": f"Quarantined M7.1 sample {i} blocked by licensing/provenance policy",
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
