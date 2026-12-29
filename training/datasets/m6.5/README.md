# ZYRQUEN M6.5 — Continuous Large-Scale Research & Data Acquisition

- **Baseline (M6.4 immutable)**: `2000` VERIFIED (`m6.4/SHA256SUMS`: `PASS`)
- **New verified unique (M6.5)**: `384` (16 domains × 24)
- **Cumulative verified unique**: `2384` (continuous acquisition — no ceiling; ready for `M6.6`)
- **Fresh authoritative standards added**: `18` (zero overlap with M6.1–M6.4)
- **New buckets**: `VERIFIED=384`, `FAILED=32`, `UNVERIFIED=16`, `QUARANTINED=16`
- **Cumulative buckets**: `VERIFIED=2384`, `FAILED=150`, `UNVERIFIED=80`, `QUARANTINED=64`
- **Origin separation (strict, uppercase)**: `SOURCE_FACT=24` (ONLY these count as `source_verified_count`), `DERIVED_EXAMPLE=260`, `SYNTHETIC_TASK=100`
- **Kind separation (new M6.5)**: `{'factual_knowledge': 24, 'reasoning': 336, 'software_engineering': 24}`
- **Difficulty (new M6.5)**: `{'easy': 191, 'hard': 39, 'medium': 154}`
- **Tokens / bytes (new M6.5)**: `20286` ws-tokens / `33213` regex-tokens / `159337` UTF-8 bytes
- **Tokens / bytes (cumulative 2,384)**: `129630` ws-tokens / `253363` regex-tokens / `1063052` UTF-8 bytes
- **Duplicates dropped (Jaccard >= 0.85)**: `0` (internal near-dup >=0.70: `0`, vs baseline >=0.70: `0`)
- **Split isolation**: `PASS` (`{'train': 1550, 'replay': 358, 'validation': 238, 'unseen_test': 238}`)
- **Replay audit**: `PASS` (`380` curated; `0` from validation/unseen_test)
- **Model training**: `NOT RUN` | **Training readiness**: `BLOCKED` | **App/Backend modified**: `FALSE`

## Honest Baseline & Boundary Disclosure

- Historical manifests `m5.2`, `m5.3`, `m5.3.1`, `m5.5`, `m5.6` remain explicitly recorded as `INCOMPLETE_MISSING_GITIGNORED_LOGS` (missing gitignored `.log` files are NOT treated as verified by other checksums), while all non-log data files match SHA-256.
- Full manifests `m5.4`, `m6.0`, `m6.1`, `m6.2`, `m6.3`, and `m6.4` passed 100%.
- 48 immutable M5.6-only high-similarity pairs remain transparently disclosed in `split_integrity_report.json`.
