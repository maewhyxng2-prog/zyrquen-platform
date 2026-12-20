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
- The trainer requires an existing checkpoint with model and optimizer state, exact format `zyrquen.800m.repair_checkpoint.v1`, and CUDA. It refuses random-weight reset/CPU fallback.
- Reported original checkpoint SHA-256: `1876b2949b91bb82c4a4d71bb6608ae0177c1569d710e76616431d834342efa6`.
- The original checkpoint has NOT been recovered or verified in the currently inspected sources. Do not substitute another model/checkpoint or restart from random weights.

### GitHub Actions artifact inventory
- Enumerated all 449 repository Actions artifacts across five pages (not just the first page).
- Four artifacts matched the Native checkpoint backup name pattern. All four were downloaded and ZIP contents inspected. None is the 800M model:
  - Artifact `16689952885`, run `49146876354`, branch `main`, ZIP SHA-256 `3349cb3e9337daa16f3973e231d72b43b1eef713348749786d9d66e052ad617e`.
  - Artifact `17318543007`, run `50510662021`, ZIP SHA-256 `30dcf957098cc50bb9d79753e577ef79eb84e0582a0df86e7df84c78096fb8b2`.
  - Artifact `17318804354`, run `50511330058`, ZIP SHA-256 `6a9e1eecfcbe7f24ad26944e5862a47b91a8c924896f47e026cb379b5727d50e`.
  - Artifact `17325253878`, run `50527767660`, ZIP SHA-256 `264b529e15676ba1937e32aba82548e3ea24764b82a803c43f2013934c4f81df`.
- Their contents are Native V2 `zyrquen.v2` checkpoints, initialized `random_from_scratch`, backend `pure` / `pure_python`; not 800M.
- The three Dec 19 Native runs each report candidate unseen execution 0/2, both generated solutions failing with SyntaxError, and gate status `REJECTED_BY_GATE`. The Dec 13 artifact also reports 0 unseen tasks and `REJECTED_BY_GATE`. These are preserved historical artifacts, not approved production checkpoints.
- The artifacts are temporary Actions storage, with listed expiry dates in January 2027. They should not be treated as durable backup.

## Outstanding work — not claimed complete
1. Recover the exact 800M checkpoint by expected SHA-256 from an authoritative backup; validate file hash and checkpoint format before use.
2. Restore the HTTPX Drive archive into a new directory, verify the archive SHA-256, extract, inspect Git history, and rerun tests from the repository root.
3. Upload the actual HTTPX source/archive and required reports to durable GitHub storage (or a release/artifact with a documented retention policy); a text record is not a substitute for the source archive.
4. Locate and validate the original real-repair verified dataset and split files; do not use the previously identified 1-train/1-validation split for training.
5. For each recovered or changed item, record source, destination, SHA-256, validation result, and commit/push URL.

## Training handoff decision
- **Do not switch accounts and start 800M training yet.** The required original checkpoint is not present in the verified GitHub artifacts, and the real-repair split must be revalidated. Starting now would either fail preflight or risk using a substitute.
- Once the exact checkpoint and eligible train/validation splits are restored, the existing approval gate can bind the approval to both dataset SHA-256 and base-checkpoint SHA-256. The trainer performs a CUDA backward preflight before consuming approval.

## Safety rules
- No overwrite of original checkpoints.
- No training until exact original checkpoint and leakage-free dataset splits are verified.
- No claim of completion without destination-side read-back and hash verification.
