# ZYRQUEN M6.4 — Large-Scale Real-World Research & Data Acquisition

- **Baseline (M6.3 immutable)**: `1624` VERIFIED (`m6.3/SHA256SUMS`: `PASS`)
- **New verified unique (M6.4)**: `376` (12 domains: 4 × 32 + 8 × 31)
- **Cumulative verified unique**: `2000 / 2000` (`100.0%`, remaining: `0`)
- **Target 2,000 status**: `PASS` (ready for continuous M6.5+ research batches)
- **New buckets**: `VERIFIED=376`, `FAILED=24`, `UNVERIFIED=12`, `QUARANTINED=12`
- **Cumulative buckets**: `VERIFIED=2000`, `FAILED=118`, `UNVERIFIED=64`, `QUARANTINED=48`
- **Kind separation (new M6.4)**: `{'factual_knowledge': 31, 'reasoning': 314, 'software_engineering': 31}`
- **Origin separation (new M6.4)**: `{'derived_example': 200, 'source_fact': 49, 'synthetic_task': 127}`
- **Difficulty (new M6.4)**: `{'easy': 144, 'hard': 64, 'medium': 168}`
- **Tokens / bytes (new M6.4)**: `19566` ws-tokens / `34270` regex-tokens / `153681` UTF-8 bytes
- **Tokens / bytes (cumulative 2,000)**: `109344` ws-tokens / `220150` regex-tokens / `903715` UTF-8 bytes
- **Duplicates dropped (Jaccard >= 0.85)**: `0` (internal near-dup >=0.70: `0`, vs baseline >=0.70: `0`)
- **Split isolation**: `PASS` (`{'train': 1300, 'replay': 300, 'validation': 200, 'unseen_test': 200}`)
- **Replay audit**: `PASS` (`320` curated; `0` from validation/unseen_test)
- **Model training**: `NOT RUN` | **Training readiness**: `BLOCKED` | **App/Backend modified**: `FALSE`

## Honest Baseline & Boundary Disclosure

- Historical manifests `m5.2`, `m5.3`, `m5.3.1`, `m5.5`, `m5.6` remain explicitly recorded as `INCOMPLETE_MISSING_GITIGNORED_LOGS` (missing gitignored `.log` files are NOT treated as verified by other checksums), while all non-log data files match SHA-256.
- Full manifests `m5.4`, `m6.0`, `m6.1`, `m6.2`, and `m6.3` passed 100%.
- 48 immutable M5.6-only high-similarity pairs remain transparently disclosed in `split_integrity_report.json`.
