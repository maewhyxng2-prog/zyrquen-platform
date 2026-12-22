# ZYRQUEN 800M — Epoch 4 Recovery Audit

Audit date: 2026-12-23 (Asia/Bangkok)
Repository: maewhyxng2-prog/zyrquen-platform
Branch: main
Prior recovery metadata commit: 95b9f5b174e664c3e809f5cfa5c4a5a9ec230821

## Executive status

- Epoch 4 is **NOT completed**.
- The attempted Epoch 4 run is a failed attempt, not a valid continuation: the log explicitly says the original SGD optimizer state was not loaded (OPTIMIZER_RESET), then reports CUDA out-of-memory while executing Adam.
- The recovery folder currently contains metadata and dataset copies but the checkpoint file itself is absent from the inspected folder.
- The checkpoint SHA recorded in recovery metadata is e7fe319e5ccbfa296558cf807f21d52e71a37458dac249e7e47548b42ef9d0f0 (6,403,317,071 bytes); this is a recorded expectation, **not a current-file verification**.
- Do not retrain, overwrite, or reuse the expired/mock approval until checkpoint, dataset identity, optimizer continuity, trainer implementation, and a valid approval are independently verified.

## Drive mount and inventory

Google Drive mounted successfully at /content/drive. MyDrive and TRAINED_800M_NEW exist. Reported Drive capacity: 5.0G total, 106M used, 4.9G available.

Inspected /MyDrive/TRAINED_800M_NEW:
- APPROVALS/approvals.db — 135,168 bytes
- APPROVALS/approvals.db-shm — 32,768 bytes
- APPROVALS/approvals.db-wal — 0 bytes
- DATA/train.jsonl — 873,024 bytes
- DATA/unseen.jsonl — 44,667 bytes
- DATA/validation.jsonl — 44,364 bytes
- EPOCH2_BACKUP_20261222/ — empty in this listing
- EPOCH3_BACKUP_20261222/ — empty in this listing
- EPOCH3_RERUN_20261222/ — empty in this listing
- EPOCH4_RECOVERY_20261222/ — recovery metadata and dataset files listed below; no zyrquen_800m_repair.pt present
- TRAIN_V2_EPOCH4_20261222/epoch4_train_log.txt — 3,483 bytes
- train_epoch2_log.txt — 3,061 bytes
- train_epoch3_log.txt — 1,847 bytes
- train_log.txt — 191 bytes
- train_original.py — 12,134 bytes
- train_patched.py — 12,362 bytes
- training_report.json — 1,231 bytes
- training_report_epoch2.json — 1,215 bytes

The recursive inventory only covers the visible MyDrive tree; Shared Drives and inaccessible folders are not included.

## Recovery metadata inspected

EPOCH4_RECOVERY_20261222/RECOVERY_STATE.json
- Size: 1,595 bytes
- SHA256: 48cbad9738fb6b7dcc3a4baeff200e858a794312409e8a496f8b5a9142c34bd0
- Declared checkpoint path: /MyDrive/TRAINED_800M_NEW/EPOCH4_RECOVERY_20261222/zyrquen_800m_repair.pt
- Declared checkpoint size: 6,403,317,071 bytes
- Declared checkpoint SHA256: e7fe319e5ccbfa296558cf807f21d52e71a37458dac249e7e47548b42ef9d0f0
- Declared epoch_4_status: NOT_STARTED
- training_log_status and training_report_status: PLACEHOLDER

EPOCH4_RECOVERY_20261222/SHA256SUMS.txt
- Size: 415 bytes
- SHA256: 4f1d6ef8db9ce30961dcae6af838c28c8e1e5b50f6142e82362461b1ffb9be68
- It records hashes for RECOVERY_STATE.json, train.jsonl, validation.jsonl, unseen.jsonl, and the absent checkpoint.

EPOCH4_RECOVERY_20261222/recovery_manifest.json
- Size: 1,290 bytes
- SHA256: 99e5680219cae5bf517c44c3c978f8b068aa19cf22e476aee0f51d5f12500e37
- It repeats the expected checkpoint and recovery dataset sizes/hashes.

EPOCH4_RECOVERY_20261222/recovery_index.json
- Size: 219 bytes
- SHA256: 808efb5f4c1ca37c71530353a3e8626f443c148b10f7601a2566ec70fbf9b41c
- checksum_verified is recorded as true at the time the index was created; this does not establish that all files are still present now.

EPOCH4_RECOVERY_20261222/approval_metadata.json
- Size: 242 bytes
- SHA256: 9b345c1fd082b628964e4eca98e8548f677aa9014908920d513cbdebf789638f
- Approval ID: 8b58d143-a62b-4f23-bc4d-58b7c25764b1
- Status: APPROVED_MOCKED_MANUAL
- Expiry in RECOVERY_STATE: 2026-12-22T16:06:10.208282+00:00 (expired before this audit)

Placeholder artifacts:
- training_report.json: 124 bytes; SHA256 e6994d145b79a8d49fee06a79865066c972e84370ee0eeefa83e0592824500f2; content says REPORT_NOT_FOUND.
- train_epoch3_rerun_log.txt: 31 bytes; SHA256 4ee7d6b6c4b26767d7b65f05c607860774d20555104664b99db67ad2c23c7842; content says log file not found during audit.

## Epoch 4 failed attempt evidence

TRAIN_V2_EPOCH4_20261222/epoch4_train_log.txt
- Size: 3,483 bytes
- SHA256: 32ba29a0d253212a398313f8cbadf23a622e6446b8be926df7309e74eaab86d5
- Initial status: GPU_RESUME_PREFLIGHT_PASSED, parameter_count 800401408, base checkpoint SHA e7fe319e5ccbfa296558cf807f21d52e71a37458dac249e7e47548b42ef9d0f0, optimizer_step false.
- Explicit log: OPTIMIZER_RESET: original SGD state was not loaded.
- Stack trace shows torch.optim.Adam and CUDA OutOfMemoryError in scaler.step; GPU had approximately 1.81 MiB free.
- Conclusion: this was not a valid SGD-state resume and did not complete Epoch 4. Do not count it as training success.

## Earlier training records

Root training_report.json:
- SHA256: d09a8f0a4a3811ddeed7c707c790312656a9506028d7790754445ef5a5d63277
- Reports Epoch 1 completed, base checkpoint SHA b60f0bb26e068f380ec276d2eb95b6a5924e6b0fb93fa122afc8ce101f086f3c, output checkpoint SHA 9659574d1acb1c19c81339c5da6763e37ef71bba41bdfda85f0deb335299e12f.
- Train examples 2,000; validation examples 100; train loss 4.723991236567497; validation loss 3.990832312107086; weights_changed true.

Root training_report_epoch2.json:
- SHA256: 1d0709a72fd8d514d22ef273409e731495c6962d75ddc98c81749ab065a1079a
- Reports Epoch 2 completed from base checkpoint SHA 9659574d1acb1c19c81339c5da6763e37ef71bba41bdfda85f0deb335299e12f to output checkpoint SHA aed8f26c853c7d489dccf6bb1c12e3a8b99c9b4c60446b318a22fe6317d1b20b.
- Train examples 2,000; validation examples 100; train loss 3.509424143433571; validation loss 3.169873123168945; weights_changed true.

Root train_epoch3_log.txt:
- SHA256: a601dccca0b5f7d4db300e4deb644482c2cd9ff4695fa562cf4949467e94126b
- Records preflight base checkpoint SHA aed8f26c853c7d489dccf6bb1c12e3a8b99c9b4c60446b318a22fe6317d1b20b, 2,000 training steps and validation loss 2.731396503448486.
- No matching Epoch 3 report or checkpoint was present in the inspected inventory. Treat Epoch 3 checkpoint provenance as unresolved.

Root train_log.txt:
- SHA256: 72519893095e30724e87d719711201bc991a7853c35f09fc5dfcf1d50f367bb0
- Contains only GPU_RESUME_PREFLIGHT_PASSED with base checkpoint SHA b60f0bb26e068f380ec276d2eb95b6a5924e6b0fb93fa122afc8ce101f086f3c and optimizer_step false.

## Dataset identity remains unresolved

Recovery metadata claims:
- train.jsonl: 945,024 bytes; SHA256 9301df3415cb07a6e116acb4cb6e556c1e43b3e1fc660d3c262b5374baa3acbf
- validation.jsonl: 48,464 bytes; SHA256 a7472a79c7b3431609c6aa22b7a8ee9e21d71c1806656c3ed3ecc63ee58dad38
- unseen.jsonl: 48,367 bytes; SHA256 35ff8a995977a2f65bb35c8a095c4df95bf9d3dad47d7ef34e7bd42f3266530b

The separately inventoried DATA files have different sizes from the recovery copies. Actual SHA256 values for both DATA and EPOCH4_RECOVERY JSONL files have not yet been collected in this audit. Do not assume they match the checkpoint's embedded dataset identity.

## Pending read-only actions

1. Hash all six actual dataset files (DATA and EPOCH4_RECOVERY copies) and compare with the recovery manifest and checkpoint's embedded train/validation SHA values.
2. Search all accessible MyDrive locations for checkpoint files and verify any candidate's size and SHA256; inspect other known backup folder IDs and report inaccessible sources.
3. Inspect Epoch 3 checkpoint provenance and trainer source/resume logic before considering continuation.
4. Inspect SQLite approval state only on a safe copy or read-only connection; preserve the original DB, WAL, and SHM files. Do not reuse expired/mock approvals.
5. Only after provenance, optimizer-state continuity, trainer behavior, and a fresh valid approval are verified may a training plan be considered.

## Safety / integrity constraints

- No checkpoint or dataset files were modified during this audit.
- No checkpoint binary was uploaded to GitHub; this commit records audit metadata only.
- No new training was started.
- No approval gate was bypassed.
- Do not overwrite the base checkpoint.
- Preserve the original SGD optimizer state; do not silently substitute Adam/AdamW or reset optimizer state.
- Record and verify checkpoint/report/manifest/SHA backup to Drive before any future training continuation.


## Dataset SHA-256 audit and expanded MyDrive checkpoint search (2026-12-23)

Actual SHA-256 results collected from the mounted Drive:

| File | Size bytes | SHA-256 |
|---|---:|---|
| TRAINED_800M_NEW/DATA/train.jsonl | 873,024 | be4c34cfce3b80a4bcbf79a3b10bf20d3d92aaf825af58399ba2671367d0ea4c |
| TRAINED_800M_NEW/DATA/validation.jsonl | 44,364 | 012ab5c30fad3b33e9e6a259b381abb898d5d31774134a88446fbd2ac59ee66b |
| TRAINED_800M_NEW/DATA/unseen.jsonl | 44,667 | 163b896e6a8312e7f5d60b8175d8fc0e73cf9cadd69cc080a158dfae9ca5bba4 |
| TRAINED_800M_NEW/EPOCH4_RECOVERY_20261222/train.jsonl | 945,024 | 9301df3415cb07a6e116acb4cb6e556c1e43b3e1fc660d3c262b5374baa3acbf |
| TRAINED_800M_NEW/EPOCH4_RECOVERY_20261222/validation.jsonl | 48,464 | a7472a79c7b3431609c6aa22b7a8ee9e21d71c1806656c3ed3ecc63ee58dad38 |
| TRAINED_800M_NEW/EPOCH4_RECOVERY_20261222/unseen.jsonl | 48,367 | 35ff8a995977a2f65bb35c8a095c4df95bf9d3dad47d7ef34e7bd42f3266530b |

Interpretation:
- DATA/train.jsonl and DATA/validation.jsonl exactly match the train and validation SHA values in the historical Epoch 1 and Epoch 2 reports (be4c34cf... and 012ab5c3...).
- The three EPOCH4_RECOVERY_20261222 JSONL files do not match those historical train/validation hashes or the hashes claimed by their own recovery state for the original checkpoint lineage.
- Therefore the DATA train/validation pair is the evidenced historical dataset identity for Epoch 1/2, while the Recovery dataset pair is a different dataset. This does **not** prove that either pair is suitable for continuing from the missing e7fe... checkpoint; the checkpoint's own embedded metadata and optimizer state must be inspected once the actual file is recovered.
- DATA/unseen SHA is recorded as 163b896e...; no matching embedded or report reference was available in the inspected artifacts.

Expanded checkpoint search:
- A recursive search of all files visible under /content/drive/MyDrive for .pt, .pth, .ckpt, and names containing zyrquen_800m_repair returned CHECKPOINT_FILE_COUNT: 0.
- This result applies only to the currently mounted and accessible MyDrive tree. It does not cover Shared Drives, inaccessible folders, other Google accounts, or the three previously identified external folder IDs until those folders are separately enumerated.

Next steps:
1. Inspect the three known external Drive folder IDs separately and enumerate their contents, without downloading large files yet.
2. If any checkpoint candidate is found, verify its exact size and SHA-256 before loading or copying it.
3. Recover and inspect the Epoch 3 checkpoint and its optimizer state; the Epoch 3 log alone is not a recoverable checkpoint.
4. Keep training stopped until the correct checkpoint, matching dataset lineage, original SGD optimizer state, trainer resume behavior, and a fresh valid approval are verified.
