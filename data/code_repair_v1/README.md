# ZYRQUEN Code Repair Dataset V1

Deterministic dataset for the code repair direction. This dataset does not
authorize training by itself. Training requires a separate explicit order
and a readiness check first.

## Counts

| Category | Total | Train | Validation |
| --- | ---: | ---: | ---: |
| Bug repair | 500 | 425 | 75 |
| Specification | 400 | 340 | 60 |
| Root cause | 300 | 255 | 45 |
| Edge cases | 300 | 255 | 45 |
| Regression | 200 | 170 | 30 |
| Refactoring | 200 | 170 | 30 |
| Repository | 100 | 85 | 15 |
| Total | 2000 | 1700 | 300 |

## Format

Each JSONL line contains `prompt`, `target`, `category`, `family`,
`output_type`, `function_name`, `args`, `tests`, and `edge_tests`.

- Code tasks use `output_type: code`. The target is corrected code only.
- Root cause tasks use `output_type: diagnosis`. The target is the root
  cause only and contains no code.
- Bug, root cause, and repository records include `source_code` for audit.
- Refactoring records include the messy source code for audit.

## Validation

The builder validates every record before accepting it:

- Every code target passes the code repair evaluator, including signature,
  behavior tests, and edge tests.
- Every buggy source fails the evaluator.
- Every refactoring source passes, so refactoring preserves behavior.
- Diagnosis targets contain the required root cause keywords and no code.
- Prompt duplicates: 0.
- Train and validation prompt overlap: 0.
- Old unseen function names are excluded.
- No independent unseen set is included. Validation is for checkpoint
  selection. Independent evaluation is reserved for EP40.

## Rebuild

```bash
python python_core/build_code_repair_dataset.py
```

Seed: 20261231.
