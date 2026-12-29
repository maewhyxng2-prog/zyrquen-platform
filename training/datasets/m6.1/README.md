# ZYRQUEN M6.1 — AI Studio Research-Led General Intelligence Dataset

- **Baseline (M6.0 immutable)**: `840` VERIFIED (`m6.0/SHA256SUMS`: `PASS 37/37`)
- **New verified unique (M6.1)**: `144` (balanced `12` tasks × `12` General Intelligence domains)
- **Cumulative verified unique**: `984 / 2000` (shortfall remaining: `1016`)
- **Target 2,000 status**: `BLOCKED` (zero renaming/number-swap filler policy enforced)
- **New buckets**: `VERIFIED=144`, `FAILED=12`, `UNVERIFIED=6`, `QUARANTINED=6`
- **Kind separation (new M6.1)**: `{'factual_knowledge': 12, 'reasoning': 120, 'software_engineering': 12}`
- **Difficulty (new M6.1)**: `{'easy': 30, 'hard': 33, 'medium': 81}`
- **Duplicates dropped (Jaccard >= 0.85)**: `0` (near-dup >= 0.70 pairs: `0`)
- **Split isolation**: `PASS` (`{'train': 640, 'replay': 148, 'validation': 98, 'unseen_test': 98}`)
- **Replay audit**: `PASS` (`180` curated; `0` from validation/unseen_test)
- **Model training**: `NOT RUN` | **App/Backend modified**: `FALSE` | **Native model**: `background-only`

## Honest Gap Disclosure

- M6.1 fills all 12 General Intelligence domains (12 distinct verified tasks each = 144 tasks) with verified open/public-domain/RFC/NIST/IUPAC/CC-BY-SA provenance and independent programmatic verification.
- Reaching 2,000 cumulative verified tasks still requires **1016 additional genuinely distinct, licensed, independently verified tasks** (e.g., licensed open scientific/QA/math/reasoning corpora with executable verifiers). Target 2,000 therefore remains honestly **BLOCKED**.
- Historical baselines M5.2, M5.3, M5.3.1, M5.5, M5.6 have all dataset/evidence files matching SHA-256; only gitignored `.log` files (`cpu-tests.log` / `verification.log`) were absent in the imported GitHub tree. M5.4 (7/7) and M6.0 (37/37) passed 100%.
