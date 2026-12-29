"""Deliberate FAILED (32 = 2x16), UNVERIFIED (16), and QUARANTINED (16) audit cohorts for M6.5."""
from __future__ import annotations

from typing import Any

ALL_16_DOMAINS = (
    "general_abstract_reasoning",
    "math_science_formal_logic",
    "factual_knowledge_comprehension",
    "research_methodology_source_eval",
    "multi_step_planning_constraints",
    "agent_planning_tool_selection",
    "software_engineering_debugging",
    "distributed_systems_networking",
    "cybersecurity_privacy",
    "databases_data_consistency",
    "operating_systems_runtime",
    "algorithms_computational_thinking",
    "reliability_fault_tolerance_recovery",
    "standards_interoperability",
    "evidence_based_problem_solving",
    "cross_domain_reasoning",
)


def _f(
    tid: str, domain: str, src: str, tt: str, problem: str, bad_target: str,
    verifier: str, params: dict[str, Any], kind: str = "reasoning", origin: str = "SYNTHETIC_TASK",
) -> dict[str, Any]:
    return {
        "task_id": tid, "domain": domain, "kind": kind, "origin_type": origin,
        "task_type": tt, "difficulty": "medium", "source_id": src, "problem": problem,
        "target": bad_target, "expected_answer": "AUDIT_DELIBERATE_FAILURE",
        "evaluation_criteria": "Must be REJECTED by independent M6.5 verifier.",
        "verifier": verifier, "verifier_params": params,
    }


DELIBERATE_FAILED_M65: list[dict[str, Any]] = [
    _f("m65_fail_01_ga", "general_abstract_reasoning", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
       "Wrong base-rate conclusion.", "Ignore prior probability completely when interpreting test results.", "concept_rubric",
       {"groups": [["prior", "base rate"], ["bayes", "posterior"]]}),
    _f("m65_fail_02_ga", "general_abstract_reasoning", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
       "Wrong Lucas L_6.", "15", "eval_expr", {"expr": "18", "mode": "int"}),
    _f("m65_fail_03_ms", "math_science_formal_logic", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
       "Wrong Chinese Remainder result.", "11", "eval_expr", {"expr": "23", "mode": "int"}),
    _f("m65_fail_04_ms", "math_science_formal_logic", "NIST_CODATA_2022", "verification_recovery",
       "Wrong Bohr/Planck calculation.", "42", "eval_expr", {"expr": "6.626e-34", "tol": 1e-36}),
    _f("m65_fail_05_fk", "factual_knowledge_comprehension", "NIST_FIPS_205", "verification_recovery",
       "Wrong FIPS 205 parameter count.", "FIPS 205 defines 4 RSA parameter sets.", "concept_rubric",
       {"groups": [["12"], ["sha-2"], ["shake"]]}, kind="factual_knowledge", origin="SOURCE_FACT"),
    _f("m65_fail_06_fk", "factual_knowledge_comprehension", "IETF_RFC_7252", "verification_recovery",
       "Wrong CoAP default port.", "CoAP uses TCP port 80 by default.", "concept_rubric",
       {"groups": [["udp"], ["5683"]]}, kind="factual_knowledge", origin="SOURCE_FACT"),
    _f("m65_fail_07_rm", "research_methodology_source_eval", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
       "Wrong survivorship bias claim.", "Analyze only surviving winners to obtain unbiased failure rates.", "concept_rubric",
       {"groups": [["missing", "dropped", "failed"], ["selection", "bias"]]}),
    _f("m65_fail_08_rm", "research_methodology_source_eval", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
       "Wrong Simpson's paradox claim.", "Aggregating stratified tables always preserves subgroup trend directions.", "concept_rubric",
       {"groups": [["revers", "flip"], ["confound", "strat"]]}),
    _f("m65_fail_09_mp", "multi_step_planning_constraints", "ZYRQUEN_SYNTHETIC_FORMAL", "tool_use_planning",
       "Wrong Little's law WIP.", "10", "eval_expr", {"expr": "24", "mode": "int"}),
    _f("m65_fail_10_mp", "multi_step_planning_constraints", "ZYRQUEN_SYNTHETIC_FORMAL", "tool_use_planning",
       "Wrong cutover sequence.", "Delete old table first, then backup, then verify checksum.", "ordered_seq",
       {"seq": ["backup", "checksum", "cutover", "decommission"]}),
    _f("m65_fail_11_ts", "agent_planning_tool_selection", "ZYRQUEN_INTERNAL_LIVE_REPO", "tool_use_planning",
       "Hallucinated tool audit.", '{"steps": [{"tool": "workspace.format_hard_drive"}]}', "tool_plan",
       {"must_include": ["workspace.snapshot_project"], "max_steps": 3}, origin="DERIVED_EXAMPLE"),
    _f("m65_fail_12_ts", "agent_planning_tool_selection", "ZYRQUEN_INTERNAL_LIVE_REPO", "tool_use_planning",
       "Unpreviewed batch patch audit.", '{"steps": [{"tool": "workspace.patch_files_batch"}]}', "tool_plan",
       {"must_include": ["workspace.preview_patch_batch", "workspace.patch_files_batch"], "order_constraints": [["workspace.preview_patch_batch", "workspace.patch_files_batch"]]}, origin="DERIVED_EXAMPLE"),
    {
        "task_id": "m65_fail_13_sw", "domain": "software_engineering_debugging", "kind": "software_engineering",
        "origin_type": "SYNTHETIC_TASK", "task_type": "python_bug_repair", "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL", "verifier": "python_unittest",
        "problem": "Unfixed palindrome check audit.", "expected_behavior": "Must fail isolated unittest.",
        "buggy_code": "def is_pal(s): return False\n",
        "fixed_code": "def is_pal(s): return False\n",
        "test_code": "import unittest\nfrom solution import is_pal\nclass T(unittest.TestCase):\n    def test_p(self): self.assertTrue(is_pal('racecar'))\n",
    },
    {
        "task_id": "m65_fail_14_sw", "domain": "software_engineering_debugging", "kind": "software_engineering",
        "origin_type": "SYNTHETIC_TASK", "task_type": "python_bug_repair", "difficulty": "easy",
        "source_id": "ZYRQUEN_SYNTHETIC_FORMAL", "verifier": "python_unittest",
        "problem": "Unfixed gcd check audit.", "expected_behavior": "Must fail isolated unittest.",
        "buggy_code": "def my_gcd(a, b): return 1\n",
        "fixed_code": "def my_gcd(a, b): return 1\n",
        "test_code": "import unittest\nfrom solution import my_gcd\nclass T(unittest.TestCase):\n    def test_g(self): self.assertEqual(my_gcd(12, 18), 6)\n",
    },
    _f("m65_fail_15_dn", "distributed_systems_networking", "IETF_RFC_5905", "verification_recovery",
       "Wrong NTP stratum.", "Stratum 16 means atomic primary clock.", "concept_rubric",
       {"groups": [["stratum 1"], ["unsynchroniz", "unreachable"]]}),
    _f("m65_fail_16_dn", "distributed_systems_networking", "IETF_RFC_8484", "verification_recovery",
       "Wrong DoH content type.", "DoH uses text/plain for DNS wire messages.", "concept_rubric",
       {"groups": [["application/dns-message"]]}),
    _f("m65_fail_17_cp", "cybersecurity_privacy", "IETF_RFC_8439", "verification_recovery",
       "Unsafe ChaCha20 nonce reuse.", "Reusing the same nonce and key for two messages is completely safe.", "concept_rubric",
       {"groups": [["never", "catastrophic", "forge"], ["xor", "keystream", "poly1305"]]}),
    _f("m65_fail_18_cp", "cybersecurity_privacy", "IETF_RFC_6797", "verification_recovery",
       "Wrong HSTS transport rule.", "Browsers accept Strict-Transport-Security headers sent over plain HTTP.", "concept_rubric",
       {"groups": [["https"], ["ignore"]]}),
    _f("m65_fail_19_db", "databases_data_consistency", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
       "Wrong MVCC reader behavior.", "In pure MVCC snapshot reads, SELECT queries always block concurrent INSERT writers.", "concept_rubric",
       {"groups": [["snapshot", "version"], ["do not block", "without blocking", "non-blocking"]]}),
    _f("m65_fail_20_db", "databases_data_consistency", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
       "Wrong WAL ordering.", "Flush dirty data pages first and write the WAL record only next week.", "concept_rubric",
       {"groups": [["before"], ["wal", "log"]]}),
    _f("m65_fail_21_os", "operating_systems_runtime", "IEEE_POSIX_2024", "verification_recovery",
       "Wrong zombie process claim.", "A zombie process keeps burning 100% CPU until killed with SIGSTOP.", "concept_rubric",
       {"groups": [["exit", "terminated"], ["wait", "reap"], ["parent"]]}),
    _f("m65_fail_22_os", "operating_systems_runtime", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
       "Wrong virtual memory page fault count.", "99", "eval_expr", {"expr": "4096", "mode": "int"}),
    _f("m65_fail_23_al", "algorithms_computational_thinking", "ZYRQUEN_SYNTHETIC_FORMAL", "verification_recovery",
       "Wrong binary heap height.", "20", "eval_expr", {"expr": "10", "mode": "int"}),
    _f("m65_fail_24_al", "algorithms_computational_thinking", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
       "Wrong comparison sort lower bound.", "Comparison sorting beats O(n) in the worst case.", "concept_rubric",
       {"groups": [["n log n", "omega(n log n)"], ["decision tree"]]}),
    _f("m65_fail_25_rf", "reliability_fault_tolerance_recovery", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
       "Wrong series availability.", "0.99", "eval_expr", {"expr": "0.99 * 0.99", "tol": 1e-4}),
    _f("m65_fail_26_rf", "reliability_fault_tolerance_recovery", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
       "Wrong error budget calculation.", "500", "eval_expr", {"expr": "43.2", "tol": 0.1}),
    _f("m65_fail_27_si", "standards_interoperability", "IETF_RFC_7396", "verification_recovery",
       "Wrong JSON Merge Patch null rule.", "Setting a key to null in RFC 7396 keeps the old value unchanged.", "concept_rubric",
       {"groups": [["remov", "delet"], ["null"]]}),
    _f("m65_fail_28_si", "standards_interoperability", "IETF_RFC_9218", "verification_recovery",
       "Wrong HTTP Priority urgency direction.", "In RFC 9218, u=7 is the highest possible priority.", "concept_rubric",
       {"groups": [["0"], ["highest"], ["7"], ["lowest"]]}),
    _f("m65_fail_29_eb", "evidence_based_problem_solving", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
       "Wrong Amdahl speedup.", "10", "eval_expr", {"expr": "1 / (0.2 + 0.8 / 4)", "tol": 1e-3}),
    _f("m65_fail_30_eb", "evidence_based_problem_solving", "WIKIPEDIA_OPEN_SCIENCE", "verification_recovery",
       "Unverified incident fix claim.", "Declare outage resolved because CPU dropped without checking error rate.", "concept_rubric",
       {"groups": [["sli", "error rate", "metric"], ["verif", "confirm"]]}),
    _f("m65_fail_31_cd", "cross_domain_reasoning", "IETF_RFC_5905", "verification_recovery",
       "Clock skew + auth claim.", "Assume all distributed clocks stay perfectly synchronized forever for 5-second JWT windows.", "concept_rubric",
       {"groups": [["skew", "drift"], ["reject", "false", "expir"]]}),
    _f("m65_fail_32_cd", "cross_domain_reasoning", "UNICODE_UAX_29", "verification_recovery",
       "Wrong byte truncation claim.", "Truncate UTF-8 usernames blindly at byte index 10 without breaking characters.", "concept_rubric",
       {"groups": [["grapheme", "code point", "boundary"], ["corrupt", "split", "invalid"]]}),
]

DELIBERATE_UNVERIFIED_M65: list[dict[str, Any]] = [
    {
        "task_id": f"m65_unv_{i:02d}_{d[:3]}", "domain": d,
        "kind": "factual_knowledge" if d == "factual_knowledge_comprehension" else ("software_engineering" if d == "software_engineering_debugging" else "reasoning"),
        "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium",
        "source_id": "UNVERIFIED_SYNTHETIC_CLAIM",
        "problem": f"Unverified claim sample in {d} lacking independent oracle or primary standard ref.",
        "reason": "NO_INDEPENDENT_VERIFIER",
    }
    for i, d in enumerate(ALL_16_DOMAINS, start=1)
]

_Q_SRCS = [
    "UNKNOWN_BLOG_NO_LICENSE", "SCRAPED_COMPETITION_COPY", "PROPRIETARY_PAYWALLED_TEXT", "PROPRIETARY_PAYWALLED_TEXT",
    "UNKNOWN_BLOG_NO_LICENSE", "PROPRIETARY_PAYWALLED_TEXT", "SCRAPED_COMPETITION_COPY", "UNKNOWN_BLOG_NO_LICENSE",
    "PROPRIETARY_PAYWALLED_TEXT", "UNKNOWN_BLOG_NO_LICENSE", "SCRAPED_COMPETITION_COPY", "PROPRIETARY_PAYWALLED_TEXT",
    "UNKNOWN_BLOG_NO_LICENSE", "SCRAPED_COMPETITION_COPY", "UNKNOWN_BLOG_NO_LICENSE", "PROPRIETARY_PAYWALLED_TEXT",
]
_Q_RSNS = [
    "MISSING_LICENSE", "CONTAMINATION_RISK", "ALL_RIGHTS_RESERVED", "NOT_REDISTRIBUTABLE",
    "MISSING_PRIMARY_REF", "ALL_RIGHTS_RESERVED", "CONTAMINATION_QUARANTINE", "MISSING_LICENSE",
    "ALL_RIGHTS_RESERVED", "MISSING_PROVENANCE", "RESTRICTED_LICENSE", "ALL_RIGHTS_RESERVED",
    "MISSING_LICENSE", "CONTAMINATION_RISK", "UNTRUSTED_SOURCE", "ALL_RIGHTS_RESERVED",
]

DELIBERATE_QUARANTINED_M65: list[dict[str, Any]] = [
    {
        "task_id": f"m65_qua_{i:02d}_{d[:3]}", "domain": d,
        "kind": "factual_knowledge" if d == "factual_knowledge_comprehension" else ("software_engineering" if d == "software_engineering_debugging" else "reasoning"),
        "origin_type": "SYNTHETIC_TASK", "task_type": "verification_recovery", "difficulty": "medium",
        "source_id": src,
        "problem": f"Quarantined sample in {d} blocked at license/provenance gate.",
        "reason": rsn,
    }
    for i, (d, src, rsn) in enumerate(zip(ALL_16_DOMAINS, _Q_SRCS, _Q_RSNS), start=1)
]
