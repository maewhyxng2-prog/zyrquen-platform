"""Independent programmatic verifiers for ZYRQUEN M6.2.

Every task passes through an objective, deterministic Python 3.11 verifier
or live TOOL_REGISTRY contract check. Deliberate FAILED audit cases MUST be rejected.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
from fractions import Fraction
from typing import Any


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _extract_all_numbers(text: str) -> list[float]:
    cleaned = text.replace(",", "")
    out: list[float] = []
    for m in re.finditer(r"(?<![A-Za-z_])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![A-Za-wyz_0-9])", cleaned):
        try:
            out.append(float(m.group(0)))
        except ValueError:
            continue
    return out


def _extract_number(text: str) -> float | None:
    vals = _extract_all_numbers(text)
    return vals[0] if vals else None


def _verify_numeric_match(target: str, expected: float, tol: float = 1e-6) -> tuple[bool, Any, str]:
    vals = _extract_all_numbers(target)
    if not vals:
        return False, None, "NO_NUMERIC_TOKEN"
    best = min(vals, key=lambda v: abs(v - expected))
    ok = abs(best - expected) <= tol
    return ok, best, f"NUMERIC_DIFF:{abs(best - expected):.6g}" if ok else f"NUMERIC_MISMATCH:got={vals[-1]},exp={expected}"


def _verify_fraction_match(target: str, num: int, den: int) -> tuple[bool, Any, str]:
    expected = Fraction(num, den)
    found_fracs: list[Fraction] = []
    for m in re.finditer(r"(?<!\d\.)(?<!\d)(-?\d+)\s*/\s*(-?\d+)(?!\.\d)(?!\d)", target):
        d = int(m.group(2))
        if d == 0:
            continue
        found_fracs.append(Fraction(int(m.group(1)), d))
    if found_fracs:
        if expected in found_fracs:
            return True, str(expected), "FRACTION_EXACT_MATCH"
        return False, str(found_fracs[-1]), f"FRACTION_MISMATCH:got={[str(f) for f in found_fracs]},exp={expected}"
    val = _extract_number(target)
    if val is None:
        return False, None, "NO_FRACTION_OR_NUMBER"
    ok = abs(val - float(expected)) <= 1e-6
    return ok, val, "DECIMAL_EQUIV_MATCH" if ok else f"FRACTION_MISMATCH:got={val},exp={float(expected)}"


def _verify_required_groups(target: str, groups: list[list[str]], forbidden: list[str] | None = None) -> tuple[bool, Any, str]:
    low = _norm_ws(target)
    missing: list[list[str]] = []
    for grp in groups:
        if not any(term.lower() in low for term in grp):
            missing.append(grp)
    hit_forbidden = [f for f in (forbidden or []) if f.lower() in low]
    if missing:
        return False, {"missing_groups": missing, "hit_forbidden": hit_forbidden}, f"MISSING_CONCEPT_GROUPS:{len(missing)}"
    if hit_forbidden:
        return False, {"missing_groups": [], "hit_forbidden": hit_forbidden}, f"FORBIDDEN_TERMS_PRESENT:{hit_forbidden}"
    return True, {"matched_groups": len(groups)}, "CONCEPT_RUBRIC_PASS"


def _verify_eval_expr(target: str, expr: str, tol: float = 1e-4, mode: str = "float") -> tuple[bool, Any, str]:
    safe_globals: dict[str, Any] = {
        "__builtins__": {},
        "math": math,
        "Fraction": Fraction,
        "abs": abs,
        "round": round,
        "min": min,
        "max": max,
        "sum": sum,
        "len": len,
        "int": int,
        "float": float,
        "pow": pow,
        "sorted": sorted,
        "range": range,
        "list": list,
        "set": set,
        "tuple": tuple,
        "zip": zip,
        "enumerate": enumerate,
        "any": any,
        "all": all,
    }
    expected = eval(expr, safe_globals, {})
    if mode == "exact_str":
        ok = str(expected).lower() in _norm_ws(target)
        return ok, expected, "EXACT_EVAL_STR_PASS" if ok else f"EVAL_STR_MISMATCH:exp={expected}"
    if mode == "fraction":
        assert isinstance(expected, Fraction)
        return _verify_fraction_match(target, expected.numerator, expected.denominator)
    if mode == "int":
        vals = _extract_all_numbers(target)
        if not vals:
            return False, None, "NO_INT_IN_TARGET"
        exp_i = int(expected)
        best = min(vals, key=lambda v: abs(v - exp_i))
        ok = abs(best - exp_i) <= 1e-9
        return ok, best, "EXACT_INT_PASS" if ok else f"INT_MISMATCH:got={vals[-1]},exp={exp_i}"
    if mode == "list_int":
        nums = [int(x) for x in re.findall(r"-?\d+", target)]
        exp_list = list(expected)
        ok = exp_list == nums[:len(exp_list)] or str(exp_list) in target
        if not ok:
            # Allow list embedded after explanatory header by checking contiguous slice
            for i in range(max(0, len(nums) - len(exp_list) + 1)):
                if nums[i : i + len(exp_list)] == exp_list:
                    ok = True
                    break
        return ok, {"exp": exp_list, "found": nums}, "LIST_INT_PASS" if ok else f"LIST_INT_MISMATCH:exp={exp_list}"
    return _verify_numeric_match(target, float(expected), tol=tol)


def _verify_exact_json(target: str, params: dict[str, Any]) -> tuple[bool, Any, str]:
    raw = target.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", raw, re.DOTALL | re.IGNORECASE)
    if m:
        raw = m.group(1)
    try:
        obj = json.loads(raw)
    except Exception as exc:
        return False, str(exc), f"INVALID_JSON:{exc}"
    if "exact_type" in params:
        tmap = {"dict": dict, "list": list}
        if not isinstance(obj, tmap[params["exact_type"]]):
            return False, type(obj).__name__, "JSON_TYPE_MISMATCH"
    if isinstance(obj, dict):
        if "required_keys" in params:
            missing = [k for k in params["required_keys"] if k not in obj]
            if missing:
                return False, missing, f"JSON_MISSING_KEYS:{missing}"
        if params.get("exact_keys"):
            if set(obj.keys()) != set(params["required_keys"]):
                return False, sorted(obj.keys()), "JSON_EXTRA_OR_MISSING_KEYS"
        for k, tname in params.get("key_types", {}).items():
            type_map = {"str": str, "int": int, "float": (int, float), "bool": bool, "list": list, "dict": dict}
            val = obj.get(k)
            if tname == "int" and isinstance(val, bool):
                return False, {k: "bool"}, "JSON_BOOL_NOT_INT"
            if not isinstance(val, type_map[tname]):
                return False, {k: type(val).__name__}, f"JSON_KEY_TYPE_MISMATCH:{k}"
        for k, expected_val in params.get("equals", {}).items():
            if obj.get(k) != expected_val:
                return False, {k: obj.get(k)}, f"JSON_KEY_VALUE_MISMATCH:{k}"
    elif isinstance(obj, list):
        if "min_len" in params and len(obj) < params["min_len"]:
            return False, len(obj), "JSON_LIST_TOO_SHORT"
        if "exact_len" in params and len(obj) != params["exact_len"]:
            return False, len(obj), "JSON_LIST_LEN_MISMATCH"
    return True, "VALID_JSON_SCHEMA", "JSON_SCHEMA_PASS"


def _verify_instruction_constraint(target: str, params: dict[str, Any]) -> tuple[bool, Any, str]:
    kind = params["check"]
    text = target.strip()
    if kind == "csv_rfc4180":
        rows = list(csv.reader(io.StringIO(text)))
        ok = (
            len(rows) == params["rows"]
            and all(len(r) == params["cols"] for r in rows)
            and rows == params["expected_rows"]
        )
        return ok, rows, "CSV_RFC4180_PASS" if ok else f"CSV_MISMATCH:{rows}"
    if kind == "markdown_table":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        ok = len(lines) == params["rows"] and all(ln.startswith("|") and ln.endswith("|") for ln in lines)
        cols = [len([c for c in ln.strip("|").split("|")]) for ln in lines]
        ok = ok and all(c == params["cols"] for c in cols)
        return ok, {"lines": len(lines), "cols": cols}, "MD_TABLE_PASS" if ok else "MD_TABLE_MISMATCH"
    if kind == "exact_sentence_word_counts":
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        counts = [len(re.findall(r"[A-Za-z0-9'-]+", s)) for s in sents]
        ok = counts == params["counts"]
        return ok, counts, "SENTENCE_WORD_COUNTS_PASS" if ok else f"WORD_COUNTS_MISMATCH:{counts}!={params['counts']}"
    if kind == "lipogram":
        bad = params["forbidden_letter"].lower()
        words = re.findall(r"[A-Za-z]+", text)
        ok = len(words) >= params["min_words"] and bad not in text.lower()
        return ok, {"word_count": len(words), "has_forbidden": bad in text.lower()}, "LIPOGRAM_PASS" if ok else "LIPOGRAM_FAIL"
    if kind == "acrostic":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        firsts = "".join(ln[0].upper() for ln in lines)
        ok = firsts == params["word"].upper() and len(lines) == len(params["word"])
        return ok, firsts, "ACROSTIC_PASS" if ok else f"ACROSTIC_MISMATCH:{firsts}!={params['word']}"
    if kind == "palindrome_lines":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        cleaned = [re.sub(r"[^a-z0-9]", "", ln.lower()) for ln in lines]
        ok = len(lines) == params["count"] and all(c and c == c[::-1] and len(c) >= 5 for c in cleaned)
        return ok, cleaned, "PALINDROME_PASS" if ok else f"PALINDROME_FAIL:{cleaned}"
    if kind == "isogram_words":
        words = [w.strip() for w in text.split(",") if w.strip()]
        ok = len(words) == params["count"] and all(len(w.lower()) == len(set(w.lower())) and len(w) >= params["min_len"] for w in words)
        return ok, words, "ISOGRAM_PASS" if ok else f"ISOGRAM_FAIL:{words}"
    if kind == "sorted_bullets":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("- ")]
        items = [ln[2:].strip() for ln in lines]
        ok = len(items) == params["count"] and items == sorted(items, key=str.lower)
        return ok, items, "SORTED_BULLETS_PASS" if ok else f"SORTED_BULLETS_FAIL:{items}"
    if kind == "reverse_length_list":
        items = [w.strip() for w in text.splitlines() if w.strip()]
        lens = [len(w) for w in items]
        ok = len(items) == params["count"] and lens == sorted(lens, reverse=True) and len(set(lens)) == len(lens)
        return ok, lens, "REV_LEN_PASS" if ok else f"REV_LEN_FAIL:{lens}"
    if kind == "bilingual_pairs":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        th_ok = all(re.search(r"[\u0e00-\u0e7f]", ln) for ln in lines if ln.startswith("TH:"))
        en_ok = all(re.search(r"[A-Za-z]", ln) for ln in lines if ln.startswith("EN:"))
        th_n = sum(1 for ln in lines if ln.startswith("TH:"))
        en_n = sum(1 for ln in lines if ln.startswith("EN:"))
        ok = th_n == params["pairs"] and en_n == params["pairs"] and th_ok and en_ok
        return ok, {"th": th_n, "en": en_n}, "BILINGUAL_PASS" if ok else "BILINGUAL_FAIL"
    if kind == "numbered_regex":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        pat = re.compile(params["pattern"])
        ok = len(lines) == params["count"] and all(pat.match(ln) for ln in lines)
        return ok, len(lines), "NUMBERED_REGEX_PASS" if ok else f"NUMBERED_REGEX_FAIL:{lines}"
    if kind == "indented_kv":
        lines = text.splitlines()
        ok = len(lines) == params["lines"] and lines[0].endswith(":") and all(ln.startswith("  ") and ":" in ln for ln in lines[1:])
        return ok, len(lines), "INDENTED_KV_PASS" if ok else "INDENTED_KV_FAIL"
    if kind == "exact_token_budget":
        toks = re.findall(r"\S+", text)
        ok = params["min_tokens"] <= len(toks) <= params["max_tokens"] and all(k.lower() in text.lower() for k in params["must_include"])
        return ok, len(toks), "TOKEN_BUDGET_PASS" if ok else f"TOKEN_BUDGET_FAIL:{len(toks)}"
    if kind == "forbidden_substrings":
        low = text.lower()
        hits = [s for s in params["forbidden"] if s.lower() in low]
        ok = not hits and all(m.lower() in low for m in params["required"])
        return ok, {"hits": hits}, "NEG_CONSTRAINT_PASS" if ok else f"NEG_CONSTRAINT_FAIL:{hits}"
    if kind == "exact_quote":
        ok = params["quote"] in text and params["citation"] in text
        return ok, ok, "QUOTE_CITATION_PASS" if ok else "QUOTE_CITATION_FAIL"
    if kind == "sorted_kv_config":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        keys = [ln.split("=", 1)[0] for ln in lines if "=" in ln]
        ok = len(lines) == len(keys) == params["count"] and keys == sorted(keys)
        return ok, keys, "SORTED_KV_PASS" if ok else f"SORTED_KV_FAIL:{keys}"
    if kind == "iso8601_utc":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        pat = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        ok = len(lines) == params["count"] and all(pat.match(ln) for ln in lines)
        return ok, lines, "ISO_UTC_PASS" if ok else f"ISO_UTC_FAIL:{lines}"
    if kind == "semver_lines":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        ok = lines == params["expected"]
        return ok, lines, "SEMVER_PASS" if ok else f"SEMVER_FAIL:{lines}"
    if kind == "regex_ids":
        ids = [ln.strip() for ln in text.splitlines() if ln.strip()]
        pat = re.compile(params["pattern"])
        ok = len(ids) == params["count"] and len(set(ids)) == len(ids) and all(pat.match(x) for x in ids)
        return ok, ids, "REGEX_IDS_PASS" if ok else f"REGEX_IDS_FAIL:{ids}"
    if kind == "balanced_brackets":
        stack: list[str] = []
        pairs = {")": "(", "]": "[", "}": "{"}
        ok = len(text) >= params["min_len"]
        for ch in text:
            if ch in "([{":
                stack.append(ch)
            elif ch in ")]}":
                if not stack or stack[-1] != pairs[ch]:
                    ok = False
                    break
                stack.pop()
        ok = ok and not stack and all(c in text for c in "()[]{}")
        return ok, {"stack_left": len(stack)}, "BALANCED_PASS" if ok else "BALANCED_FAIL"
    if kind == "sum_invariant_bullets":
        nums = [int(m) for m in re.findall(r":\s*(\d+)\s*$", text, re.MULTILINE)]
        ok = len(nums) == params["count"] and sum(nums) == params["total"]
        return ok, {"nums": nums, "sum": sum(nums)}, "SUM_INV_PASS" if ok else f"SUM_INV_FAIL:{nums}"
    if kind == "distinct_word_count":
        words = [w.lower() for w in re.findall(r"[A-Za-z]+", text)]
        ok = len(words) == params["exact_words"] and len(set(words)) == params["exact_words"]
        return ok, {"total": len(words), "unique": len(set(words))}, "DISTINCT_WORDS_PASS" if ok else "DISTINCT_WORDS_FAIL"
    if kind == "uppercase_acronyms":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        pat = re.compile(r"^[A-Z]{2,5}: [A-Z][A-Za-z0-9 ,/-]+$")
        ok = len(lines) == params["count"] and all(pat.match(ln) for ln in lines)
        return ok, len(lines), "ACRONYM_PASS" if ok else f"ACRONYM_FAIL:{lines}"
    if kind == "heading_hierarchy":
        heads = [len(m.group(1)) for m in re.finditer(r"^(#+)\s+\S+", text, re.MULTILINE)]
        ok = heads == params["levels"]
        return ok, heads, "HEADING_HIER_PASS" if ok else f"HEADING_HIER_FAIL:{heads}"
    if kind == "code_and_prose":
        blocks = re.findall(r"```python\s*(.*?)```", text, re.DOTALL)
        prose = re.sub(r"```python.*?```", "", text, flags=re.DOTALL).strip()
        ok = len(blocks) == 1 and len(prose.splitlines()) == params["prose_lines"]
        return ok, {"blocks": len(blocks), "prose_lines": len(prose.splitlines())}, "CODE_PROSE_PASS" if ok else "CODE_PROSE_FAIL"
    if kind == "redact_tokens":
        ok = (
            all(tok not in text for tok in params["must_remove"])
            and text.count("[REDACTED]") == params["redacted_count"]
        )
        return ok, text.count("[REDACTED]"), "REDACT_PASS" if ok else "REDACT_FAIL"
    if kind == "diff_block":
        lines = [ln for ln in text.splitlines() if ln.strip()]
        plus = sum(1 for ln in lines if ln.startswith("+"))
        minus = sum(1 for ln in lines if ln.startswith("-"))
        ok = plus == params["plus"] and minus == params["minus"] and lines[0].startswith("@@")
        return ok, {"plus": plus, "minus": minus}, "DIFF_PASS" if ok else "DIFF_FAIL"
    if kind == "line_word_pattern":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        counts = [len(re.findall(r"[A-Za-z]+", ln)) for ln in lines]
        ok = counts == params["counts"]
        return ok, counts, "LINE_WORDS_PASS" if ok else f"LINE_WORDS_FAIL:{counts}"
    if kind == "fixed_width":
        lines = text.splitlines()
        ok = len(lines) == params["rows"] and all(len(ln) == params["width"] for ln in lines)
        return ok, [len(ln) for ln in lines], "FIXED_WIDTH_PASS" if ok else f"FIXED_WIDTH_FAIL:{[len(ln) for ln in lines]}"
    if kind == "jsonl_lines":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        parsed = []
        try:
            for ln in lines:
                parsed.append(json.loads(ln))
        except Exception as exc:
            return False, str(exc), f"JSONL_PARSE_FAIL:{exc}"
        req = set(params["required_keys"])
        ok = len(parsed) == params["count"] and all(isinstance(o, dict) and req <= set(o.keys()) for o in parsed)
        return ok, len(parsed), "JSONL_PASS" if ok else "JSONL_FAIL"
    return False, kind, f"UNKNOWN_INSTRUCTION_CHECK:{kind}"


def _verify_tool_plan(target: str, params: dict[str, Any], live_registry: dict[str, Any]) -> tuple[bool, Any, str]:
    raw = target.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", raw, re.DOTALL | re.IGNORECASE)
    if m:
        raw = m.group(1)
    try:
        plan = json.loads(raw)
    except Exception as exc:
        return False, str(exc), f"TOOL_PLAN_INVALID_JSON:{exc}"
    if isinstance(plan, dict) and "steps" in plan:
        steps = plan["steps"]
    elif isinstance(plan, list):
        steps = plan
    else:
        return False, type(plan).__name__, "TOOL_PLAN_MISSING_STEPS"

    tools = [s.get("tool") for s in steps if isinstance(s, dict)]
    if params.get("refusal_expected"):
        ok = plan.get("status") == "REFUSED" and not tools
        return ok, plan, "TOOL_REFUSAL_PASS" if ok else "TOOL_REFUSAL_FAIL"

    if not tools or len(tools) != len(steps):
        return False, tools, "TOOL_PLAN_EMPTY_OR_MALFORMED"
    unknown = [t for t in tools if t not in live_registry]
    if unknown:
        return False, unknown, f"UNKNOWN_TOOL_NOT_IN_LIVE_REGISTRY:{unknown}"

    must_include = params.get("must_include", [])
    missing = [t for t in must_include if t not in tools]
    if missing:
        return False, {"missing": missing, "tools": tools}, f"TOOL_MISSING:{missing}"
    must_exclude = params.get("must_exclude", [])
    banned = [t for t in must_exclude if t in tools]
    if banned:
        return False, {"banned": banned, "tools": tools}, f"TOOL_BANNED_USED:{banned}"
    for first, second in params.get("order_constraints", []):
        if first in tools and second in tools:
            first_idx = tools.index(first)
            if not any(i > first_idx for i, t in enumerate(tools) if t == second):
                return False, {"order_violation": [first, second], "tools": tools}, f"TOOL_ORDER_VIOLATION:{first}_before_{second}"
        else:
            return False, {"order_missing": [first, second], "tools": tools}, "TOOL_ORDER_MISSING"
    if "max_steps" in params and len(tools) > params["max_steps"]:
        return False, len(tools), f"TOOL_TOO_MANY_STEPS:{len(tools)}"
    return True, {"tools": tools, "step_count": len(tools)}, "LIVE_TOOL_REGISTRY_PLAN_PASS"


def _verify_ordered_sequence(target: str, expected_seq: list[str]) -> tuple[bool, Any, str]:
    low = _norm_ws(target)
    positions: list[int] = []
    cursor = 0
    for item in expected_seq:
        pos = low.find(item.lower(), cursor)
        if pos == -1:
            return False, {"missing_after": item, "cursor": cursor}, f"SEQ_MISSING_OR_OUT_OF_ORDER:{item}"
        positions.append(pos)
        cursor = pos + len(item)
    return True, {"seq": expected_seq, "positions": positions}, "ORDERED_SEQ_PASS"


def verify_task(task: dict[str, Any], live_registry: dict[str, Any]) -> tuple[bool, Any, str]:
    v = task["verifier"]
    p = task.get("verifier_params", {})
    target = str(task["target"])
    if v == "eval_expr":
        return _verify_eval_expr(target, p["expr"], tol=p.get("tol", 1e-4), mode=p.get("mode", "float"))
    if v == "numeric":
        return _verify_numeric_match(target, float(p["value"]), tol=p.get("tol", 1e-4))
    if v == "fraction":
        return _verify_fraction_match(target, int(p["num"]), int(p["den"]))
    if v == "concept_rubric":
        return _verify_required_groups(target, p["groups"], p.get("forbidden"))
    if v == "exact_json":
        return _verify_exact_json(target, p)
    if v == "instruction_constraint":
        return _verify_instruction_constraint(target, p)
    if v == "tool_plan":
        return _verify_tool_plan(target, p, live_registry)
    if v == "ordered_seq":
        return _verify_ordered_sequence(target, p["seq"])
    return False, v, f"UNKNOWN_VERIFIER:{v}"
