# Family Pattern Map

Date: 2026-12-31
Status: CPU audit only. No training run.

Script:
scripts/experiments/audit-family-patterns.py

## Summary

- Families: 40
- Every family has exactly one body statement pattern in available train rows.
- Body patterns total: 10
- TARGETED2 covers 5 patterns.
- Patterns not covered by TARGETED2: Assign>For>Return, Try, For>Return,
  If>Assign>For>Return, Assign>Return.

## Pattern Counts In Available Train Rows

| Pattern | Rows | In TARGETED2 |
| --- | ---: | --- |
| Return | 561 | yes |
| If>Return | 474 | yes |
| Assign>For>Return | 101 | no |
| If>If>Return | 98 | yes |
| Try | 57 | no |
| For>Return | 44 | no |
| If>Assign>For>Return | 39 | no |
| Assign>Assign>For>Return | 29 | yes |
| Assign>Return | 24 | no |
| Assign>Expr>Return | 18 | yes |

## Diag27 Uncovered Families

| Family | Available | Function not in validation | Pattern | Target bytes avg |
| --- | ---: | ---: | --- | ---: |
| discount | 24 | 6 | Assign>Return | 102.1 |
| group_by_key | 27 | 6 | Assign>For>Return | 185.9 |
| map_add | 33 | 16 | Return | 69.2 |
| merge_unique | 32 | 4 | Assign>For>Return | 160.2 |
| min_or_default | 61 | 0 | If>Return | 97.9 |
| parse_int_or | 57 | 28 | Try | 138.9 |
| sort_by_length | 25 | 14 | Return | 78.2 |
| title_words | 18 | 7 | Return | 85.4 |

## Interpretation

Dataset V1 is template-based: family determines body pattern.
TARGETED2 teaches the two largest patterns, Return and If>Return,
plus sign_label, merge_override, and unique_preserve patterns.
The largest missing pattern is Assign>For>Return with 101 available rows.
If TARGETED2 does not move diag27 or rows60, the next targeted set should
add missing patterns, especially Assign>For>Return and Try, instead of
repeating covered templates.

This is preparation only. Do not train a next set before TARGETED2 result
is measured against BASE_CR4.

## Board

Foundation 6/6. NAME60 BASE_CR4 name_ok 47/60, args_ok 42/60.
diag27 1/27. rows60 1/60. TARGETED1 rejected. BASE_CR4 kept.
