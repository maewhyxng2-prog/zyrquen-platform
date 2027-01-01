# Uncovered Pattern Selection Preview

Date: 2026-12-31
Status: CPU preview only. NOT APPROVED TO TRAIN.
Measure TARGETED2_BODY1 against BASE_CR4 first.

Script:
scripts/experiments/preview-uncovered-pattern-selection.py

Seed: 20270102. Rows per family: 12. Families: 8. Selected rows: 96.

## Summary

- Function name also in validation: 51 / 96
- Patterns: Assign>For>Return 48, Try 12, For>Return 12,
  If>Assign>For>Return 12, Assign>Return 12
- Categories: bug_repair 36, specification 25, refactoring 18,
  edge_cases 10, repository 5, regression 2

Category warning: regression is only 2 / 96 in this preview.
If this becomes a training set later, replay and gates must protect
regression and foundation. Do not train it as-is without a new decision.

## Per Family

| Family | Available | Function in validation | Pattern | Target bytes avg |
| --- | ---: | ---: | --- | ---: |
| count_by_word | 25 | 10 / 12 | Assign>For>Return | 145.0 |
| group_by_key | 27 | 6 / 12 | Assign>For>Return | 185.1 |
| merge_unique | 32 | 8 / 12 | Assign>For>Return | 157.9 |
| product_or_one | 17 | 9 / 12 | Assign>For>Return | 98.9 |
| parse_int_or | 57 | 0 / 12 | Try | 140.7 |
| index_or_default | 44 | 0 / 12 | For>Return | 142.2 |
| factorial_guard | 39 | 12 / 12 | If>Assign>For>Return | 150.3 |
| discount | 24 | 6 / 12 | Assign>Return | 103.7 |

## Interpretation

This preview covers exactly the five body patterns TARGETED2 does not teach.
parse_int_or and index_or_default selections are clean on function name.
factorial_guard selection is fully name-overlapping with validation.
group_by_key remains the longest template.

Use this only as a prepared option if TARGETED2 fails to move diag27
or rows60. It is not a training approval.

## Board

Foundation 6/6. NAME60 BASE_CR4 name_ok 47/60, args_ok 42/60.
diag27 1/27. rows60 1/60. TARGETED1 rejected. BASE_CR4 kept.
