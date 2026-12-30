# ZYRQUEN M8.0 Verification Evidence

- **Milestone**: `M8.0` (continuing from `M7.9`, baseline `4000` verified)
- **Fresh authoritative external standards**: `50` (`30` IETF/IRTF/IAB RFCs, `10` NIST publications, `10` W3C TRs)
- **New verified unique**: `500` | **Cumulative verified**: `4500`
- **Origin breakdown (new)**: `SOURCE_FACT=50`, `DERIVED_EXAMPLE=250`, `SYNTHETIC_TASK=200`
- **Audit buckets (new / cum)**: `FAILED=25/341`, `UNVERIFIED=15/178`, `QUARANTINED=15/162`
- **Splits (cumulative)**: `train=2925`, `replay=675`, `validation=450`, `unseen_test=450`
- **Replay curated**: `760` (leakage from validation=`0`, from unseen_test=`0`)
- **Status**: `historical_dedup=PASS`, `split=PASS`, `replay=PASS`, `source_overlap=PASS`, `licensing=PASS`
- **Legacy immutable baseline caveats**: `m5.2, m5.3, m5.3.1, m5.5, m5.6` report `INCOMPLETE_MISSING_GITIGNORED_LOGS` (missing gitignored `.log` files only; all non-log data checks pass). Immutable baseline-only semantic overlap (`>= 0.70`): `train_vs_val=44`, `train_vs_unseen_test=100` (new batch pairs `>= 0.70`: `train_vs_val=0`, `train_vs_unseen_test=0`).
- **Restrictions**: `MODEL TRAINING: NOT RUN`, `TRAINING READINESS: BLOCKED`, `GITHUB SYNC: NOT RUN`.
- **Read-back verification command**: `sha256sum -c training/datasets/m8.0/SHA256SUMS` (run from repo root).
