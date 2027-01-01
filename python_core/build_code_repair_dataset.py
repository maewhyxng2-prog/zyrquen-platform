#!/usr/bin/env python3
"""Build ZYRQUEN Code Repair Dataset V1.

Deterministic, validated dataset builder. It does not train a model and does
not read or write checkpoints. Code targets are executed through the code
repair evaluator before a record is accepted. Diagnosis targets are separate
from repair-code targets. No independent unseen set is created here; that is
reserved for EP40.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter
from pathlib import Path
from string import Template
from typing import Any

try:
    from code_repair_evaluator import Task, evaluate_code
except ImportError:  # pragma: no cover
    from python_core.code_repair_evaluator import Task, evaluate_code

SEED = 20261231
PROPORTIONS = {
    "bug_repair": 0.25,
    "specification": 0.20,
    "root_cause": 0.15,
    "edge_cases": 0.15,
    "regression": 0.10,
    "refactoring": 0.10,
    "repository": 0.05,
}
OLD_UNSEEN_NAMES = {
    "wrap_singleton", "group_records", "dump_strict_json", "dedupe_steps",
    "apply_overrides", "format_duration", "digest_text", "transpose",
    "last_n", "merge_intervals",
}


def fam(fid, names, argsets, spec, target, buggy, root, keywords, messy, tests, edge):
    return {
        "id": fid, "names": names, "argsets": argsets, "spec": spec,
        "target": target, "buggy": buggy, "root": root, "keywords": keywords,
        "messy": messy, "tests": tests, "edge": edge,
    }


FAMILIES = [
    fam("clamp", ["clamp_value", "clamp_score", "clamp_level", "limit_range", "bound_number", "clamp_amount"],
        [["value", "low", "high"], ["x", "lo", "hi"], ["amount", "minimum", "maximum"]],
        "return $a0 clamped between $a1 and $a2 inclusive",
        "def $name($a0, $a1, $a2):\n    if $a0 < $a1:\n        return $a1\n    if $a0 > $a2:\n        return $a2\n    return $a0",
        "def $name($a0, $a1, $a2):\n    return max($a1, $a0)",
        "The code applies only the lower bound and never clamps values above the upper bound.",
        ["lower", "upper", "bound"],
        "def $name($a0, $a1, $a2):\n    result = $a0\n    if result < $a1:\n        result = $a1\n    else:\n        if result > $a2:\n            result = $a2\n    return result",
        [([5, 0, 10], 5), ([-3, 0, 10], 0), ([15, 0, 10], 10)],
        [([0, 0, 10], 0), ([10, 0, 10], 10), ([7, 7, 7], 7)]),
    fam("safe_divide", ["safe_divide", "divide_or_fallback", "ratio_or_default", "safe_ratio", "divide_with_fallback", "quotient_or"],
        [["a", "b", "fallback"], ["numerator", "denominator", "default"], ["total", "count", "fallback"]],
        "return $a0 divided by $a1, or $a2 when $a1 is 0",
        "def $name($a0, $a1, $a2):\n    if $a1 == 0:\n        return $a2\n    return $a0 / $a1",
        "def $name($a0, $a1, $a2):\n    return $a0 / $a1",
        "The code divides without a zero denominator guard, so a zero divisor crashes instead of returning the fallback.",
        ["zero", "denominator", "guard"],
        "def $name($a0, $a1, $a2):\n    if $a1 != 0:\n        result = $a0 / $a1\n    else:\n        result = $a2\n    return result",
        [([6, 3, 0], 2), ([6, 0, 9], 9), ([5, 2, -1], 2.5)],
        [([0, 5, 9], 0), ([-6, 3, 0], -2)]),
    fam("first_or_default", ["first_or_default", "head_or", "first_value_or", "leading_or_default", "first_item_or"],
        [["xs", "default"], ["items", "fallback"], ["values", "default"]],
        "return the first item in $a0, or $a1 when $a0 is empty",
        "def $name($a0, $a1):\n    if not $a0:\n        return $a1\n    return $a0[0]",
        "def $name($a0, $a1):\n    return $a0[0]",
        "The code indexes the first item without an empty list guard, so an empty input crashes.",
        ["empty", "guard", "index"],
        "def $name($a0, $a1):\n    result = $a1\n    if len($a0) > 0:\n        result = $a0[0]\n    return result",
        [([[10, 20], 0], 10), ([[], 7], 7), ([["x"], None], "x")],
        [([[0], 7], 0), ([[None], 7], None)]),
    fam("get_or_default", ["get_or_default", "item_or_default", "nth_or_default", "at_or_default", "element_or_default"],
        [["xs", "index", "default"], ["items", "i", "fallback"], ["values", "position", "default"]],
        "return the item at $a1 in $a0, or $a2 when $a1 is negative or out of range",
        "def $name($a0, $a1, $a2):\n    if $a1 < 0 or $a1 >= len($a0):\n        return $a2\n    return $a0[$a1]",
        "def $name($a0, $a1, $a2):\n    return $a0[$a1]",
        "The code does not validate index bounds, so negative indexes wrap around and large indexes crash.",
        ["index", "bounds", "negative"],
        "def $name($a0, $a1, $a2):\n    result = $a2\n    if $a1 >= 0:\n        if $a1 < len($a0):\n            result = $a0[$a1]\n    return result",
        [([[10, 20], 1, 0], 20), ([[10, 20], 5, 0], 0), ([[10, 20], -1, 0], 0)],
        [([[], 0, 9], 9), ([[10], 0, 9], 10)]),
    fam("parse_int_or", ["parse_int_or", "int_or_default", "read_int_or", "number_or_fallback", "parse_number_or"],
        [["text", "fallback"], ["s", "default"], ["raw", "fallback"]],
        "parse $a0 as a stripped integer, or return $a1 when it is not a valid integer",
        "def $name($a0, $a1):\n    try:\n        return int(str($a0).strip())\n    except (TypeError, ValueError):\n        return $a1",
        "def $name($a0, $a1):\n    return int($a0)",
        "The int conversion raises on invalid text because there is no fallback handling.",
        ["int", "invalid", "fallback"],
        "def $name($a0, $a1):\n    result = $a1\n    try:\n        result = int(str($a0).strip())\n    except (TypeError, ValueError):\n        pass\n    return result",
        [(["42", 0], 42), ([" abc ", 7], 7), (["-5", 0], -5)],
        [(["", 3], 3), (["007", 0], 7), (["3.5", 9], 9)]),
    fam("count_above", ["count_above", "count_over", "how_many_above", "count_greater_than", "count_exceeding"],
        [["xs", "threshold"], ["values", "limit"], ["scores", "cutoff"]],
        "count values in $a0 that are strictly greater than $a1",
        "def $name($a0, $a1):\n    return sum(1 for x in $a0 if x > $a1)",
        "def $name($a0, $a1):\n    return sum(1 for x in $a0 if x >= $a1)",
        "The code uses greater than or equal, so values equal to the threshold are counted even though the rule is strictly greater.",
        ["equal", "strictly", "threshold"],
        "def $name($a0, $a1):\n    total = 0\n    for x in $a0:\n        if x > $a1:\n            total += 1\n    return total",
        [([[1, 5, 5, 9], 5], 1), ([[], 0], 0), ([[6, 7], 5], 2)],
        [([[5], 5], 0), ([[-1, 0, 1], 0], 1)]),
    fam("average_or_zero", ["average_or_zero", "mean_or_zero", "average_value", "mean_value_or_zero", "average_or_empty"],
        [["xs"], ["values"], ["numbers"]],
        "return the average of $a0, or 0 when $a0 is empty",
        "def $name($a0):\n    if not $a0:\n        return 0\n    return sum($a0) / len($a0)",
        "def $name($a0):\n    return sum($a0) / len($a0)",
        "The code divides by the length without an empty guard, so an empty list causes division by zero.",
        ["empty", "length", "zero"],
        "def $name($a0):\n    result = 0\n    if len($a0) > 0:\n        result = sum($a0) / len($a0)\n    return result",
        [([[2, 4]], 3), ([[]], 0), ([[5]], 5)],
        [([[-2, 2]], 0), ([[1, 2]], 1.5)]),
    fam("unique_preserve", ["unique_in_order", "dedupe_preserve_order", "unique_values", "first_seen_unique", "unique_keep_order"],
        [["xs"], ["items"], ["values"]],
        "return unique values from $a0 preserving first occurrence order",
        "def $name($a0):\n    seen = set()\n    result = []\n    for x in $a0:\n        if x not in seen:\n            seen.add(x)\n            result.append(x)\n    return result",
        "def $name($a0):\n    return list(set($a0))",
        "Converting to a set loses the original order, so first occurrence order is not preserved.",
        ["set", "order"],
        "def $name($a0):\n    result = []\n    for x in $a0:\n        if x not in result:\n            result.append(x)\n    return result",
        [([[3, 1, 3, 2, 1]], [3, 1, 2]), ([[]], []), ([[1, 1, 1]], [1])],
        [([[2, 2, 1]], [2, 1]), ([["b", "a", "b"]], ["b", "a"])]),
    fam("group_by_key", ["group_by_key", "group_rows_by", "bucket_by_key", "group_items_by", "group_by_field"],
        [["records", "key"], ["rows", "field"], ["items", "key"]],
        "group $a0 into a dict by each record value at $a1, using 'missing' when $a1 is absent",
        "def $name($a0, $a1):\n    groups = {}\n    for record in $a0:\n        value = record.get($a1, 'missing')\n        groups.setdefault(value, []).append(record)\n    return groups",
        "def $name($a0):\n    return {}",
        "The function signature omits the key argument, so the grouping field is unavailable inside the function.",
        ["signature", "key"],
        "def $name($a0, $a1):\n    groups = {}\n    for record in $a0:\n        value = record.get($a1, 'missing')\n        if value not in groups:\n            groups[value] = []\n        groups[value].append(record)\n    return groups",
        [([[{"kind": "a", "id": 1}, {"kind": "b", "id": 2}, {"kind": "a", "id": 3}], "kind"],
          {"a": [{"kind": "a", "id": 1}, {"kind": "a", "id": 3}], "b": [{"kind": "b", "id": 2}]}),
         ([[{"id": 1}], "kind"], {"missing": [{"id": 1}]})],
        [([[], "kind"], {}), ([[{"kind": "a"}], "kind"], {"a": [{"kind": "a"}]})]),
    fam("merge_override", ["merge_override", "merge_dicts_override", "combine_mappings", "overlay_dict", "merge_with_updates"],
        [["base", "updates"], ["left", "right"], ["defaults", "overrides"]],
        "return a new dict from $a0 updated by $a1, so $a1 values win",
        "def $name($a0, $a1):\n    result = dict($a0)\n    result.update($a1)\n    return result",
        "def $name($a0, $a1):\n    result = dict($a1)\n    result.update($a0)\n    return result",
        "The update order is reversed, so old base values override the new update values.",
        ["update", "order", "override"],
        "def $name($a0, $a1):\n    result = {}\n    for key in $a0:\n        result[key] = $a0[key]\n    for key in $a1:\n        result[key] = $a1[key]\n    return result",
        [([{"a": 1, "b": 2}, {"b": 9, "c": 3}], {"a": 1, "b": 9, "c": 3}),
         ([{}, {"a": 1}], {"a": 1})],
        [([{"a": 1}, {}], {"a": 1}), ([{}, {}], {})]),
    fam("flatten_once", ["flatten_once", "flatten_lists", "join_sublists", "flatten_one_level", "flatten_groups"],
        [["xss"], ["groups"], ["rows"]],
        "flatten $a0 by one level into a single list",
        "def $name($a0):\n    return [item for sub in $a0 for item in sub]",
        "def $name($a0):\n    return $a0",
        "The code returns the nested list without flattening the inner lists.",
        ["nested", "flatten", "inner"],
        "def $name($a0):\n    result = []\n    for sub in $a0:\n        for item in sub:\n            result.append(item)\n    return result",
        [([[[1, 2], [3], []]], [1, 2, 3]), ([[]], []), ([[[1]]], [1])],
        [([[[], []]], []), ([[["a"], ["b", "c"]]], ["a", "b", "c"])]),
    fam("chunk_list", ["chunk_list", "split_chunks", "batch_items", "chunks_of", "make_batches"],
        [["xs", "size"], ["items", "batch_size"], ["values", "width"]],
        "split $a0 into chunks of $a1 items, return an empty list when $a1 is 0 or negative",
        "def $name($a0, $a1):\n    if $a1 <= 0:\n        return []\n    return [$a0[i:i + $a1] for i in range(0, len($a0), $a1)]",
        "def $name($a0, $a1):\n    return [$a0[i:i + $a1] for i in range(0, len($a0), $a1)]",
        "The range step uses the size without a guard, so zero or negative size is invalid.",
        ["size", "step", "guard"],
        "def $name($a0, $a1):\n    result = []\n    if $a1 > 0:\n        i = 0\n        while i < len($a0):\n            result.append($a0[i:i + $a1])\n            i += $a1\n    return result",
        [([[1, 2, 3, 4, 5], 2], [[1, 2], [3, 4], [5]]), ([[], 3], []), ([[1, 2], 0], [])],
        [([[1], 5], [[1]]), ([[1, 2], -1], [])]),
    fam("take_last", ["take_last", "last_items", "tail_items", "final_items", "ending_items"],
        [["xs", "count"], ["items", "n"], ["values", "limit"]],
        "return the last $a1 items from $a0, return an empty list when $a1 is 0 or negative",
        "def $name($a0, $a1):\n    if $a1 <= 0:\n        return []\n    return $a0[-$a1:]",
        "def $name($a0, $a1):\n    return $a0[-$a1:]",
        "Slicing with negative zero is the same as slicing from zero, so a count of zero returns the whole list.",
        ["zero", "slicing", "whole"],
        "def $name($a0, $a1):\n    result = []\n    if $a1 > 0:\n        start = max(0, len($a0) - $a1)\n        result = $a0[start:]\n    return result",
        [([[1, 2, 3], 2], [2, 3]), ([[1, 2], 0], []), ([[1], 5], [1])],
        [([[1, 2], -1], []), ([[], 2], [])]),
    fam("repeat_text", ["repeat_text", "repeat_word", "echo_text", "repeat_label", "duplicate_text"],
        [["text", "count"], ["s", "n"], ["word", "times"]],
        "return $a0 repeated $a1 times, or an empty string when $a1 is 0 or negative",
        "def $name($a0, $a1):\n    if $a1 <= 0:\n        return ''\n    return $a0 * $a1",
        "def $name($a0, $a1):\n    return $a0 * ($a1 + 1)",
        "The code repeats the text one extra time because the count is increased by one.",
        ["extra", "count", "one"],
        "def $name($a0, $a1):\n    parts = []\n    i = 0\n    while i < $a1:\n        parts.append($a0)\n        i += 1\n    return ''.join(parts)",
        [(["ab", 3], "ababab"), (["x", 0], ""), (["x", 1], "x")],
        [(["x", -2], ""), (["", 5], "")]),
    fam("normalize_spaces", ["normalize_spaces", "clean_spaces", "collapse_spaces", "tidy_text", "normalize_whitespace"],
        [["text"], ["s"], ["raw"]],
        "strip $a0 and collapse every whitespace run into one space",
        "def $name($a0):\n    return ' '.join($a0.split())",
        "def $name($a0):\n    return $a0.strip()",
        "Strip only removes whitespace at the ends, so internal whitespace runs remain unchanged.",
        ["strip", "internal", "whitespace"],
        "def $name($a0):\n    parts = $a0.split()\n    result = ''\n    for i, part in enumerate(parts):\n        if i > 0:\n            result += ' '\n        result += part\n    return result",
        [(["  a   b  c "], "a b c"), ([""], ""), (["one"], "one")],
        [([" a\t b\n c "], "a b c"), (["   "], "")]),
    fam("count_vowels", ["count_vowels", "vowel_count", "count_vowel_letters", "how_many_vowels", "tally_vowels"],
        [["text"], ["s"], ["word"]],
        "count vowels in $a0 case-insensitively",
        "def $name($a0):\n    return sum(1 for ch in $a0.lower() if ch in 'aeiou')",
        "def $name($a0):\n    return sum(1 for ch in $a0 if ch in 'aeiou')",
        "The code checks lowercase vowels without making the input lowercase, so uppercase vowels are missed.",
        ["lowercase", "uppercase", "vowels"],
        "def $name($a0):\n    total = 0\n    for ch in $a0:\n        if ch.lower() in 'aeiou':\n            total += 1\n    return total",
        [(["hello"], 2), (["AEI"], 3), (["xyz"], 0)],
        [([""], 0), (["AaEe"], 4)]),
    fam("discount", ["apply_discount", "discounted_price", "price_after_discount", "sale_price", "reduce_price"],
        [["price", "percent"], ["amount", "rate"], ["cost", "percent_off"]],
        "return $a0 reduced by $a1 percent, with $a1 clamped between 0 and 100",
        "def $name($a0, $a1):\n    p = max(0, min(100, $a1))\n    return $a0 * (1 - p / 100)",
        "def $name($a0, $a1):\n    return $a0 - $a1",
        "The code subtracts the percent value directly instead of taking that percentage of the price.",
        ["percent", "percentage", "price"],
        "def $name($a0, $a1):\n    p = $a1\n    if p < 0:\n        p = 0\n    if p > 100:\n        p = 100\n    return $a0 - ($a0 * p / 100)",
        [([100, 10], 90), ([50, 0], 50), ([80, 100], 0)],
        [([80, 150], 0), ([80, -10], 80)]),
    fam("lookup_default", ["lookup_or_default", "value_or_default", "get_value_or", "fetch_or_default", "lookup_value_or"],
        [["data", "key", "default"], ["mapping", "name", "fallback"], ["record", "field", "default"]],
        "return $a0[$a1] when $a1 is present, otherwise return $a2",
        "def $name($a0, $a1, $a2):\n    return $a0[$a1] if $a1 in $a0 else $a2",
        "def $name($a0, $a1, $a2):\n    return $a0[$a1]",
        "Direct indexing raises KeyError when the key is missing instead of returning the default.",
        ["keyerror", "missing", "default"],
        "def $name($a0, $a1, $a2):\n    result = $a2\n    if $a1 in $a0:\n        result = $a0[$a1]\n    return result",
        [([{"a": 1}, "a", 9], 1), ([{}, "x", 9], 9), ([{"a": None}, "a", 9], None)],
        [([{"a": 0}, "a", 9], 0), ([{"a": False}, "a", 9], False)]),
    fam("remove_value", ["remove_all", "drop_value", "without_value", "remove_matches", "filter_out_value"],
        [["xs", "value"], ["items", "target"], ["values", "remove"]],
        "return a new list from $a0 with every occurrence of $a1 removed",
        "def $name($a0, $a1):\n    return [x for x in $a0 if x != $a1]",
        "def $name($a0, $a1):\n    result = list($a0)\n    if $a1 in result:\n        result.remove($a1)\n    return result",
        "List remove deletes only the first occurrence, so duplicate matching values remain.",
        ["first", "occurrence", "duplicate"],
        "def $name($a0, $a1):\n    result = []\n    for x in $a0:\n        if x != $a1:\n            result.append(x)\n    return result",
        [([[1, 2, 1, 3, 1], 1], [2, 3]), ([[1, 2], 9], [1, 2]), ([[], 1], [])],
        [([[0, 1, 0], 0], [1]), ([["a", "b", "a"], "a"], ["b"])]),
    fam("join_parts", ["join_parts", "join_words_with", "connect_parts", "join_labels", "join_values_with"],
        [["parts", "sep"], ["words", "separator"], ["items", "glue"]],
        "join every item in $a0 as text using $a1 as the separator",
        "def $name($a0, $a1):\n    return $a1.join(str(part) for part in $a0)",
        "def $name($a0, $a1):\n    return $a1.join($a0)",
        "Join requires strings, but the code does not convert numbers to text before joining.",
        ["join", "strings", "convert"],
        "def $name($a0, $a1):\n    result = ''\n    for i, part in enumerate($a0):\n        if i > 0:\n            result += $a1\n        result += str(part)\n    return result",
        [([["a", "b"], "-"], "a-b"), ([[1, 2], ","], "1,2"), ([[], "-"], "")],
        [([[0], "-"], "0"), ([["a"], "-"], "a")]),
    fam("split_strip", ["split_and_strip", "split_clean", "parse_parts", "split_trimmed", "split_parts_clean"],
        [["text", "sep"], ["s", "separator"], ["raw", "delimiter"]],
        "split $a0 by $a1, strip each part, and drop empty parts",
        "def $name($a0, $a1):\n    return [part.strip() for part in $a0.split($a1) if part.strip()]",
        "def $name($a0, $a1):\n    return $a0.split($a1)",
        "Split alone leaves surrounding spaces and empty parts in the result.",
        ["split", "spaces", "empty"],
        "def $name($a0, $a1):\n    result = []\n    for part in $a0.split($a1):\n        cleaned = part.strip()\n        if cleaned:\n            result.append(cleaned)\n    return result",
        [(["a, b,,c", ","], ["a", "b", "c"]), (["", ","], []), ([" a | b ", "|"], ["a", "b"])],
        [([" , , ", ","], []), (["one", ","], ["one"])]),
    fam("sign_label", ["sign_label", "number_sign", "sign_name", "label_sign", "sign_word"],
        [["value"], ["n"], ["number"]],
        "return 'positive' when $a0 is above 0, 'negative' when below 0, and 'zero' when equal to 0",
        "def $name($a0):\n    if $a0 > 0:\n        return 'positive'\n    if $a0 < 0:\n        return 'negative'\n    return 'zero'",
        "def $name($a0):\n    if $a0 >= 0:\n        return 'positive'\n    return 'negative'",
        "Zero is grouped with positive numbers because the comparison uses greater than or equal.",
        ["zero", "positive", "equal"],
        "def $name($a0):\n    result = 'zero'\n    if $a0 > 0:\n        result = 'positive'\n    else:\n        if $a0 < 0:\n            result = 'negative'\n    return result",
        [([5], "positive"), ([-2], "negative"), ([0], "zero")],
        [([0.0], "zero"), ([0.1], "positive")]),
    fam("filter_min_length", ["filter_min_length", "keep_long_enough", "words_at_least", "long_enough_words", "keep_min_length"],
        [["words", "min_len"], ["items", "minimum"], ["names", "limit"]],
        "keep items from $a0 whose length is at least $a1",
        "def $name($a0, $a1):\n    return [x for x in $a0 if len(x) >= $a1]",
        "def $name($a0, $a1):\n    return [x for x in $a0 if len(x) > $a1]",
        "The code uses strictly greater than, so items with length exactly equal to the minimum are excluded.",
        ["exactly", "minimum", "greater"],
        "def $name($a0, $a1):\n    result = []\n    for x in $a0:\n        if len(x) >= $a1:\n            result.append(x)\n    return result",
        [([["a", "bb", "ccc"], 2], ["bb", "ccc"]), ([[], 1], []), ([["aaa"], 3], ["aaa"])],
        [([["bb"], 2], ["bb"]), ([[""], 0], [""])]),
    fam("map_add", ["add_to_each", "map_add", "increase_each", "offset_values", "add_amount_each"],
        [["xs", "amount"], ["values", "delta"], ["numbers", "add"]],
        "return a new list with $a1 added to every value in $a0",
        "def $name($a0, $a1):\n    return [x + $a1 for x in $a0]",
        "def $name($a0, $a1):\n    return list($a0) + [$a1]",
        "The code appends the amount as a new item instead of adding it to each existing value.",
        ["appends", "amount", "each"],
        "def $name($a0, $a1):\n    result = []\n    for x in $a0:\n        result.append(x + $a1)\n    return result",
        [([[1, 2], 10], [11, 12]), ([[], 5], []), ([[-1], 1], [0])],
        [([[0], 0], [0]), ([[1.5], 0.5], [2.0])]),
    fam("sort_by_length", ["sort_by_length", "order_by_length", "shortest_first", "sort_words_by_size", "length_order"],
        [["words"], ["names"], ["items"]],
        "sort $a0 by length first and alphabetically for equal lengths",
        "def $name($a0):\n    return sorted($a0, key=lambda x: (len(x), x))",
        "def $name($a0):\n    return sorted($a0)",
        "The code sorts alphabetically only and ignores the length key.",
        ["alphabetically", "length", "key"],
        "def $name($a0):\n    result = list($a0)\n    result.sort(key=lambda x: (len(x), x))\n    return result",
        [([["ccc", "a", "bb"]], ["a", "bb", "ccc"]), ([["bb", "aa", "c"]], ["c", "aa", "bb"]), ([[]], [])],
        [([["b", "a"]], ["a", "b"]), ([["aa", "b", "cc"]], ["b", "aa", "cc"])]),
    fam("within_range", ["within_range", "in_range_inclusive", "between_inclusive", "is_between", "inside_range"],
        [["value", "low", "high"], ["x", "minimum", "maximum"], ["amount", "start", "end"]],
        "return True when $a0 is between $a1 and $a2 inclusive",
        "def $name($a0, $a1, $a2):\n    return $a1 <= $a0 <= $a2",
        "def $name($a0, $a1, $a2):\n    return $a1 < $a0 < $a2",
        "Strict comparisons exclude both endpoints even though the range is inclusive.",
        ["strict", "endpoints", "inclusive"],
        "def $name($a0, $a1, $a2):\n    result = False\n    if $a0 >= $a1:\n        if $a0 <= $a2:\n            result = True\n    return result",
        [([5, 0, 10], True), ([0, 0, 10], True), ([10, 0, 10], True)],
        [([-1, 0, 10], False), ([11, 0, 10], False)]),
    fam("factorial_guard", ["factorial_or_zero", "safe_factorial", "factorial_value", "fact_or_zero", "factorial_checked"],
        [["n"], ["value"], ["number"]],
        "return the factorial of $a0, return 1 for 0 and 0 for negative values",
        "def $name($a0):\n    if $a0 < 0:\n        return 0\n    result = 1\n    for i in range(2, $a0 + 1):\n        result *= i\n    return result",
        "def $name($a0):\n    result = 1\n    for i in range(1, $a0):\n        result *= i\n    return result",
        "The loop range stops before the target number and negative values are not guarded, so the result is off by one factor.",
        ["range", "before", "negative"],
        "def $name($a0):\n    if $a0 < 0:\n        return 0\n    result = 1\n    i = 2\n    while i <= $a0:\n        result *= i\n        i += 1\n    return result",
        [([5], 120), ([0], 1), ([-3], 0)],
        [([1], 1), ([4], 24)]),
    fam("rectangle_area", ["rectangle_area", "box_area", "rect_area_safe", "area_or_zero", "rectangle_size"],
        [["width", "height"], ["w", "h"], ["x_size", "y_size"]],
        "return $a0 times $a1, or 0 when either dimension is negative",
        "def $name($a0, $a1):\n    if $a0 < 0 or $a1 < 0:\n        return 0\n    return $a0 * $a1",
        "def $name($a0, $a1):\n    return $a0 * $a1",
        "The code multiplies negative dimensions without a guard, so invalid sizes produce a nonzero area.",
        ["negative", "dimensions", "guard"],
        "def $name($a0, $a1):\n    result = 0\n    if $a0 >= 0:\n        if $a1 >= 0:\n            result = $a0 * $a1\n    return result",
        [([3, 4], 12), ([-3, 4], 0), ([0, 5], 0)],
        [([3, -4], 0), ([2.5, 2], 5.0)]),
    fam("shipping_total", ["shipping_total", "delivery_cost", "shipping_price", "postage_total", "freight_cost"],
        [["weight", "base", "per_kg"], ["mass", "base_fee", "rate"], ["kg", "fixed", "unit_price"]],
        "return $a1 plus the non-negative part of $a0 times $a2",
        "def $name($a0, $a1, $a2):\n    return $a1 + max($a0, 0) * $a2",
        "def $name($a0, $a1, $a2):\n    return $a1 + $a0 * $a2",
        "Negative weight reduces the total below the base fee because the weight is not clamped at zero.",
        ["negative", "weight", "base"],
        "def $name($a0, $a1, $a2):\n    usable = $a0\n    if usable < 0:\n        usable = 0\n    return $a1 + usable * $a2",
        [([2, 10, 3], 16), ([0, 10, 3], 10), ([-2, 10, 3], 10)],
        [([1.5, 5, 2], 8), ([3, 0, 2], 6)]),
    fam("count_by_word", ["count_by_word", "word_counts", "count_words_map", "tally_words", "word_frequency"],
        [["text"], ["s"], ["sentence"]],
        "count lowercase words in $a0 split by whitespace",
        "def $name($a0):\n    counts = {}\n    for word in $a0.lower().split():\n        counts[word] = counts.get(word, 0) + 1\n    return counts",
        "def $name($a0):\n    counts = {}\n    for word in $a0.split():\n        counts[word] = counts.get(word, 0) + 1\n    return counts",
        "The code does not lowercase the text, so the same word with different case is counted separately.",
        ["lowercase", "case", "separately"],
        "def $name($a0):\n    counts = {}\n    for raw in $a0.split():\n        word = raw.lower()\n        if word in counts:\n            counts[word] += 1\n        else:\n            counts[word] = 1\n    return counts",
        [(["Cat cat dog"], {"cat": 2, "dog": 1}), ([""], {}), (["a a b"], {"a": 2, "b": 1})],
        [(["One"], {"one": 1}), (["a  A"], {"a": 2})]),
    fam("sum_even", ["sum_even", "total_even", "sum_even_numbers", "even_total", "add_even_values"],
        [["xs"], ["values"], ["numbers"]],
        "return the sum of even numbers in $a0",
        "def $name($a0):\n    return sum(x for x in $a0 if x % 2 == 0)",
        "def $name($a0):\n    return sum($a0)",
        "The code adds every number because the even number filter is missing, so odd numbers are included.",
        ["even", "filter", "odd"],
        "def $name($a0):\n    total = 0\n    for x in $a0:\n        if x % 2 == 0:\n            total += x\n    return total",
        [([[1, 2, 3, 4]], 6), ([[]], 0), ([[-2, -1]], -2)],
        [([[0, 1]], 0), ([[2, 4, 6]], 12)]),
    fam("product_or_one", ["product_or_one", "multiply_all", "product_values", "total_product", "multiply_values"],
        [["xs"], ["values"], ["numbers"]],
        "return the product of values in $a0, or 1 when $a0 is empty",
        "def $name($a0):\n    result = 1\n    for x in $a0:\n        result *= x\n    return result",
        "def $name($a0):\n    result = 0\n    for x in $a0:\n        result *= x\n    return result",
        "The accumulator starts at zero, so multiplying by every value keeps the product at zero.",
        ["accumulator", "zero", "product"],
        "def $name($a0):\n    result = 1\n    i = 0\n    while i < len($a0):\n        result = result * $a0[i]\n        i += 1\n    return result",
        [([[2, 3, 4]], 24), ([[]], 1), ([[5]], 5)],
        [([[2, 0, 9]], 0), ([[-2, 3]], -6)]),
    fam("max_or_default", ["max_or_default", "largest_or", "maximum_or_default", "biggest_or", "highest_or_default"],
        [["xs", "default"], ["values", "fallback"], ["numbers", "default"]],
        "return the maximum value in $a0, or $a1 when $a0 is empty",
        "def $name($a0, $a1):\n    if not $a0:\n        return $a1\n    return max($a0)",
        "def $name($a0, $a1):\n    return max($a0)",
        "Calling max on an empty list raises ValueError because there is no empty guard.",
        ["max", "empty", "valueerror"],
        "def $name($a0, $a1):\n    result = $a1\n    for x in $a0:\n        if result == $a1 and x == $a0[0]:\n            result = x\n        elif x > result:\n            result = x\n    return result",
        [([[1, 9, 3], 0], 9), ([[], 7], 7), ([[-5, -2], 0], -2)],
        [([[0], 7], 0), ([[4, 4], 0], 4)]),
    fam("min_or_default", ["min_or_default", "smallest_or", "minimum_or_default", "lowest_or_default", "least_or"],
        [["xs", "default"], ["values", "fallback"], ["numbers", "default"]],
        "return the minimum value in $a0, or $a1 when $a0 is empty",
        "def $name($a0, $a1):\n    if not $a0:\n        return $a1\n    return min($a0)",
        "def $name($a0, $a1):\n    return min($a0)",
        "Calling min on an empty list raises ValueError because there is no empty guard.",
        ["min", "empty", "valueerror"],
        "def $name($a0, $a1):\n    result = $a1\n    for x in $a0:\n        if result == $a1 and x == $a0[0]:\n            result = x\n        elif x < result:\n            result = x\n    return result",
        [([[4, 2, 8], 0], 2), ([[], 7], 7), ([[-5, -2], 0], -5)],
        [([[0], 7], 0), ([[4, 4], 9], 4)]),
    fam("index_or_default", ["index_or_default", "find_index_or", "position_or_default", "locate_or", "first_index_or"],
        [["xs", "value", "default"], ["items", "target", "fallback"], ["values", "needle", "default"]],
        "return the first index of $a1 in $a0, or $a2 when $a1 is missing",
        "def $name($a0, $a1, $a2):\n    for i, x in enumerate($a0):\n        if x == $a1:\n            return i\n    return $a2",
        "def $name($a0, $a1, $a2):\n    return $a0.index($a1)",
        "List index raises ValueError when the value is missing instead of returning the default.",
        ["index", "valueerror", "missing"],
        "def $name($a0, $a1, $a2):\n    result = $a2\n    i = 0\n    while i < len($a0):\n        if $a0[i] == $a1:\n            result = i\n            break\n        i += 1\n    return result",
        [([[10, 20, 20], 20, -1], 1), ([[10], 99, -1], -1), ([[5], 5, -1], 0)],
        [([[], 1, -1], -1), ([[0, False], False, -1], 0)]),
    fam("merge_unique", ["merge_unique", "union_in_order", "combine_unique", "merge_without_dupes", "join_unique"],
        [["left", "right"], ["first", "second"], ["a", "b"]],
        "combine $a0 and $a1 preserving order without duplicates",
        "def $name($a0, $a1):\n    result = []\n    for x in list($a0) + list($a1):\n        if x not in result:\n            result.append(x)\n    return result",
        "def $name($a0, $a1):\n    return list($a0) + list($a1)",
        "The code concatenates both lists without removing duplicates, so repeated values appear more than once.",
        ["concatenates", "duplicates", "removing"],
        "def $name($a0, $a1):\n    result = []\n    for source in ($a0, $a1):\n        for x in source:\n            if x not in result:\n                result.append(x)\n    return result",
        [([[1, 2], [2, 3]], [1, 2, 3]), ([[], [1]], [1]), ([[1, 1], []], [1])],
        [([[], []], []), ([["b"], ["a", "b"]], ["b", "a"])]),
    fam("dict_value_sum", ["sum_values", "total_mapping_values", "sum_dict_values", "mapping_total", "values_total"],
        [["data"], ["mapping"], ["scores"]],
        "return the sum of numeric values in $a0, or 0 when $a0 is empty",
        "def $name($a0):\n    return sum($a0.values())",
        "def $name($a0):\n    return sum($a0)",
        "Iterating a dict yields its keys, so the code sums keys instead of values.",
        ["keys", "values", "dict"],
        "def $name($a0):\n    total = 0\n    for key in $a0:\n        total += $a0[key]\n    return total",
        [([{"a": 2, "b": 3}], 5), ([{}], 0), ([{"x": -1, "y": 1}], 0)],
        [([{"x": 0}], 0), ([{"x": 1.5, "y": 0.5}], 2.0)]),
    fam("title_words", ["title_words", "title_case_words", "capitalize_words", "heading_text", "title_text"],
        [["text"], ["s"], ["title"]],
        "return $a0 with each word capitalized and whitespace collapsed",
        "def $name($a0):\n    return ' '.join(word.capitalize() for word in $a0.split())",
        "def $name($a0):\n    return $a0.capitalize()",
        "Capitalize changes only the first character of the whole string, so later words are not title cased.",
        ["capitalize", "first", "words"],
        "def $name($a0):\n    result = []\n    for word in $a0.split():\n        result.append(word.capitalize())\n    return ' '.join(result)",
        [(["hello WORLD"], "Hello World"), (["  a   b "], "A B"), ([""], "")],
        [(["one"], "One"), (["a b c"], "A B C")]),
    fam("reverse_words", ["reverse_words", "flip_word_order", "words_reversed", "reverse_sentence", "backward_words"],
        [["text"], ["s"], ["sentence"]],
        "return the words in $a0 in reverse order with single spaces",
        "def $name($a0):\n    return ' '.join(reversed($a0.split()))",
        "def $name($a0):\n    return $a0[::-1]",
        "The slice reverses characters instead of reversing word order.",
        ["characters", "word", "order"],
        "def $name($a0):\n    words = $a0.split()\n    result = []\n    i = len(words) - 1\n    while i >= 0:\n        result.append(words[i])\n        i -= 1\n    return ' '.join(result)",
        [(["one two three"], "three two one"), ([""], ""), (["hello"], "hello")],
        [([" a  b "], "b a"), (["x y"], "y x")]),
    fam("contains_value", ["contains_value", "has_value", "includes_item", "value_present", "contains_item"],
        [["xs", "value"], ["items", "target"], ["values", "needle"]],
        "return True when $a1 is present in $a0",
        "def $name($a0, $a1):\n    return $a1 in $a0",
        "def $name($a0, $a1):\n    return $a0[0] == $a1",
        "The code checks only the first item, so later matches are missed and an empty list crashes.",
        ["first", "later", "empty"],
        "def $name($a0, $a1):\n    found = False\n    for x in $a0:\n        if x == $a1:\n            found = True\n    return found",
        [([[1, 2, 3], 3], True), ([[], 1], False), ([[1], 2], False)],
        [([[0], 0], True), ([["a"], "b"], False)]),
]

REGRESSION_FAMILIES = {
    "clamp", "safe_divide", "first_or_default", "get_or_default", "parse_int_or",
    "average_or_zero", "lookup_default", "max_or_default", "min_or_default",
    "within_range", "sign_label", "contains_value",
}
EDGE_FAMILIES = {
    "clamp", "safe_divide", "first_or_default", "get_or_default", "parse_int_or",
    "average_or_zero", "chunk_list", "take_last", "lookup_default", "discount",
    "factorial_guard", "rectangle_area", "shipping_total", "max_or_default",
    "min_or_default", "index_or_default", "within_range", "sign_label",
}


def counts_for_total(total: int) -> dict[str, int]:
    if total <= 0 or total % 20 != 0:
        raise ValueError("total must be a positive multiple of 20")
    return {name: int(total * share) for name, share in PROPORTIONS.items()}


def _tests(raw):
    return [{"args": list(args), "expected": expected} for args, expected in raw]


def _render(template: str, name: str, args: list[str]) -> str:
    values = {"name": name}
    for i, arg in enumerate(args):
        values[f"a{i}"] = arg
    return Template(template).substitute(values)


def _example(name: str, test: dict[str, Any]) -> str:
    call_args = ", ".join(repr(x) for x in test["args"])
    return f"{name}({call_args}) returns {test['expected']!r}"


def _family_pool(category: str):
    if category == "regression":
        return [f for f in FAMILIES if f["id"] in REGRESSION_FAMILIES]
    if category == "edge_cases":
        return [f for f in FAMILIES if f["id"] in EDGE_FAMILIES]
    return FAMILIES


def _prompt(category, rng, name, args, spec, buggy, messy, example, edge_example):
    sig = f"{name}({', '.join(args)})"
    if category == "specification":
        return rng.choice([
            f"Write a function {sig} that will {spec}. Return code only. Example: {example}.",
            f"Implement {sig}: {spec}. Return code only. Example: {example}.",
            f"Create function {sig}. It must {spec}. Example: {example}. Return code only.",
            f"Write {sig} so it will {spec}. Example: {example}. Return code only.",
        ])
    if category == "bug_repair":
        return rng.choice([
            f"Fix this bug and return corrected code only:\n{buggy}\nIt must {spec}. Failing example: {example}.",
            f"Repair {sig}. Current code:\n{buggy}\nRequired behavior: {spec}. Example: {example}. Return corrected code only.",
            f"Debug and fix {sig}:\n{buggy}\nThe function must {spec}. Example: {example}. Return corrected code only.",
            f"Correct this implementation and return code only:\n{buggy}\nExpected behavior: {spec}. Example: {example}.",
        ])
    if category == "root_cause":
        return rng.choice([
            f"Diagnose this bug. Return the root cause only, no code:\n{buggy}\nIt must {spec}. Failing example: {example}.",
            f"Find the root cause of this bug. Do not write code:\n{buggy}\nRequired behavior: {spec}. Example: {example}.",
            f"Explain why this code fails in one sentence. No code:\n{buggy}\nIt must {spec}. Failing example: {example}.",
        ])
    if category == "edge_cases":
        return rng.choice([
            f"Write a function {sig} that will {spec}. Pay attention to edge cases. Edge example: {edge_example}. Return code only.",
            f"Implement {sig}: {spec}. Handle the edge case where {edge_example}. Return code only.",
            f"Create {sig}. It must {spec}, including this edge case: {edge_example}. Return code only.",
        ])
    if category == "regression":
        return rng.choice([
            f"Write a function {sig} that will {spec}. Return code only. Example: {example}.",
            f"Fix this bug and return corrected code only:\n{buggy}\nIt must {spec}. Example: {example}.",
            f"Implement {sig}: {spec}. Example: {example}. Return code only.",
        ])
    if category == "refactoring":
        return rng.choice([
            f"Refactor this code without changing behavior. Return code only:\n{messy}\nIt must {spec}. Example: {example}.",
            f"Clean up {sig} while keeping the same behavior:\n{messy}\nRequired behavior: {spec}. Return code only.",
            f"Rewrite this implementation more clearly, same behavior, code only:\n{messy}\nExample: {example}.",
        ])
    if category == "repository":
        caller, impl = rng.choice([
            ("app/service.py", "app/logic.py"),
            ("checkout/service.py", "checkout/pricing.py"),
            ("records/service.py", "records/groups.py"),
            ("text/service.py", "text/tools.py"),
            ("core/caller.py", "core/helpers.py"),
        ])
        return rng.choice([
            f"Repository context:\n- {caller} calls {sig} and expects it to {spec}.\n- The test checks {example}.\nCurrent implementation in {impl}:\n{buggy}\nFix the implementation and return corrected code only.",
            f"In this repository, {caller} depends on {sig} to {spec}. Example: {example}.\nCurrent code in {impl}:\n{buggy}\nRepair it and return corrected code only.",
            f"Repo files:\n{caller}: calls {sig}\n{impl}:\n{buggy}\nThe caller expects the function to {spec}. Example: {example}. Return corrected code only.",
        ])
    raise ValueError(category)


def _validate_record(record: dict[str, Any]) -> None:
    task = Task(
        record["id"], record["category"], record["prompt"],
        record["function_name"], record["args"], record["tests"], record["edge_tests"],
    )
    if record["output_type"] == "code":
        result = evaluate_code(task, record["target"])
        if not result["pass"]:
            raise ValueError(f"target failed {record['id']}: {result}")
    else:
        target = record["target"].lower()
        if "def " in target or "```" in target:
            raise ValueError(f"diagnosis contains code {record['id']}")
        missing = [k for k in record["keywords"] if k.lower() not in target]
        if missing:
            raise ValueError(f"diagnosis missing keywords {record['id']}: {missing}")
    source = record.get("source_code")
    if source and record["category"] in {"bug_repair", "root_cause", "repository"}:
        result = evaluate_code(task, source)
        if result["pass"]:
            raise ValueError(f"buggy source unexpectedly passes {record['id']}")
    if source and record["category"] == "refactoring":
        result = evaluate_code(task, source)
        if not result["pass"]:
            raise ValueError(f"messy source should pass {record['id']}: {result}")


def generate_dataset(total: int = 2000, seed: int = SEED):
    counts = counts_for_total(total)
    rng = random.Random(seed)
    seen_prompts: set[str] = set()
    by_category: dict[str, list[dict[str, Any]]] = {}

    for category, wanted in counts.items():
        records: list[dict[str, Any]] = []
        pool = _family_pool(category)
        attempts = 0
        while len(records) < wanted:
            attempts += 1
            if attempts > wanted * 200:
                raise RuntimeError(f"could not generate enough unique {category} records")
            family = rng.choice(pool)
            name = rng.choice(family["names"])
            if name in OLD_UNSEEN_NAMES:
                continue
            args = list(rng.choice(family["argsets"]))
            spec = _render(family["spec"], name, args)
            target_code = _render(family["target"], name, args)
            buggy = _render(family["buggy"], name, args)
            messy = _render(family["messy"], name, args)
            tests = _tests(family["tests"])
            edge = _tests(family["edge"])
            example = _example(name, rng.choice(tests))
            edge_example = _example(name, rng.choice(edge))
            prompt = _prompt(category, rng, name, args, spec, buggy, messy, example, edge_example)
            if prompt in seen_prompts:
                continue
            output_type = "diagnosis" if category == "root_cause" else "code"
            record = {
                "id": f"crv1_{category}_{len(records) + 1:04d}",
                "category": category,
                "family": family["id"],
                "output_type": output_type,
                "prompt": prompt,
                "target": family["root"] if output_type == "diagnosis" else target_code,
                "function_name": name,
                "args": args,
                "tests": tests,
                "edge_tests": edge,
            }
            if category in {"bug_repair", "root_cause", "repository"}:
                record["source_code"] = buggy
            if category == "refactoring":
                record["source_code"] = messy
            if output_type == "diagnosis":
                record["keywords"] = list(family["keywords"])
            _validate_record(record)
            seen_prompts.add(prompt)
            records.append(record)
        by_category[category] = records

    train: list[dict[str, Any]] = []
    validation: list[dict[str, Any]] = []
    split_counts: dict[str, dict[str, int]] = {}
    for category, records in by_category.items():
        shuffled = list(records)
        random.Random(seed + len(category)).shuffle(shuffled)
        val_count = int(round(len(shuffled) * 0.15))
        val = shuffled[:val_count]
        tr = shuffled[val_count:]
        for record in tr:
            record["split"] = "train"
        for record in val:
            record["split"] = "validation"
        train.extend(tr)
        validation.extend(val)
        split_counts[category] = {"total": len(records), "train": len(tr), "validation": len(val)}

    rng.shuffle(train)
    rng.shuffle(validation)
    train_prompts = {r["prompt"] for r in train}
    val_prompts = {r["prompt"] for r in validation}
    manifest = {
        "dataset": "ZYRQUEN Code Repair Dataset V1",
        "version": 1,
        "seed": seed,
        "total": total,
        "train": len(train),
        "validation": len(validation),
        "proportions": PROPORTIONS,
        "counts": counts,
        "split_counts": split_counts,
        "families": len(FAMILIES),
        "family_counts": dict(sorted(Counter(r["family"] for r in train + validation).items())),
        "prompt_duplicates": total - len(train_prompts | val_prompts),
        "train_validation_prompt_overlap": len(train_prompts & val_prompts),
        "old_unseen_names_excluded": sorted(OLD_UNSEEN_NAMES),
        "independent_unseen_included": False,
        "validation_rule": "validation is for checkpoint selection; independent unseen is reserved for EP40",
        "target_validation": "every code target passed code_repair_evaluator; every buggy source failed; every refactoring source passed",
        "format": "one JSON object per line with prompt and target; diagnosis targets contain no code",
    }
    if manifest["prompt_duplicates"] != 0 or manifest["train_validation_prompt_overlap"] != 0:
        raise ValueError("prompt leakage detected")
    return train, validation, manifest


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> str:
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--total", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    output = Path(args.output_dir) if args.output_dir else root / "data" / "code_repair_v1"
    output.mkdir(parents=True, exist_ok=True)
    train, validation, manifest = generate_dataset(args.total, args.seed)
    manifest["train_sha256"] = _write_jsonl(output / "train.jsonl", train)
    manifest["validation_sha256"] = _write_jsonl(output / "validation.jsonl", validation)
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print("DATASET_TOTAL", manifest["total"])
    print("DATASET_TRAIN", manifest["train"])
    print("DATASET_VALIDATION", manifest["validation"])
    for category in PROPORTIONS:
        item = manifest["split_counts"][category]
        print("CATEGORY", category, item["total"], item["train"], item["validation"])
    print("PROMPT_DUPLICATES", manifest["prompt_duplicates"])
    print("TRAIN_VALIDATION_OVERLAP", manifest["train_validation_prompt_overlap"])
    print("DATASET_READY", output)


if __name__ == "__main__":
    main()
