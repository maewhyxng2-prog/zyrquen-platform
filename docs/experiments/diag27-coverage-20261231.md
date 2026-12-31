# Diag27 Coverage Versus TARGETED2

Date: 2026-12-31
Status: CPU audit only. TARGETED2_BODY1 remains NOT RUN.

Script:
scripts/experiments/audit-diag27-coverage.py

## Summary

- Diag27 rows: 27
- Categories: refactoring 9, regression 9, specification 9
- Family covered by TARGETED2: 19 / 27
- Body pattern covered by TARGETED2: 23 / 27
- Exact function name present in selected TARGETED2 rows: 12 / 27

## Uncovered Families

discount, group_by_key, map_add, merge_unique, min_or_default,
parse_int_or, sort_by_length, title_words

These are 8 diag rows whose family is not in TARGETED2.
Four of them still use a covered body pattern: min_or_default,
title_words, map_add, sort_by_length.

## Uncovered Body Patterns

- Assign>For>Return: merge_unique, group_by_key
- Assign>Return: discount
- Try: parse_int_or

These 4 rows need body structures TARGETED2 does not teach.

## Base Pass Note

BASE_CR4 diag27 pass is crv1_regression_0006, family min_or_default.
That family is not in TARGETED2, but its If>Return pattern is covered.
Promotion must check this row does not regress while covered rows improve.

## Interpretation

TARGETED2 has a real chance to move diag27 because 19 rows share its
families and 23 rows share its body patterns. It is not expected to fix
parse_int_or, merge_unique, discount, or group_by_key directly.
If diag27 stays at 1, the next targeted set should add uncovered patterns
instead of repeating the same five templates.

## Board

Foundation 6/6. NAME60 BASE_CR4 name_ok 47/60, args_ok 42/60.
diag27 1/27. rows60 1/60. TARGETED1 rejected. BASE_CR4 kept.
