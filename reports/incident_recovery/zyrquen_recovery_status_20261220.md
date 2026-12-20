# ZYRQUEN Recovery Status — 2026-12-20

## Verified repository-side evidence

### HTTPX
- Working copy reported at `/content/zyrquen_public_sources/httpx`, with `.git` and `pyproject.toml`.
- Drive archive: `MyDrive/ZYRQUEN_BACKUP/recovery/httpx_working_copy_20261220_114813.tar.gz`.
- Size: 11,589,656 bytes.
- SHA-256: `44b37836f58a69b47efa95395d89e6259f13023321bf1858776e4bea24d0ad51`.
- The archive is on Drive; it has NOT been uploaded to this GitHub repository. TAR container check passed, but restore-and-member verification remains outstanding.
- Existing record: `reports/incident_recovery/httpx_drive_backup_20261220.md` on branch `recovery/httpx-drive-backup-20261220`.

### ZYRQUEN 800M
- Training/approval code exists on branch `fix/800m-t4-training-approval`:
  - `python_core/zyrquen_800m/train.py`
  - `python_core/zyrquen_800m/prepare_real_repair_splits.py`
  - `tools/approve_800m_training.py`
- The training script explicitly requires an existing checkpoint and CUDA; it refuses random-weight reset/CPU fallback.
- Reported original checkpoint SHA-256: `1876b2949b91bb82c4a4d71bb6608ae0177c1569d710e76616431d834342efa6`.
- The original checkpoint has NOT been recovered or verified in the currently inspected sources. Do not substitute another model/checkpoint or restart from random weights.

### GitHub Actions checkpoint artifacts
- Repository Actions artifact listing reported 450 total artifacts.
- Three artifacts named `zyrquen-native-checkpoint-backup-*` were found:
  - `17325253878` (2,660,024 bytes; run `50527767660`)
  - `17318804354` (2,660,017 bytes; run `50511330058`)
  - `17318543007` (2,660,024 bytes; run `50510662021`)
- These are named Native checkpoint backups. They are NOT evidence of the 800M checkpoint and must not be treated as substitutes.
- The artifacts are time-limited; their listed expiry dates are 2027-01-18.

## Outstanding work — not claimed complete
1. Recover the exact 800M checkpoint by its expected SHA-256 from an authoritative backup; validate file hash and checkpoint format before use.
2. Restore the HTTPX Drive archive into a new directory, verify the archive SHA-256, extract, inspect Git history, and rerun tests from the repository root.
3. Upload the actual HTTPX source/archive and required reports to durable GitHub storage (or a release/artifact with a documented retention policy); a text record is not a substitute for the source archive.
4. Inventory remaining Actions artifacts by name, size, run, branch, and expiry; retrieve only artifacts proven relevant to missing work.
5. For each recovered or changed item, record source, destination, SHA-256, validation result, and commit/push URL.

## Safety rules
- No overwrite of original checkpoints.
- No training until the exact original checkpoint and leakage-free dataset splits are verified.
- No claim of completion without destination-side read-back and hash verification.
