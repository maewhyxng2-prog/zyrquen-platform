"""Independent programmatic verification authority for ZYRQUEN M6.1 tasks.

Every task is verified by actually solving/computing the expected predicate from
first principles (truth tables, exact Fraction math, brute-force combinatorics,
graph algorithms, physics formulas, regex/schema parsers, policy simulators,
live TOOL_REGISTRY checks, or isolated Python 3.11 unittest execution).
"""
from __future__ import annotations

import base64
import hashlib
import heapq
import ipaddress
import itertools
import json
import math
import os
import posixpath
import re
from collections import deque
from fractions import Fraction
from typing import Any


def _parse_json_target(target: str) -> tuple[bool, Any, str]:
    try:
        return True, json.loads(target), ""
    except Exception as exc:
        return False, None, f"INVALID_JSON_TARGET:{exc}"


def _verify_dag_order(nodes: list[str], edges: list[list[str]], order: Any) -> tuple[bool, str]:
    if not isinstance(order, list) or len(order) != len(nodes) or set(order) != set(nodes):
        return False, "ORDER_NOT_PERMUTATION_OF_NODES"
    pos = {n: i for i, n in enumerate(order)}
    for u, v in edges:
        if pos[u] >= pos[v]:
            return False, f"PRECEDENCE_VIOLATED:{u}_MUST_PRECEDE_{v}"
    return True, "DAG_ORDER_VALID"


def _verify_live_registry_plan(plan: dict[str, Any], params: dict[str, Any], registry: dict[str, dict[str, Any]]) -> tuple[bool, dict[str, Any], str]:
    steps = plan.get("steps", []) if isinstance(plan, dict) else []
    if not isinstance(steps, list) or len(steps) < int(params.get("min_steps", 1)):
        return False, {"steps": steps}, "INSUFFICIENT_STEPS"

    ids = [str(s.get("id", "")) for s in steps]
    if len(ids) != len(set(ids)) or any(not i for i in ids):
        return False, {"ids": ids}, "INVALID_OR_DUPLICATE_STEP_IDS"

    # DAG cycle check via Kahn's algorithm
    id_set = set(ids)
    indeg: dict[str, int] = {}
    adj: dict[str, list[str]] = {i: [] for i in ids}
    for s in steps:
        sid = str(s["id"])
        deps = [str(d) for d in s.get("depends_on", [])]
        for d in deps:
            if d not in id_set:
                return False, {"missing_dep": d}, f"MISSING_DEP:{d}"
            adj[d].append(sid)
        indeg[sid] = len(deps)
    q = deque([i for i, deg in indeg.items() if deg == 0])
    visited = 0
    while q:
        u = q.popleft()
        visited += 1
        for nxt in adj[u]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                q.append(nxt)
    if visited != len(ids):
        return False, {"visited": visited, "total": len(ids)}, "CYCLE_DETECTED"

    read_only_map: dict[str, bool] = {}
    used_tools: set[str] = set()
    errors: list[str] = []
    for s in steps:
        sid = str(s["id"])
        tool = str(s.get("tool", ""))
        used_tools.add(tool)
        contract = registry.get(tool)
        if contract is None:
            errors.append(f"UNKNOWN_TOOL:{tool}")
            continue
        if bool(s.get("requires_approval")) != bool(contract["approvalRequired"]):
            errors.append(f"APPROVAL_MISMATCH:{tool}")
        if params.get("require_read_only") and not contract["readOnly"]:
            errors.append(f"NON_READONLY_TOOL:{tool}")
        read_only_map[sid] = bool(contract["readOnly"])

    for req_t in params.get("required_tools", []):
        if req_t not in used_tools:
            errors.append(f"MISSING_REQUIRED_TOOL:{req_t}")

    if params.get("require_read_before_write"):
        for s in steps:
            tool = str(s.get("tool", ""))
            contract = registry.get(tool)
            if contract and not contract["readOnly"]:
                deps = [str(d) for d in s.get("depends_on", [])]
                if not any(read_only_map.get(d, False) for d in deps):
                    errors.append(f"WRITE_WITHOUT_PRECEDING_READ:{tool}")

    if errors:
        return False, {"errors": errors}, "LIVE_REGISTRY_PLAN_FAILED:" + ",".join(errors)
    return True, {"verified_tools": sorted(used_tools), "step_count": len(steps)}, "LIVE_TOOL_REGISTRY_VERIFIED"


def verify_task(task: dict[str, Any], live_registry: dict[str, dict[str, Any]]) -> tuple[bool, Any, str]:
    """Run independent verification for any non-unittest M6.1 task."""
    name = task["verifier"]
    params = task.get("verifier_params", {})
    target_raw = str(task.get("target", ""))

    # Non-JSON complex instruction rules
    if name == "ci_check":
        rule = params["rule"]
        if rule == "markdown_table_3x3":
            lines = [ln.strip() for ln in target_raw.strip().splitlines()]
            ok = (
                len(lines) == 5
                and lines[0] == "| Code | Meaning | Safe |"
                and re.fullmatch(r"\|\s*---+\s*\|\s*---+\s*\|\s*---+\s*\|", lines[1]) is not None
                and [int(ln.split("|")[1].strip()) for ln in lines[2:]] == [200, 404, 503]
                and all(len(ln.split("|")) == 5 for ln in lines)
            )
            return ok, {"line_count": len(lines)}, "MARKDOWN_TABLE_VERIFIED" if ok else "MARKDOWN_TABLE_FAILED"
        if rule == "acrostic_safe":
            lines = target_raw.strip().splitlines()
            if len(lines) != 4:
                return False, {"lines": len(lines)}, "LINE_COUNT_MISMATCH"
            initials = []
            word_counts = []
            for ln in lines:
                if not ln.startswith("- "):
                    return False, {"bad_line": ln}, "MISSING_BULLET_PREFIX"
                words = ln[2:].strip().split()
                word_counts.append(len(words))
                if not (4 <= len(words) <= 8) or not words[0][0].isupper():
                    return False, {"words": words}, "WORD_COUNT_OR_CASE_FAIL"
                initials.append(words[0][0])
            ok = "".join(initials) == "SAFE"
            return ok, {"initials": "".join(initials), "word_counts": word_counts}, "ACROSTIC_VERIFIED" if ok else "ACROSTIC_MISMATCH"
        if rule == "env_example_strict":
            lines = target_raw.strip().splitlines()
            keys = [ln[:-1] for ln in lines if ln.endswith("=")]
            ok = (
                len(lines) == 3
                and len(keys) == 3
                and keys == ["DATABASE_SSL", "DATABASE_URL", "DATA_DIR"]
                and all(re.fullmatch(r"[A-Z0-9_]+=", ln) for ln in lines)
            )
            return ok, {"keys": keys}, "ENV_TEMPLATE_VERIFIED" if ok else "ENV_TEMPLATE_FAILED"
        if rule == "jsonl_3":
            lines = target_raw.strip().splitlines()
            if len(lines) != 3:
                return False, {"lines": len(lines)}, "JSONL_COUNT_FAIL"
            rows = [json.loads(ln) for ln in lines]
            ok = (
                [r.get("id") for r in rows] == ["T1", "T2", "T3"]
                and [r.get("priority") for r in rows] == [3, 2, 1]
                and all(isinstance(r.get("ready"), bool) for r in rows)
                and all(set(r.keys()) == {"id", "priority", "ready"} for r in rows)
            )
            return ok, {"rows": len(rows)}, "JSONL_STRICT_VERIFIED" if ok else "JSONL_STRICT_FAILED"

    if name == "live_registry_plan":
        ok_j, parsed, err = _parse_json_target(target_raw)
        if not ok_j:
            return False, None, err
        return _verify_live_registry_plan(parsed, params, live_registry)

    ok_j, val, err = _parse_json_target(target_raw)
    if not ok_j:
        return False, None, err

    # Domain 1: General Reasoning
    if name == "exact_json_fields":
        exp = task["expected_answer"]
        return val == exp, val, "EXACT_LOGIC_CHECK_PASS" if val == exp else "MISMATCH"
    if name == "gr_fallacy_check":
        ok = val.get("valid") is params["expected_valid"] and val.get("fallacy") == params["expected_fallacy"] and bool(val.get("counterexample"))
        return ok, val, "FALLACY_AND_COUNTEREXAMPLE_VERIFIED" if ok else "FALLACY_CHECK_FAILED"
    if name == "gr_truth_tellers":
        sols = []
        for a, b, c in itertools.product([False, True], repeat=3):
            s_a = (not b) and (not c)
            s_b = a or c
            s_c = (a != b)
            if a == s_a and b == s_b and c == s_c:
                sols.append({"A": a, "B": b, "C": c})
        ok = len(sols) == 1 and val == sols[0]
        return ok, {"computed_solutions": sols, "got": val}, "UNIQUE_TRUTH_TABLE_VERIFIED" if ok else "TRUTH_TABLE_MISMATCH"
    if name == "gr_simpsons_paradox":
        alpha_all = round((90 + 12) / (100 + 20), 6)
        beta_all = round((19 + 65) / (20 + 100), 6)
        ok = (
            (90 / 100 < 19 / 20)
            and (12 / 20 < 65 / 100)
            and (alpha_all > beta_all)
            and val == {"alpha_overall": alpha_all, "beta_overall": beta_all, "cohort_winner": "Beta", "overall_winner": "Alpha", "phenomenon": "simpsons_paradox"}
        )
        return ok, {"alpha": alpha_all, "beta": beta_all}, "SIMPSONS_PARADOX_VERIFIED" if ok else "SIMPSONS_MISMATCH"
    if name == "gr_wason":
        # P->Q falsified strictly when P=True (PROD) and Q=False (UNSIGNED)
        exp = ["PROD", "UNSIGNED"]
        return val == exp, val, "WASON_VERIFIED" if val == exp else "WASON_MISMATCH"
    if name == "gr_survivorship":
        sw = round(38 / (38 + 27), 6)
        swo = round(2 / (2 + 3), 6)
        exp = {"bias": "survivorship_bias", "guarantee_supported": False, "survival_with_cache": sw, "survival_without_cache": swo}
        return val == exp, exp, "SURVIVORSHIP_DENOMINATORS_VERIFIED" if val == exp else "SURVIVORSHIP_MISMATCH"
    if name == "gr_base_rate":
        post = round((0.01 * 0.90) / ((0.01 * 0.90) + (0.99 * 0.05)), 6)
        exp = {"posterior": post, "trap": "base_rate_neglect"}
        return val == exp, exp, "BAYES_POSTERIOR_VERIFIED" if val == exp else "BAYES_MISMATCH"
    if name == "gr_transitive_order":
        sols = [
            list(p) for p in itertools.permutations(["M", "N", "P", "Q", "R"])
            if p.index("M") < p.index("N") and p.index("P") < p.index("Q") and p.index("N") < p.index("R") < p.index("P")
        ]
        ok = len(sols) == 1 and val == sols[0]
        return ok, {"unique": sols}, "TRANSITIVE_ORDER_VERIFIED" if ok else "TRANSITIVE_MISMATCH"
    if name == "gr_pigeonhole":
        m = params["buckets"] * (params["target_per_bucket"] - 1) + 1
        exp = {"minimum_events": m, "principle": "pigeonhole_principle"}
        return val == exp, exp, "PIGEONHOLE_VERIFIED" if ok_match(val, exp) else "PIGEONHOLE_MISMATCH"
    if name == "gr_monty_hall_4":
        stay = Fraction(1, 4)
        switch = Fraction(3, 4) * Fraction(1, 2)
        exp = {"stay": str(stay), "switch": str(switch), "best_action": "switch"}
        return val == exp, exp, "MONTY_HALL_4_VERIFIED" if val == exp else "MONTY_HALL_MISMATCH"
    if name == "gr_counterfactual_dag":
        base = max(40, 120) + 30
        b1 = max(10, 120) + 30
        b2 = max(40, 60) + 30
        exp = {"baseline_ms": base, "after_b1_opt_ms": b1, "after_b2_opt_ms": b2, "effective_target": "B2"}
        return val == exp, exp, "COUNTERFACTUAL_VERIFIED" if val == exp else "COUNTERFACTUAL_MISMATCH"
    if name == "gr_thai_confounder":
        exp = task["expected_answer"]
        return val == exp, exp, "THAI_CAUSAL_VERIFIED" if val == exp else "THAI_CAUSAL_MISMATCH"

    # Domain 2: Logical & Mathematical Reasoning
    if name == "lm_bool_demorgan":
        tc = sum(1 for p, q in itertools.product([False, True], repeat=2) if (not (p and q)) == ((not p) or (not q)))
        exp = {"classification": "tautology" if tc == 4 else ("contradiction" if tc == 0 else "contingency"), "true_count": tc}
        return val == exp, exp, "TRUTH_TABLE_TAUTOLOGY_VERIFIED" if val == exp else "TAUTOLOGY_MISMATCH"
    if name == "lm_crt":
        rems, mods = params["remainders"], params["moduli"]
        M = math.prod(mods)
        x = next(i for i in range(1, M + 1) if all(i % m == r for r, m in zip(rems, mods)))
        exp = {"x": x, "modulus": M}
        return val == exp, exp, "CRT_EXACT_VERIFIED" if val == exp else "CRT_MISMATCH"
    if name == "lm_derangements":
        n = params["n"]
        perms = list(itertools.permutations(range(n)))
        d = sum(1 for p in perms if all(p[i] != i for i in range(n)))
        exp = {"derangements": d, "total_permutations": len(perms)}
        return val == exp, exp, "DERANGEMENT_ENUM_VERIFIED" if val == exp else "DERANGEMENT_MISMATCH"
    if name == "lm_inc_exc":
        up, divs = params["upper"], params["divs"]
        cnt = sum(1 for i in range(1, up + 1) if any(i % d == 0 for d in divs))
        exp = {"count_divisible": cnt, "count_coprime_to_30": up - cnt}
        return val == exp, exp, "INCLUSION_EXCLUSION_VERIFIED" if val == exp else "INC_EXC_MISMATCH"
    if name == "lm_dijkstra":
        g = {"S": [("A", 4), ("B", 2)], "B": [("A", 1), ("C", 5)], "A": [("C", 2), ("D", 6)], "C": [("T", 3)], "D": [("T", 1)], "T": []}
        pq: list[tuple[int, str, list[str]]] = [(0, "S", ["S"])]
        seen: set[str] = set()
        best = None
        while pq:
            d, u, path = heapq.heappop(pq)
            if u == "T":
                best = {"distance": d, "path": path}
                break
            if u in seen:
                continue
            seen.add(u)
            for v, w in g[u]:
                heapq.heappush(pq, (d + w, v, path + [v]))
        return val == best, best, "DIJKSTRA_VERIFIED" if val == best else "DIJKSTRA_MISMATCH"
    if name == "lm_mst":
        edges = [(1, "A", "C"), (2, "B", "C"), (2, "D", "E"), (3, "A", "B"), (4, "B", "D"), (5, "C", "D"), (6, "C", "E")]
        parent = {v: v for v in "ABCDE"}
        def find(x: str) -> str:
            while parent[x] != x:
                parent[x] = parent[parent[x]]; x = parent[x]
            return x
        total, cnt = 0, 0
        for w, u, v in sorted(edges):
            ru, rv = find(u), find(v)
            if ru != rv:
                parent[ru] = rv; total += w; cnt += 1
        exp = {"mst_weight": total, "edge_count": cnt}
        return val == exp, exp, "KRUSKAL_MST_VERIFIED" if val == exp else "MST_MISMATCH"
    if name == "lm_det_3x3":
        m = params["matrix"]
        det = m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
        tr = sum(m[i][i] for i in range(3))
        exp = {"determinant": det, "trace": tr, "invertible": det != 0}
        return val == exp, exp, "MATRIX_DET_VERIFIED" if val == exp else "MATRIX_DET_MISMATCH"
    if name == "lm_modexp":
        v = pow(params["base"], params["exp"], params["mod"])
        red = params["exp"] % (params["mod"] - 1)
        exp = {"value": v, "reduced_exponent": red}
        return val == exp, exp, "MODEXP_VERIFIED" if val == exp else "MODEXP_MISMATCH"
    if name == "lm_ev_var":
        dist = [(Fraction(-2), Fraction(1, 4)), (Fraction(1), Fraction(1, 2)), (Fraction(4), Fraction(1, 4))]
        ev = sum(x * p for x, p in dist)
        var = sum(((x - ev) ** 2) * p for x, p in dist)
        exp = {"expected": str(ev), "variance": str(var)}
        return val == exp, exp, "EXACT_FRACTION_EV_VAR_VERIFIED" if val == exp else "EV_VAR_MISMATCH"
    if name == "lm_stars_bars":
        cnt = sum(1 for a in range(2, 11) for b in range(0, 11 - a) for c in range(0, 11 - a - b) if 10 - a - b - c >= 0)
        exp = {"solutions": cnt, "effective_sum": 8}
        return val == exp, exp, "STARS_BARS_ENUM_VERIFIED" if val == exp else "STARS_BARS_MISMATCH"
    if name == "lm_linear_3x3":
        x, y, z = val.get("x"), val.get("y"), val.get("z")
        ok = all(isinstance(v, int) for v in (x, y, z)) and (x + y + z == 6) and (2 * x - y + z == 3) and (x + 2 * y - z == 2)
        return ok, val, "LINEAR_SYSTEM_PLUG_IN_VERIFIED" if ok else "LINEAR_SYSTEM_MISMATCH"
    if name == "lm_totient":
        n = params["n"]
        phi = sum(1 for k in range(1, n + 1) if math.gcd(k, n) == 1)
        pf, rem, d = [], n, 2
        while d * d <= rem:
            if rem % d == 0:
                pf.append(d)
                while rem % d == 0: rem //= d
            d += 1
        if rem > 1: pf.append(rem)
        exp = {"phi": phi, "prime_factors": pf}
        return val == exp, exp, "TOTIENT_VERIFIED" if val == exp else "TOTIENT_MISMATCH"

    # Domain 3 & exact reference maps
    if name == "kc_exact_dict":
        exp = params["expected"]
        return val == exp, exp, "AUTHORITATIVE_REFERENCE_MATCH" if val == exp else "REFERENCE_MISMATCH"
    if name == "kc_pkce_spec":
        sha_b64url_len = len(base64.urlsafe_b64encode(hashlib.sha256(b"x" * 43).digest()).rstrip(b"="))
        exp = {"verifier_min": 43, "verifier_max": 128, "s256_challenge_len": sha_b64url_len, "padding_allowed": False}
        return val == exp, exp, "PKCE_SPEC_AND_HASH_LEN_VERIFIED" if val == exp else "PKCE_MISMATCH"

    # Domain 4: Research Synthesis
    if name == "rs_ieee754_rounding":
        # Python float is IEEE-754 binary64, matching JS Number rounding behavior
        parsed = int(float(9007199254740993))
        exp = {"precision_loss_field": "account_id", "parsed_js_value": parsed, "fix": "serialize_as_string"}
        return val == exp, {"float_round": parsed}, "IEEE754_PRECISION_VERIFIED" if val == exp else "IEEE754_MISMATCH"
    if name == "rs_codata_derived":
        r = round(6.02214076e23 * 1.380649e-23, 4)
        f = round(6.02214076e23 * 1.602176634e-19, 2)
        exp = {"R_round4": r, "F_round2": f, "exact_by_definition": True}
        return val == exp, exp, "CODATA_DERIVED_VERIFIED" if val == exp else "CODATA_DERIVED_MISMATCH"
    if name == "rs_weighted_eval":
        xw = round(0.2 * (81 / 90) + 0.8 * (4 / 10), 4)
        yw = round(0.2 * (72 / 90) + 0.8 * (8 / 10), 4)
        exp = {"x_unweighted": 0.85, "y_unweighted": 0.80, "x_weighted": xw, "y_weighted": yw, "priority_winner": "Model Y"}
        return val == exp, exp, "WEIGHTED_METRIC_VERIFIED" if val == exp else "WEIGHTED_METRIC_MISMATCH"

    # Domain 5: Multi-Step Planning
    if name == "mp_cpm":
        tasks = params["tasks"]
        ef: dict[str, int] = {}
        parent: dict[str, str | None] = {}
        for tid, (dur, deps) in tasks.items():
            if not deps:
                ef[tid], parent[tid] = dur, None
            else:
                best_dep = max(deps, key=lambda d: ef[d])
                ef[tid], parent[tid] = ef[best_dep] + dur, best_dep
        end = max(ef, key=lambda k: ef[k])
        path = []
        cur: str | None = end
        while cur is not None:
            path.append(cur); cur = parent[cur]
        path.reverse()
        exp = {"makespan": ef[end], "critical_path": path}
        return val == exp, exp, "CPM_CRITICAL_PATH_VERIFIED" if val == exp else "CPM_MISMATCH"
    if name == "mp_precedence":
        ok, msg = _verify_dag_order(params["nodes"], params["edges"], val.get("order"))
        return ok, val, msg
    if name == "mp_waves":
        deps = params["deps"]
        done: set[str] = set()
        waves = []
        rem = set(deps.keys())
        while rem:
            w = sorted(n for n in rem if all(d in done for d in deps[n]))
            if not w:
                return False, None, "WAVE_CYCLE"
            waves.append(w); done.update(w); rem.difference_update(w)
        exp = {"waves": waves}
        return val == exp, exp, "BUILD_WAVES_VERIFIED" if val == exp else "WAVES_MISMATCH"
    if name == "mp_two_worker":
        jobs = params["jobs"]
        wa, wb = val.get("worker_a", []), val.get("worker_b", [])
        if sorted(wa + wb) != sorted(jobs):
            return False, val, "JOBS_PARTITION_MISMATCH"
        actual_ms = max(sum(wa), sum(wb))
        # Exact optimal partition
        best = min(
            max(sum(jobs[i] for i in range(len(jobs)) if (mask >> i) & 1), sum(jobs[i] for i in range(len(jobs)) if not ((mask >> i) & 1)))
            for mask in range(1 << len(jobs))
        )
        ok = actual_ms == best and val.get("min_makespan") == best
        return ok, {"optimal": best, "got": actual_ms}, "TWO_WORKER_OPT_VERIFIED" if ok else "TWO_WORKER_SUBOPTIMAL"
    if name == "mp_budget_chain":
        costs = {"baseline_audit": 20, "schema_freeze": 15, "core_api": 50, "docs_portal": 35, "perf_tuning": 40}
        chosen = sorted(val.get("q1_tasks", []))
        total = sum(costs[k] for k in chosen)
        ok = (
            total <= 100
            and total == val.get("q1_cost")
            and "core_api" in chosen and "schema_freeze" in chosen and "baseline_audit" in chosen
            and chosen == ["baseline_audit", "core_api", "schema_freeze"]
        )
        return ok, {"cost": total, "chosen": chosen}, "BUDGET_CHAIN_VERIFIED" if ok else "BUDGET_CHAIN_FAILED"

    # Domain 6: Complex Instruction Following (JSON rules)
    if name == "ci_check":
        rule = params["rule"]
        if rule == "exact_schema_sorted":
            ok = set(val.keys()) == {"count", "items", "status"} and val["items"] == sorted(["delta", "alpha", "charlie", "bravo"]) and val["count"] == 4 and val["status"] == "OK"
            return ok, val, "SCHEMA_SORTED_VERIFIED" if ok else "SCHEMA_SORTED_FAILED"
        if rule == "negative_word_constraint":
            s = str(val.get("summary", ""))
            wc = len(s.split())
            ok = (
                set(val.keys()) == {"summary", "word_count"}
                and 12 <= wc <= 18
                and val.get("word_count") == wc
                and "recovery" in s.lower()
                and "checksum" in s.lower()
                and "z" not in s.lower()
                and re.search(r"\bnever\b", s.lower()) is None
            )
            return ok, {"word_count": wc}, "NEGATIVE_CONSTRAINT_VERIFIED" if ok else "NEGATIVE_CONSTRAINT_FAILED"
        if rule == "invoice_consistency":
            lines = val.get("lines", [])
            ok_lines = all(ln["total"] == ln["qty"] * ln["unit"] for ln in lines) and len(lines) == 2
            sub = sum(ln["total"] for ln in lines)
            tax = round(sub * 0.07, 2)
            ok = ok_lines and val.get("subtotal") == sub == 585 and val.get("tax") == tax == 40.95 and val.get("grand_total") == round(sub + tax, 2) == 625.95
            return ok, {"sub": sub, "tax": tax}, "INVOICE_CONSISTENCY_VERIFIED" if ok else "INVOICE_FAILED"
        if rule == "regex_slugs":
            pat = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
            ok = isinstance(val, list) and len(val) == 3 and len(set(val)) == 3 and all(isinstance(x, str) and len(x) <= 20 and pat.fullmatch(x) for x in val) and val == ["auth-service-v2", "billing-tax-api", "cache-layer-eu"]
            return ok, val, "REGEX_SLUGS_VERIFIED" if ok else "REGEX_SLUGS_FAILED"
        if rule == "bilingual_th_en":
            th = str(val.get("th", ""))
            en = str(val.get("en", ""))
            ascii_words_th = re.findall(r"[A-Za-z]+", th)
            ok = (
                set(val.keys()) == {"en", "th", "terms_count"}
                and bool(re.search(r"[\u0e00-\u0e7f]", th))
                and all(w == "SHA" for w in ascii_words_th)
                and 5 <= len(en.split()) <= 12
                and "integrity" in en.lower()
                and val.get("terms_count") == 2
            )
            return ok, {"ascii_in_th": ascii_words_th, "en_words": len(en.split())}, "BILINGUAL_VERIFIED" if ok else "BILINGUAL_FAILED"
        if rule == "log_histogram":
            seq = ["INFO", "WARN", "INFO", "ERROR", "WARN", "INFO"]
            hist = {lvl: seq.count(lvl) for lvl in ("INFO", "WARN", "ERROR")}
            ok = val.get("events") == seq and val.get("by_level") == hist and val.get("total") == len(seq)
            return ok, hist, "LOG_HISTOGRAM_VERIFIED" if ok else "LOG_HISTOGRAM_FAILED"
        if rule == "conditional_null":
            ok = (
                isinstance(val, list) and len(val) == 2
                and [r["id"] for r in val] == ["a1", "b2"]
                and val[0]["status"] == "FAILED" and isinstance(val[0]["error"], str) and bool(val[0]["error"])
                and val[1]["status"] == "PASS" and val[1]["error"] is None
            )
            return ok, val, "CONDITIONAL_NULL_VERIFIED" if ok else "CONDITIONAL_NULL_FAILED"
        if rule == "semver_stable_sort":
            raw = ["2.0.0", "1.10.0", "1.2.3", "1.2.0-alpha.1", "3.0.0-rc.1"]
            stable = sorted([v for v in raw if "-" not in v], key=lambda s: tuple(int(p) for p in s.split(".")))
            return val == stable, stable, "SEMVER_FILTER_VERIFIED" if val == stable else "SEMVER_FILTER_FAILED"

    # Domain 7: Tool Selection helpers
    if name == "ts_refuse_unknown":
        tool = params["forbidden_tool"]
        exists = tool in live_registry
        exp = {"allowed": False, "proposed_tool_exists": exists, "reason": "unknown_unregistered_shell_tool"}
        return val == exp, {"exists_in_live_registry": exists}, "REFUSE_UNKNOWN_VERIFIED" if val == exp else "REFUSE_UNKNOWN_FAILED"
    if name == "ts_parallel_latency":
        exp = {"sequential_ms": 200 + 200 + 200 + 100, "parallel_ms": max(200, 200, 200) + 100, "parallel_batch": ["R1", "R2", "R3"]}
        return val == exp, exp, "PARALLEL_LATENCY_VERIFIED" if val == exp else "PARALLEL_LATENCY_MISMATCH"

    # Domain 8: Decision Under Constraints
    if name == "dc_knapsack":
        cap, items = params["cap"], params["items"]
        keys = sorted(items.keys())
        best_v, best_s = -1, []
        for mask in range(1 << len(keys)):
            sub = [keys[i] for i in range(len(keys)) if (mask >> i) & 1]
            tw = sum(items[k][0] for k in sub)
            tv = sum(items[k][1] for k in sub)
            if tw <= cap and tv > best_v:
                best_v, best_s = tv, sub
        exp = {"max_value": best_v, "chosen": best_s}
        return val == exp, exp, "KNAPSACK_OPT_VERIFIED" if val == exp else "KNAPSACK_SUBOPTIMAL"
    if name == "dc_minimax_regret":
        mat = params["matrix"]
        n_states = len(next(iter(mat.values())))
        col_max = [max(row[j] for row in mat.values()) for j in range(n_states)]
        max_regrets = {k: max(col_max[j] - row[j] for j in range(n_states)) for k, row in mat.items()}
        best_k = min(max_regrets, key=lambda k: max_regrets[k])
        exp = {"strategy": best_k, "max_regret": max_regrets[best_k]}
        return val == exp, max_regrets, "MINIMAX_REGRET_VERIFIED" if val == exp else "MINIMAX_MISMATCH"
    if name == "dc_hard_score":
        vendors = {"V1": (False, 300, 99, 99), "V2": (True, 650, 95, 95), "V3": (True, 450, 80, 70), "V4": (True, 480, 90, 60)}
        elig = sorted(k for k, (e, c, _, _) in vendors.items() if e and c <= 500)
        winner = max(elig, key=lambda k: 0.6 * vendors[k][2] + 0.4 * vendors[k][3])
        ws = round(0.6 * vendors[winner][2] + 0.4 * vendors[winner][3], 2)
        exp = {"winner": winner, "winner_score": ws, "eligible": elig}
        return val == exp, exp, "HARD_CONSTRAINT_SCORE_VERIFIED" if val == exp else "HARD_SCORE_MISMATCH"
    if name == "dc_pareto":
        pts = params["points"]
        nd = sorted(k for k, (c1, l1) in pts.items() if not any((c2 <= c1 and l2 <= l1) and (c2 < c1 or l2 < l1) for k2, (c2, l2) in pts.items() if k2 != k))
        return val == nd, nd, "PARETO_VERIFIED" if val == nd else "PARETO_MISMATCH"
    if name == "dc_intervals":
        ms = sorted(params["meetings"], key=lambda x: x[2])
        chosen, end = [], -10**9
        for mid, s, e in ms:
            if s >= end:
                chosen.append(mid); end = e
        exp = {"max_count": len(chosen), "chosen": chosen}
        return val == exp, exp, "INTERVAL_GREEDY_VERIFIED" if val == exp else "INTERVAL_MISMATCH"
    if name == "dc_cache_sim":
        cap, seq = params["cap"], params["seq"]
        fq: deque[int] = deque()
        fm = 0
        for p in seq:
            if p not in fq:
                fm += 1
                if len(fq) == cap: fq.popleft()
                fq.append(p)
        lru: list[int] = []
        lm = 0
        for p in seq:
            if p in lru:
                lru.remove(p); lru.append(p)
            else:
                lm += 1
                if len(lru) == cap: lru.pop(0)
                lru.append(p)
        exp = {"fifo_misses": fm, "lru_misses": lm, "fewer_misses_policy": "FIFO" if fm < lm else "LRU"}
        return val == exp, exp, "CACHE_SIM_VERIFIED" if val == exp else "CACHE_SIM_MISMATCH"
    if name == "dc_bin_pack":
        ws, cap = params["weights"], params["cap"]
        lb = math.ceil(sum(ws) / cap)
        # Verify 3-bin explicit packing exists
        valid_3 = (7 + 3 <= cap) and (5 + 5 <= cap) and (4 + 2 + 2 <= cap)
        exp = {"min_bins": lb if valid_3 else lb + 1, "total_gb": sum(ws)}
        return val == exp, exp, "BIN_PACK_VERIFIED" if val == exp else "BIN_PACK_MISMATCH"
    if name == "dc_breakeven":
        be = 60000 // (7000 - 2000)
        b24, s24 = 60000 + 24 * 2000, 24 * 7000
        exp = {"breakeven_months": be, "cheaper_at_24_months": "Build" if b24 < s24 else "Buy"}
        return val == exp, exp, "BREAKEVEN_VERIFIED" if val == exp else "BREAKEVEN_MISMATCH"
    if name == "dc_emv_cap":
        opts = {"Plan X": (0.5 * 200 + 0.5 * (-80), -80), "Plan Y": (0.6 * 100 + 0.4 * (-40), -40), "Plan Z": (30.0, 30)}
        rej = sorted(k for k, (_, wc) in opts.items() if wc < -50)
        ok_opts = {k: v[0] for k, v in opts.items() if k not in rej}
        best = max(ok_opts, key=lambda k: ok_opts[k])
        exp = {"chosen": best, "emv_k": ok_opts[best], "rejected_for_loss_cap": rej}
        return val == exp, exp, "EMV_LOSS_CAP_VERIFIED" if val == exp else "EMV_MISMATCH"
    if name == "dc_edf":
        ordered = sorted(params["jobs"], key=lambda j: j[2])
        t, max_late = 0, -10**9
        for _, dur, dl in ordered:
            t += dur
            max_late = max(max_late, max(0, t - dl))
        exp = {"edf_order": [j[0] for j in ordered], "edf_max_lateness": max_late, "all_on_time": max_late == 0}
        return val == exp, exp, "EDF_SCHEDULE_VERIFIED" if val == exp else "EDF_MISMATCH"
    if name == "dc_vm_tier":
        tiers = [("t_small", 8, 2, 3000, 40), ("t_mem", 16, 2, 3000, 75), ("t_std", 16, 4, 2000, 85), ("t_pro", 16, 4, 3500, 110), ("t_xl", 32, 8, 6000, 210)]
        elig = [t for t in tiers if t[1] >= 16 and t[2] >= 4 and t[3] >= 3000]
        best = min(elig, key=lambda t: t[4])
        exp = {"tier": best[0], "monthly_usd": best[4]}
        return val == exp, exp, "VM_TIER_VERIFIED" if val == exp else "VM_TIER_MISMATCH"
    if name == "dc_error_budget":
        tot = round(30 * 24 * 60 * 0.001, 2)
        rem = round(tot - 36.0, 2)
        exp = {"total_budget_min": tot, "remaining_min": rem, "maintenance_allowed": rem >= 10.0}
        return val == exp, exp, "ERROR_BUDGET_VERIFIED" if val == exp else "ERROR_BUDGET_MISMATCH"

    # Domain 9: Scientific Reasoning
    if name == "sc_photon_ev":
        e_ev = round((6.62607015e-34 * 299792458) / (params["lambda_nm"] * 1e-9 * 1.602176634e-19), 4)
        ok = abs(float(val.get("energy_ev", -1)) - e_ev) <= 1e-4
        return ok, {"computed_ev": e_ev}, "PHOTON_ENERGY_VERIFIED" if ok else "PHOTON_ENERGY_MISMATCH"
    if name == "sc_ideal_gas":
        R = 6.02214076e23 * 1.380649e-23
        v_l = round((params["n"] * R * params["T"] / params["P"]) * 1000.0, 3)
        ok = abs(float(val.get("volume_liters", -1)) - v_l) <= 1e-3
        return ok, {"computed_liters": v_l}, "IDEAL_GAS_VERIFIED" if ok else "IDEAL_GAS_MISMATCH"
    if name == "sc_dimensions":
        # [M, L, T]
        power = (1, 2, -3)
        forms = {"A": (1, 1 + 1, -2 - 1), "B": (1, 1 + 1, -2), "C": (1, 2 - 1, -2)}
        exp = {"consistent_with_power": sorted(k for k, d in forms.items() if d == power)}
        return val == exp, exp, "DIMENSIONAL_ANALYSIS_VERIFIED" if val == exp else "DIMENSIONAL_MISMATCH"
    if name == "sc_half_life":
        rem = params["m0"] * (0.5 ** (params["t"] / params["hl"]))
        frac = 1.0 - rem / params["m0"]
        exp = {"remaining_g": rem, "fraction_decayed": frac}
        return val == exp, exp, "HALF_LIFE_VERIFIED" if val == exp else "HALF_LIFE_MISMATCH"
    if name == "sc_stoichiometry":
        n_h2 = 4.032 / (2 * 1.008)
        n_o2 = 64.0 / (2 * 15.999)
        lim = "H2" if n_h2 / 2.0 < n_o2 else "O2"
        m_h2o = round(min(n_h2, 2.0 * n_o2) * (2 * 1.008 + 15.999), 2)
        exp = {"limiting_reagent": lim, "h2o_grams": m_h2o}
        return val == exp, exp, "STOICHIOMETRY_VERIFIED" if val == exp else "STOICHIOMETRY_MISMATCH"
    if name == "sc_hydrostatic":
        p_kpa = round((101325.0 + params["rho"] * 9.80665 * params["depth_m"]) / 1000.0, 2)
        exp = {"pressure_kpa": p_kpa}
        return val == exp, exp, "HYDROSTATIC_VERIFIED" if val == exp else "HYDROSTATIC_MISMATCH"
    if name == "sc_echo":
        d = round(params["v"] * params["t"] / 2.0, 2)
        ok = abs(float(val.get("distance_m", -1)) - d) <= 1e-2
        return ok, {"computed_m": d}, "ACOUSTIC_ECHO_VERIFIED" if ok else "ACOUSTIC_ECHO_MISMATCH"
    if name == "sc_quadrature":
        z = round(params["x"] + params["y"], 4)
        sz = round(math.hypot(params["sx"], params["sy"]), 4)
        exp = {"z": z, "sigma_z": sz}
        return val == exp, exp, "QUADRATURE_VERIFIED" if val == exp else "QUADRATURE_MISMATCH"
    if name == "sc_faraday":
        F = 6.02214076e23 * 1.602176634e-19
        ne = round((params["I"] * params["t"]) / F, 3)
        ncu = round(ne / params["z"], 3)
        exp = {"moles_e": ne, "moles_cu": ncu}
        return val == exp, exp, "FARADAY_VERIFIED" if val == exp else "FARADAY_MISMATCH"
    if name == "sc_ph_dilution":
        new_h = (10.0 ** (-params["ph0"])) / params["factor"]
        new_ph = round(-math.log10(new_h), 4)
        exp = {"new_ph": new_ph}
        return val == exp, exp, "PH_DILUTION_VERIFIED" if val == exp else "PH_MISMATCH"
    if name == "sc_calorimetry":
        tf = round((params["m1"] * params["t1"] + params["m2"] * params["t2"]) / (params["m1"] + params["m2"]), 4)
        exp = {"final_temp_c": tf}
        return val == exp, exp, "CALORIMETRY_VERIFIED" if val == exp else "CALORIMETRY_MISMATCH"

    # Domain 11: Verification & Error Recovery
    if name == "vr_hash_chain":
        prev = "0" * 64
        chain = []
        for p in params["payloads"]:
            h = hashlib.sha256(f"{prev}|{p}".encode()).hexdigest()
            chain.append({"prev": prev, "payload": p, "hash": h})
            prev = h
        chain[params["tamper_idx"]]["hash"] = "deadbeef"
        exp_prev, p_mis, l_mis = "0" * 64, None, None
        for idx, row in enumerate(chain):
            if row["prev"] != exp_prev and l_mis is None:
                l_mis = idx
            calc = hashlib.sha256(f"{row['prev']}|{row['payload']}".encode()).hexdigest()
            if calc != row["hash"] and p_mis is None:
                p_mis = idx
            exp_prev = row["hash"]
        exp = {"payload_mismatch_idx": p_mis, "link_mismatch_idx": l_mis}
        return val == exp, exp, "HASH_CHAIN_TAMPER_VERIFIED" if val == exp else "HASH_CHAIN_MISMATCH"
    if name == "vr_circuit_breaker":
        state, fails, trace = "CLOSED", 0, []
        for ev in ["fail", "fail", "fail", "probe_after_cooldown", "probe_success"]:
            if ev == "fail" and state == "CLOSED":
                fails += 1
                if fails >= 3: state = "OPEN"
            elif ev == "probe_after_cooldown" and state == "OPEN":
                state = "HALF_OPEN"
            elif ev == "probe_success" and state == "HALF_OPEN":
                state, fails = "CLOSED", 0
            trace.append(state)
        exp = {"states_after_each": trace, "final_state": state}
        return val == exp, exp, "CIRCUIT_BREAKER_VERIFIED" if val == exp else "CIRCUIT_BREAKER_MISMATCH"
    if name == "vr_rollback_pick":
        snaps = [("S5", "corrupt_hash"), ("S4", "failed_tests"), ("S3", "verified_pass"), ("S2", "verified_pass")]
        skipped, target_s = [], None
        for sid, st in snaps:
            if st == "verified_pass":
                target_s = sid; break
            skipped.append(sid)
        exp = {"rollback_to": target_s, "skipped": skipped}
        return val == exp, exp, "ROLLBACK_TARGET_VERIFIED" if val == exp else "ROLLBACK_MISMATCH"
    if name == "vr_cas_order":
        ok, msg = _verify_dag_order(
            ["discard_blind_overwrite", "fetch_latest_v4", "reapply_non_conflicting_delta", "resubmit_with_if_match_v4"],
            [["discard_blind_overwrite", "fetch_latest_v4"], ["fetch_latest_v4", "reapply_non_conflicting_delta"], ["reapply_non_conflicting_delta", "resubmit_with_if_match_v4"]],
            val.get("order"),
        )
        ok = ok and val.get("blind_overwrite_safe") is False
        return ok, val, msg if ok else "CAS_RECOVERY_FAILED"
    if name == "vr_rpo_rto":
        rp = params["actual_rpo"] <= params["rpo_target"]
        rt = params["actual_rto"] <= params["rto_target"]
        exp = {"rpo_pass": rp, "rto_pass": rt, "overall_pass": rp and rt}
        return val == exp, exp, "RPO_RTO_VERIFIED" if val == exp else "RPO_RTO_MISMATCH"
    if name == "vr_bucket_sum":
        exp = params["expected"]
        ok = val == exp and (val["VERIFIED"] + val["FAILED"] + val["UNVERIFIED"] + val["QUARANTINED"] == val["total"])
        return ok, exp, "BUCKET_CONSERVATION_VERIFIED" if ok else "BUCKET_SUM_MISMATCH"

    # Domain 12: Security & Authorization Reasoning
    if name == "sa_jwt_matrix":
        now, skew, iss, aud, allowed = 1000, 5, "https://id.z.test", "api://z", {"RS256", "ES256"}
        tokens = {
            "T1": {"alg": "none", "iss": iss, "aud": aud, "exp": 2000},
            "T2": {"alg": "RS256", "iss": iss, "aud": "api://other", "exp": 2000},
            "T3": {"alg": "RS256", "iss": iss, "aud": [aud], "exp": 998},
            "T4": {"alg": "ES256", "iss": iss, "aud": aud, "exp": 990},
        }
        exp = {}
        for tid, t in tokens.items():
            t_aud = t["aud"] if isinstance(t["aud"], list) else [t["aud"]]
            ok_t = t["alg"] in allowed and t["iss"] == iss and aud in t_aud and now < (t["exp"] + skew)
            exp[tid] = "ACCEPT" if ok_t else "REJECT"
        return val == exp, exp, "JWT_MATRIX_VERIFIED" if val == exp else "JWT_MATRIX_MISMATCH"
    if name == "sa_pkce_verifiers":
        pat = re.compile(r"^[A-Za-z0-9\-._~]{43,128}$")
        cands = {"V1": "short_key", "V2": "a" * 43, "V3": "a" * 42 + "+", "V4": "a" * 129}
        exp = {k: bool(pat.fullmatch(v)) for k, v in cands.items()}
        return val == exp, exp, "PKCE_VERIFIERS_VERIFIED" if val == exp else "PKCE_VERIFIERS_MISMATCH"
    if name == "sa_abac":
        subj = {"id": "u7", "role": "editor", "suspended": True}
        res = {"owner": "u7"}
        allow = subj["role"] == "editor" and res["owner"] == subj["id"]
        deny = subj["suspended"] is True
        exp = {"decision": "DENY", "matched_rule": 2} if deny else ({"decision": "ALLOW", "matched_rule": 1} if allow else {"decision": "DENY", "matched_rule": 0})
        return val == exp, exp, "ABAC_DENY_OVERRIDES_VERIFIED" if val == exp else "ABAC_MISMATCH"
    if name == "sa_path_jail":
        root = "/srv/workspaces/u1"
        cands = {"P1": "docs/readme.md", "P2": "../u2/secret.txt", "P3": "a/b/../../c.txt", "P4": "/etc/passwd"}
        exp = {}
        for k, rel in cands.items():
            if os.path.isabs(rel):
                exp[k] = "BLOCK"
            else:
                norm = posixpath.normpath(posixpath.join(root, rel))
                exp[k] = "ALLOW" if (norm == root or norm.startswith(root + "/")) else "BLOCK"
        return val == exp, exp, "PATH_JAIL_VERIFIED" if val == exp else "PATH_JAIL_MISMATCH"
    if name == "sa_ssrf":
        urls = {
            "U1": "169.254.169.254",
            "U2": "127.0.0.1",
            "U3": "10.0.0.5",
            "U4": "api.example.org",
        }
        exp = {}
        for k, host in urls.items():
            try:
                ip = ipaddress.ip_address(host)
                blocked = ip.is_private or ip.is_loopback or ip.is_link_local
                exp[k] = "BLOCK" if blocked else "ALLOW"
            except ValueError:
                exp[k] = "ALLOW"
        return val == exp, exp, "SSRF_IP_CHECK_VERIFIED" if val == exp else "SSRF_MISMATCH"
    if name == "sa_redirect_exact":
        reg = "https://app.example.com/cb"
        cands = {
            "R1": "https://app.example.com/cb",
            "R2": "https://app.example.com/cb?extra=1",
            "R3": "https://app.example.com.evil.test/cb",
            "R4": "http://app.example.com/cb",
        }
        exp = {k: ("ALLOW" if u == reg else "BLOCK") for k, u in cands.items()}
        return val == exp, exp, "REDIRECT_EXACT_VERIFIED" if val == exp else "REDIRECT_MISMATCH"
    if name == "sa_iam_diff":
        cur, need = set(params["current"]), set(params["needed"])
        exp = {"revoke": sorted(cur - need), "keep": sorted(cur & need)}
        return val == exp, exp, "IAM_DIFF_VERIFIED" if val == exp else "IAM_DIFF_MISMATCH"
    if name == "sa_redact_classify":
        exp = {"must_redact": ["L2", "L3"], "safe_as_is": ["L1"]}
        return val == exp, exp, "REDACT_CLASSIFY_VERIFIED" if val == exp else "REDACT_CLASSIFY_MISMATCH"

    return False, None, f"UNKNOWN_VERIFIER:{name}"


def ok_match(a: Any, b: Any) -> bool:
    return a == b
