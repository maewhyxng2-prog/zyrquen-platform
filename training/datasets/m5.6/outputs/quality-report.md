# ZYRQUEN M5.6 — Verified Dataset Expansion & Coverage Completion

- **Generated**: `2026-12-29T18:38:06.769159Z`
- **New verified unique**: `261`
- **Cumulative verified unique**: `500 / 500` (remaining: `0`)
- **FAILED rejected (new / cum)**: `8 / 24`
- **UNVERIFIED quarantined (new / cum)**: `6 / 20`
- **Duplicates dropped**: `0`
- **Model training**: `NOT RUN` | **Training readiness**: `BLOCKED`

## Cumulative M5.2 Task Type Coverage

- `python_bug_repair`: **87** (`+16`, `17.4%`)
- `python_code_gen`: **28** (`+0`, `5.6%`)
- `repo_analysis_repair`: **106** (`+75`, `21.2%`)
- `test_failure_diagnosis`: **97** (`+60`, `19.4%`)
- `tool_use_planning`: **91** (`+55`, `18.2%`)
- `verification_recovery`: **91** (`+55`, `18.2%`)

## Split & Replay Integrity

- `train`: **325**, `replay`: **75**, `validation`: **50**, `unseen_test`: **50**
- Cross-split leakage errors: **0** | Baseline held-out moved to train: **0**
- `replay_curated.jsonl`: **100** (`{'from_train_split': 80, 'from_replay_holdout_split': 20, 'from_validation_split': 0, 'from_unseen_test_split': 0}`)
