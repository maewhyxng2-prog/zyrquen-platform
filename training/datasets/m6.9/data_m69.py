"""Aggregate M6.9 candidate tasks (120 = 12 SOURCE_FACT + 60 DERIVED_EXAMPLE + 48 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m69_standards import DERIVED_EXAMPLES, SOURCE_FACTS, _de, _sf
from data_m69_synthetic import FORMAL_TASKS, SWE_TASKS, _sw, _sy

CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

# 12 deliberate FAILED audit records (must ALL be rejected by objective verifiers)
DELIBERATE_FAILED = [
    _sf("m69_fail_01", "IETF_RFC_7515", "Wrong JWS parts.", "Only XML tag", "x", "Fail", "concept_rubric", {"groups": [["protected header"], ["payload"], ["signature"], ["base64url"]]}),
    _sf("m69_fail_02", "IETF_RFC_7638", "Wrong RSA order.", "n, kty, e", "x", "Fail", "ordered_seq", {"seq": ["e", "kty", "n"]}),
    _sf("m69_fail_03", "IETF_RFC_8785", "Wrong stream.", "IETF Standards Track 2010", "x", "Fail", "concept_rubric", {"groups": [["june"], ["2020"], ["independent submission"], ["informational"]]}),
    _sf("m69_fail_04", "IETF_RFC_8414", "Wrong suffix.", "/oauth/meta", "x", "Fail", "concept_rubric", {"groups": [["/.well-known/oauth-authorization-server"]]}),
    _sf("m69_fail_05", "IETF_RFC_9126", "Wrong PAR status.", "HTTP 200 ok", "x", "Fail", "concept_rubric", {"groups": [["201"], ["request_uri"], ["expires_in"]]}),
    _sf("m69_fail_06", "IETF_RFC_9068", "Wrong typ.", "JWT", "x", "Fail", "concept_rubric", {"groups": [["at+jwt"]]}),
    _sf("m69_fail_07", "IETF_RFC_7662", "Extra keys when inactive.", '{"active": false, "sub": "leak"}', "x", "Fail", "exact_json", {"exact_type": "dict", "required_keys": ["active"], "exact_keys": True, "key_types": {"active": "bool"}, "equals": {"active": False}}),
    _sf("m69_fail_08", "IETF_RFC_8392", "Wrong CBOR tag.", "99", "x", "Fail", "eval_expr", {"expr": "61", "mode": "int"}),
    _de("m69_fail_09", "agent_tool_selection_m69", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.delete_everything"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m69_fail_10", "easy", "Unfixed JWS split.", "Fail", "def split_jws_compact(t): return tuple(t.split('.'))\n", "def split_jws_compact(t): return tuple(t.split('.'))\n", "import unittest\nfrom solution import split_jws_compact\nclass T(unittest.TestCase):\n    def test_j(self):\n        with self.assertRaises(ValueError): split_jws_compact('a.b')\n"),
    _sy("m69_fail_11", "formal_m69", "Wrong C(14,3).", "120", "x", "Fail", "eval_expr", {"expr": "364", "mode": "int"}),
    _sy("m69_fail_12", "formal_m69", "Wrong C_4.", "10", "x", "Fail", "eval_expr", {"expr": "14", "mode": "int"}),
]

# 6 deliberate UNVERIFIED audit records (no oracle)
DELIBERATE_UNVERIFIED = [
    {
        "task_id": f"m69_unv_{i:02d}",
        "domain": "formal_m69",
        "kind": "reasoning",
        "origin_type": "SYNTHETIC_TASK",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "UNVERIFIED_SYNTHETIC_CLAIM",
        "problem": f"Unverified M6.9 candidate claim {i} lacking independent verifier oracle",
        "reason": "NO_INDEPENDENT_VERIFIER",
    }
    for i in range(1, 7)
]

# 6 deliberate QUARANTINED audit records (licensing/provenance contamination risk)
DELIBERATE_QUARANTINED = [
    {
        "task_id": f"m69_qua_{i:02d}",
        "domain": "standards_derived_m69",
        "kind": "reasoning",
        "origin_type": "SYNTHETIC_TASK",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": src,
        "problem": f"Quarantined M6.9 sample {i} blocked by licensing/provenance policy",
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
