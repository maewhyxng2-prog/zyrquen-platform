"""Aggregate M7.0 candidate tasks (120 = 12 SOURCE_FACT + 60 DERIVED_EXAMPLE + 48 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m70_standards import DERIVED_EXAMPLES, SOURCE_FACTS, _de, _sf
from data_m70_synthetic import FORMAL_TASKS, SWE_TASKS, _sw, _sy

CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

# 12 deliberate FAILED audit records (must ALL be rejected by objective verifiers)
DELIBERATE_FAILED = [
    _sf("m70_fail_01", "IETF_RFC_7523", "Wrong grant type.", "urn:ietf:wrong:grant", "x", "Fail", "concept_rubric", {"groups": [["urn:ietf:params:oauth:grant-type:jwt-bearer"]]}),
    _sf("m70_fail_02", "IETF_RFC_8174", "Wrong casing rule.", "Lowercase always mandatory", "x", "Fail", "concept_rubric", {"groups": [["all capitals", "uppercase"], ["lowercase", "ordinary"]]}),
    _sf("m70_fail_03", "IETF_RFC_8615", "Wrong obsoleted RFC.", "RFC 2616 /meta", "x", "Fail", "concept_rubric", {"groups": [["5785"], ["/.well-known/"]]}),
    _sf("m70_fail_04", "IETF_RFC_8620", "Reversed JMAP triple.", "callId, arguments, name", "x", "Fail", "ordered_seq", {"seq": ["name", "arguments", "callid"]}),
    _sf("m70_fail_05", "IETF_RFC_8879", "Wrong compression enum order.", "zstd, brotli, zlib", "x", "Fail", "ordered_seq", {"seq": ["zlib", "brotli", "zstd"]}),
    _sf("m70_fail_06", "IETF_RFC_9325", "Wrong BCP.", "BCP 999 RFC 1234", "x", "Fail", "concept_rubric", {"groups": [["bcp 195"], ["7525"]]}),
    _sf("m70_fail_07", "IETF_RFC_9460", "Wrong SvcParamKey order.", "ipv6hint, ech, alpn", "x", "Fail", "ordered_seq", {"seq": ["mandatory", "alpn", "no-default-alpn", "port", "ipv4hint", "ech", "ipv6hint"]}),
    _sf("m70_fail_08", "IETF_RFC_9530", "Wrong active digest.", "md5 only", "x", "Fail", "concept_rubric", {"groups": [["sha-256"], ["sha-512"]]}),
    _de("m70_fail_09", "agent_tool_selection_m70", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.wipe_all_keys"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m70_fail_10", "easy", "Unfixed BCP195 version check.", "Fail", "def is_bcp195_allowed_version(v): return True\n", "def is_bcp195_allowed_version(v): return True\n", "import unittest\nfrom solution import is_bcp195_allowed_version\nclass T(unittest.TestCase):\n    def test_v(self):\n        self.assertFalse(is_bcp195_allowed_version('TLS 1.0'))\n"),
    _sy("m70_fail_11", "formal_m70", "Wrong C(15,4).", "999", "x", "Fail", "eval_expr", {"expr": "math.comb(15, 4)", "mode": "int"}),
    _sy("m70_fail_12", "formal_m70", "Wrong phi(42).", "18", "x", "Fail", "eval_expr", {"expr": "12", "mode": "int"}),
]

# 6 deliberate UNVERIFIED audit records (no oracle)
DELIBERATE_UNVERIFIED = [
    {
        "task_id": f"m70_unv_{i:02d}",
        "domain": "formal_m70",
        "kind": "reasoning",
        "origin_type": "SYNTHETIC_TASK",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": "UNVERIFIED_SYNTHETIC_CLAIM",
        "problem": f"Unverified M7.0 candidate claim {i} lacking independent verifier oracle",
        "reason": "NO_INDEPENDENT_VERIFIER",
    }
    for i in range(1, 7)
]

# 6 deliberate QUARANTINED audit records (licensing/provenance contamination risk)
DELIBERATE_QUARANTINED = [
    {
        "task_id": f"m70_qua_{i:02d}",
        "domain": "standards_derived_m70",
        "kind": "reasoning",
        "origin_type": "SYNTHETIC_TASK",
        "task_type": "verification_recovery",
        "difficulty": "medium",
        "source_id": src,
        "problem": f"Quarantined M7.0 sample {i} blocked by licensing/provenance policy",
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
