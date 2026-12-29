# ZYRQUEN M6.3 — General Intelligence Research Acquisition (Batch 3)

- **Baseline (M6.2 immutable)**: `1336` VERIFIED (`m6.2/SHA256SUMS`: `PASS`)
- **New verified unique (M6.3)**: `288` (balanced `24` tasks × `12` General Intelligence domains)
- **Cumulative verified unique**: `1624 / 2000` (`81.2%`, shortfall remaining: `376`)
- **Target 2,000 status**: `BLOCKED` (zero renaming/number-swap filler policy enforced)
- **New buckets**: `VERIFIED=288`, `FAILED=24`, `UNVERIFIED=12`, `QUARANTINED=12`
- **Cumulative buckets**: `VERIFIED=1624`, `FAILED=94`, `UNVERIFIED=52`, `QUARANTINED=36`
- **Kind separation (new M6.3)**: `{'factual_knowledge': 24, 'reasoning': 240, 'software_engineering': 24}`
- **Difficulty (new M6.3)**: `{'easy': 92, 'hard': 60, 'medium': 136}`
- **Duplicates dropped (Jaccard >= 0.85)**: `0` (near-dup >= 0.70 pairs: `0`)
- **Split isolation**: `PASS` (`{'train': 1056, 'replay': 244, 'validation': 162, 'unseen_test': 162}`)
- **Replay audit**: `PASS` (`280` curated; `0` from validation/unseen_test)
- **Model training**: `NOT RUN` | **App/Backend modified**: `FALSE` | **Native model**: `background-only`

## Honest Baseline & Gap Disclosure

- Historical manifests `m5.2`, `m5.3`, `m5.3.1`, `m5.5`, `m5.6` remain explicitly recorded as `INCOMPLETE_MISSING_GITIGNORED_LOGS` (missing gitignored `.log` files are NOT treated as verified by other checksums), while all non-log data/evidence files match SHA-256.
- Full manifests `m5.4`, `m6.0`, `m6.1`, and `m6.2` passed 100%.
- Reaching 2,000 cumulative verified tasks still requires **376** additional genuinely distinct, licensed, independently verified tasks.
