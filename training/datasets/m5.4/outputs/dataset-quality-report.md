# ZYRQUEN M5.4 — Dataset Quality & Training Readiness Audit

- **Generated**: `2026-12-29T18:17:54.697102Z`
- **Scope**: Background-only audit of cumulative **144** verified tasks (`M5.2` + `M5.3` + `M5.3.1`).
- **Model training**: `NOT RUN` (no ML dependencies installed, no GPU/CUDA, no checkpoint/tokenizer on disk).

## Status Summary

| Check | Status | Details |
|---|---|---|
| Immutable Baselines | **PASS** | M5.2 `21/21`, M5.3 `22/22`, M5.3.1 `34/34` |
| Structural Validity | **PASS** | `144/144` valid, `0` invalid |
| Provenance & Determinism | **PASS** | Python re-run `96/96` deterministic; Repo drift `48/48` clean |
| Duplicate Audit (0.85) | **PASS** | `0` duplicates at 0.85 (`0` pairs >= 0.70, `0` pairs >= 0.60) |
| Category Consistency | **PASS** | `0` errors across 7 categories |
| Split Integrity | **PASS** | Train `94`, Replay `22`, Val `14`, Unseen `14` (`0` leaks) |
| Replay Integrity | **PASS** | `40` curated (`31` train, `9` replay holdout, `0` val, `0` unseen) |
| Training Readiness | **BLOCKED** | Missing `torch`/ML pkgs, GPU/CUDA, 85M checkpoint, tokenizer, model code |
| Model Training | **NOT RUN** | Intentionally not executed |

## Replay Partition vs Curated Replay Buffer

- `splits/replay.jsonl` (**22 tasks**): disjoint 15% holdout partition reserved for continual-learning retention measurement and replay sourcing (0 overlap with train, validation, or unseen_test).
- `replay/replay_curated.jsonl` (**40 tasks**): stratified continual-training replay buffer drawn from `train` (**31**) and `splits/replay.jsonl` (**9**), with **0** tasks from `validation` or `unseen_test`.

## Cross-Split Semantic Contamination Scan

- Train vs Validation: max prompt Jaccard = `0.0909` (`0` pairs >= 0.50)
- Train vs Unseen Test: max prompt Jaccard = `0.2202` (`0` pairs >= 0.50)

## Training Compatibility & Remaining Blockers

- `native_85m.json` (`zyrquen-native-v1`): `BLOCKED` — dataset valid, blocked by missing `torch`, CUDA, checkpoint, tokenizer, and model code.
- `native_1b_target.json` (`zyrquen-native-v2`): `BLOCKED` — explicitly **incompatible** with 85M (`8` family/architecture mismatches).

## Recommended Next Batch Toward 500 Verified Tasks (`356` remaining)

1. Prioritize underrepresented categories first: `tool_use_planning` (14), `verification_recovery` (14), and `regression_prevention` (16).
2. Add real multi-file Python repair tasks with verifiable unit-test diffs from permissive-license repositories run in an isolated sandbox.
3. Add repo-grounded TypeScript test/edge-case diagnosis tasks from remaining `server/*.test.ts` and `workflowEngine.ts` logic.
4. Promote currently quarantined infrastructure tasks (`bwrap`, PostgreSQL, OIDC, Android SDK) **only after** those real environments are provisioned and live evidence is captured.
