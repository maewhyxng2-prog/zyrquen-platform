# ZYRQUEN M5.5 — Balanced Verified Dataset Expansion Report

- **Generated**: `2026-12-29T18:27:18.891005Z`
- **New verified unique**: `95`
- **Cumulative verified unique**: `239 / 500` (remaining: `261`)
- **FAILED rejected (new / cum)**: `7 / 16`
- **UNVERIFIED quarantined (new / cum)**: `5 / 14`
- **Duplicates dropped**: `0`
- **Model training**: `NOT RUN` | **Training readiness**: `BLOCKED`

## Cumulative M5.2 Task Type Balance

- `python_bug_repair`: **71** (`+30`)
- `python_code_gen`: **28** (`+0`)
- `repo_analysis_repair`: **31** (`+11`)
- `test_failure_diagnosis`: **37** (`+10`)
- `tool_use_planning`: **36** (`+22`)
- `verification_recovery`: **36** (`+22`)

## Split & Replay Integrity

- `train`: **155**, `replay`: **36**, `validation`: **24**, `unseen_test`: **24**
- Cross-split leakage errors: **0** | Baseline held-out moved to train: **0**
- `replay_curated.jsonl`: **60** (`{'from_train_split': 46, 'from_replay_holdout_split': 14, 'from_validation_split': 0, 'from_unseen_test_split': 0}`)
