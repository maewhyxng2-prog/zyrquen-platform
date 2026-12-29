# ZYRQUEN M6.0 — Large-Scale Verified Dataset Expansion

- **Baseline (M5.6 immutable)**: `500`
- **New verified unique**: `340`
- **Cumulative verified unique**: `840 / 2000` (remaining: `1160`)
- **Target 2,000 status**: `BLOCKED` (zero renaming/number-swap filler permitted)
- **FAILED (new / cumulative)**: `12 / 36`
- **UNVERIFIED / QUARANTINED (new / cumulative)**: `10 / 30`
- **Duplicates dropped**: `0`
- **Split isolation**: `PASS` (`{'train': 546, 'replay': 126, 'validation': 84, 'unseen_test': 84}`)
- **Replay audit**: `PASS` (`150` curated; `0` from validation/unseen_test)
- **Training readiness**: `BLOCKED` | **Model training**: `NOT RUN`

## Why Target 2,000 Is Honestly BLOCKED

Every M6.0 task is genuinely distinct and executed live against either the real `server/*.ts` codebase via `npx tsx` or isolated Python 3.11 `unittest` packages. Reaching 2,000 without repetitive renaming/number-swap templates requires additional curated expansion rounds and/or verified permissively-licensed external repositories.
