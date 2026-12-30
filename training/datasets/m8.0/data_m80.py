"""Aggregate M8.0 candidate tasks (500 = 50 SOURCE_FACT + 250 DERIVED_EXAMPLE + 200 SYNTHETIC_TASK) & audit cohorts."""
from __future__ import annotations

from data_m80_formal import FORMAL_TASKS
from data_m80_standards_a import DERIVED_EXAMPLES_A, SOURCE_FACTS_A, _de, _sf
from data_m80_standards_b import DERIVED_EXAMPLES_B, SOURCE_FACTS_B
from data_m80_swe import SWE_TASKS, _sw

SOURCE_FACTS = SOURCE_FACTS_A + SOURCE_FACTS_B
DERIVED_EXAMPLES = DERIVED_EXAMPLES_A + DERIVED_EXAMPLES_B
CANDIDATES = SOURCE_FACTS + DERIVED_EXAMPLES + SWE_TASKS + FORMAL_TASKS

def _fail_fm(tid, prob, wrong, expr):
    return {
        "task_id": tid, "domain": "formal_m80", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK",
        "difficulty": "easy", "source_id": "ZYRQUEN_SYNTHETIC_FORMAL", "task_type": "verification_recovery",
        "problem": prob, "target": wrong, "expected_answer": "x", "evaluation_criteria": "Fail",
        "verifier": "eval_expr", "verifier_params": {"expr": expr, "mode": "int"},
    }

DELIBERATE_FAILED = [
    _sf("m80_fail_01", "IETF_RFC_9498", "Wrong.", "June 2015 draft", "x", "Fail", "concept_rubric", {"groups": [["november"], ["2023"], ["informational"]]}),
    _sf("m80_fail_02", "IETF_RFC_9500", "Wrong.", "May 2011 standard", "x", "Fail", "concept_rubric", {"groups": [["december"], ["2023"], ["informational"]]}),
    _sf("m80_fail_03", "IETF_RFC_9528", "Wrong.", "July 2018 historic", "x", "Fail", "concept_rubric", {"groups": [["march"], ["2024"], ["proposed standard"]]}),
    _sf("m80_fail_04", "IETF_RFC_9542", "Wrong.", "BCP 99 August 2012", "x", "Fail", "concept_rubric", {"groups": [["141"], ["april"], ["2024"], ["7042"]]}),
    _sf("m80_fail_05", "IETF_RFC_9580", "Wrong.", "March 2007 draft", "x", "Fail", "concept_rubric", {"groups": [["july"], ["2024"], ["4880"], ["5581"], ["6637"]]}),
    _sf("m80_fail_06", "IETF_RFC_9582", "Wrong.", "January 2010 obsolete", "x", "Fail", "concept_rubric", {"groups": [["may"], ["2024"], ["6482"]]}),
    _sf("m80_fail_07", "IETF_RFC_9605", "Wrong.", "April 2014 historic", "x", "Fail", "concept_rubric", {"groups": [["august"], ["2024"], ["proposed standard"]]}),
    _sf("m80_fail_08", "IETF_RFC_9618", "Wrong.", "January 2009 draft", "x", "Fail", "concept_rubric", {"groups": [["august"], ["2024"], ["5280"]]}),
    _sf("m80_fail_09", "IETF_RFC_9620", "Wrong.", "March 2015 draft", "x", "Fail", "concept_rubric", {"groups": [["september"], ["2024"], ["irtf"], ["8280"]]}),
    _sf("m80_fail_10", "IETF_RFC_9672", "Wrong.", "January 2019 draft", "x", "Fail", "concept_rubric", {"groups": [["december"], ["2024"], ["informational"], ["8110"]]}),
    _sf("m80_fail_11", "NIST_SP_800_38E", "Wrong.", "April 1998 withdrawn", "x", "Fail", "concept_rubric", {"groups": [["january"], ["2010"], ["september"], ["2026"]]}),
    _sf("m80_fail_12", "NIST_SP_800_57_P1_R5", "Wrong.", "June 2009 draft", "x", "Fail", "concept_rubric", {"groups": [["may"], ["2020"], ["rev. 4", "revision 4", "supersedes rev"]]}),
    _sf("m80_fail_13", "NIST_SP_800_63A_4", "Wrong.", "April 2016 draft", "x", "Fail", "concept_rubric", {"groups": [["july"], ["31"], ["2025"]]}),
    _sf("m80_fail_14", "NIST_SP_800_88_R2", "Wrong.", "Active Rev. 0 May 2002", "x", "Fail", "concept_rubric", {"groups": [["september"], ["26"], ["2025"], ["withdraw"]]}),
    _sf("m80_fail_15", "NIST_FIPS_198_1", "Wrong.", "April 1999 active", "x", "Fail", "concept_rubric", {"groups": [["july"], ["2008"], ["800-224"]]}),
    _sf("m80_fail_16", "W3C_WEBRTC_10", "Wrong.", "Draft April 2012", "x", "Fail", "concept_rubric", {"groups": [["recommendation"], ["january"], ["26"], ["2021"]]}),
    _sf("m80_fail_17", "W3C_POINTER_EVENTS_L3", "Wrong.", "Note May 2014", "x", "Fail", "concept_rubric", {"groups": [["recommendation"], ["june"], ["30"], ["2026"], ["level 2"]]}),
    _sf("m80_fail_18", "W3C_WEB_AUDIO_10", "Wrong.", "Draft March 2012", "x", "Fail", "concept_rubric", {"groups": [["june"], ["2021"], ["november"], ["2024"]]}),
    _de("m80_fail_19", "agent_tool_selection_m80", "ZYRQUEN_INTERNAL_LIVE_REPO", "Hallucinated tool.", '{"steps":[{"tool":"workspace.dump_raw_kernel_keystore"}]}', "x", "Fail", "tool_plan", {"must_include": ["workspace.list_files"]}, tt="tool_use_planning"),
    _sw("m80_fail_20", "easy", "Unfixed XTS split.", "Fail", "def split_xts_key(k): return k, k\n", "def split_xts_key(k): return k, k\n", "import unittest\nfrom solution import split_xts_key\nclass T(unittest.TestCase):\n    def test_k(self):\n        self.assertEqual(len(split_xts_key(b'a'*64)[0]), 32)\n"),
    _fail_fm("m80_fail_21", "Wrong C(9,3).", "12", "math.comb(9, 3)"),
    _fail_fm("m80_fail_22", "Wrong P(6,3).", "18", "math.perm(6, 3)"),
    _fail_fm("m80_fail_23", "Wrong gcd(108,162).", "9", "math.gcd(108, 162)"),
    _fail_fm("m80_fail_24", "Wrong lcm(15,20).", "300", "math.lcm(15, 20)"),
    _fail_fm("m80_fail_25", "Wrong 2^7.", "64", "2 ** 7"),
]

DELIBERATE_UNVERIFIED = [
    {"task_id": f"m80_unv_{i:02d}", "domain": "formal_m80", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": "UNVERIFIED_SYNTHETIC_CLAIM", "problem": f"Unverified M8.0 candidate claim {i} lacking independent verifier oracle", "reason": "NO_INDEPENDENT_VERIFIER"}
    for i in range(1, 16)
]

_Q_SPECS = [
    ("PROPRIETARY_PAYWALLED_TEXT", "ALL_RIGHTS_RESERVED"),
    ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_LICENSE"),
    ("SCRAPED_COMPETITION_COPY", "CONTAMINATION_RISK"),
    ("PROPRIETARY_PAYWALLED_TEXT", "NOT_REDISTRIBUTABLE"),
    ("UNKNOWN_BLOG_NO_LICENSE", "MISSING_PROVENANCE"),
]
DELIBERATE_QUARANTINED = [
    {"task_id": f"m80_qua_{i:02d}", "domain": "standards_derived_m80", "kind": "reasoning", "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium", "source_id": src, "problem": f"Quarantined M8.0 sample {i} blocked by licensing/provenance policy", "reason": rsn}
    for i, (src, rsn) in enumerate(_Q_SPECS * 3, start=1)
]
