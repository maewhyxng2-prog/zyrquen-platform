# TARGETED2 Selection Preview

Date: 2026-12-31
Status: CPU preview only. TARGETED2_BODY1 remains NOT RUN.

Audit confirmed in Termux after commit 503007f:
train 1700, validation 300, overlap ids 0, overlap prompts 0,
overlap function names 153, def parse errors 0.

Preview script:
scripts/experiments/preview-targeted2-selection.py

It replicates TARGETED2 v2 selection: family order, seed 20270101,
shuffle, then stable sort preferring function names absent from validation.
Assumption: Colab train order equals data/code_repair_v1/train.jsonl order.

## Summary

- Selected rows: 168
- Families: 14, rows per family: 12
- Function name also in validation: 94 / 168
- Body statement patterns total: 5
- Categories: bug_repair 51, edge_cases 26, refactoring 20,
  regression 26, repository 7, specification 38

Every selected family has exactly one body statement pattern.
TARGETED2 therefore teaches a narrow set of body templates, not broad
free-form code. That is intended for this step, but promotion still needs
foundation, NAME60, diag27 or rows60, and teacher validation gates.

## Per Family

| Family | Function in validation | Body pattern | Target bytes avg |
| --- | ---: | --- | ---: |
| contains_value | 0 / 12 | Return | 57.0 |
| average_or_zero | 12 / 12 | If>Return | 94.8 |
| lookup_default | 12 / 12 | Return | 97.7 |
| max_or_default | 3 / 12 | If>Return | 102.2 |
| first_or_default | 12 / 12 | If>Return | 97.3 |
| get_or_default | 12 / 12 | If>Return | 123.8 |
| safe_divide | 2 / 12 | If>Return | 110.0 |
| merge_override | 6 / 12 | Assign>Expr>Return | 108.3 |
| unique_preserve | 8 / 12 | Assign>Assign>For>Return | 178.3 |
| flatten_once | 0 / 12 | Return | 75.0 |
| count_above | 3 / 12 | Return | 79.2 |
| remove_value | 0 / 12 | Return | 76.1 |
| sum_even | 12 / 12 | Return | 70.0 |
| sign_label | 12 / 12 | If>If>Return | 125.5 |

## Interpretation

- Six families have all 12 selected function names also present in validation:
  average_or_zero, lookup_default, first_or_default, get_or_default,
  sum_even, sign_label.
- Prompt overlap remains zero, so this is name overlap, not prompt leakage.
- NAME60 improvement alone would not prove broad generalization.
  Diag27 or rows60 executed pass must also move.
- unique_preserve is the longest body template at 178.3 bytes average.
  It is the main multi-statement loop pattern in this selection.

## Board

Foundation 6/6. NAME60 BASE_CR4 name_ok 47/60, args_ok 42/60.
diag27 1/27. rows60 1/60. TARGETED1 rejected. BASE_CR4 kept.
