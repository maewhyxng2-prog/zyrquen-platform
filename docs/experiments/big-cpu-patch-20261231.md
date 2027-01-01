# Big CPU Patch Set

Date: 2026-12-31
Status: CPU preparation only. No training approved in this patch.
Latest confirmed commit before this set: 66e1207.

## Files

- scripts/experiments/preview-all40-family-selection.py
- scripts/experiments/audit-validation-patterns.py
- scripts/experiments/audit-signature-lengths.py
- scripts/experiments/run-all-cpu-audits.py
- docs/experiments/big-cpu-patch-20261231.md

Run all CPU audits:
python3 scripts/experiments/run-all-cpu-audits.py

Expected: CPU_AUDITS_TOTAL 8 FAILED 0.

## All40 Preview

Seed 20270103, 40 families, 12 rows each, selected 480 rows.
Status: NOT APPROVED TO TRAIN.

- Function name also in validation: 218 / 480
- Categories: bug_repair 162, edge_cases 57, refactoring 67,
  regression 41, repository 26, specification 127
- Patterns: Return 216, If>Return 120, Assign>For>Return 48,
  If>If>Return 24, and 12 each for Assign>Assign>For>Return,
  Assign>Expr>Return, Assign>Return, For>Return,
  If>Assign>For>Return, Try
- Target bytes average 101.8, max 188

All40 is a prepared map of the full template space, not a training order.
Training all40 before TARGETED2 evidence would hide which pattern caused
any change.

## Validation Patterns

Validation rows: 300. Def rows: 255. Non-def root_cause rows: 45.

- If>Return 92
- Return 91
- Assign>For>Return 20
- If>If>Return 19
- If>Assign>For>Return 8
- Try 7
- Assign>Expr>Return 6
- Assign>Assign>For>Return 5
- Assign>Return 4
- For>Return 3
- NON_DEF 45

Regression validation is narrow: If>Return 19, Return 8,
If>If>Return 2, Try 1.
Specification validation is broad: all 10 def patterns appear.

## Signature Lengths

- Train def rows 1445, name average 13.3, name max 21,
  signature average 32.2, signature max 58
- Validation def rows 255, name average 13.5, name max 20,
  signature average 32.0, signature max 54
- Args length train: 1 arg 421, 2 args 675, 3 args 349
- Args length validation: 1 arg 80, 2 args 115, 3 args 60

Signature length distribution is aligned between train and validation.
NAME60 weakness is not explained by validation names being longer.

## Decision Order

1. When GPU returns, run TARGETED2_BODY1 v2 from BASE_CR4 only.
2. Measure foundation, NAME60, diag27, rows60, teacher validation120.
3. If TARGETED2 moves executed pass without breaking gates, record it.
4. If TARGETED2 does not move, use uncovered-pattern preview as the
   next candidate design, with a new explicit decision.
5. Use all40 only if evidence shows broad pattern coverage is needed.
   Do not jump straight to all40 training.

## Board

Foundation 6/6. NAME60 BASE_CR4 name_ok 47/60, args_ok 42/60.
diag27 1/27. rows60 1/60. TARGETED1 rejected. BASE_CR4 kept.
TARGETED2_BODY1 remains NOT RUN.
