# ZYRQUEN 800M — Epoch 4 Handoff & Incident Note (2026-12-22)

- **Status:** BLOCKED / Reset — local `/content` and mounted `/content/drive/MyDrive` (`TRAINED_800M_NEW/BACKUP_EPOCH4_HANDOFF`) were empty after runtime reset.
- **Base Checkpoint Target:** `zyrquen_800m_repair.pt` (SHA-256: `e7fe319e5ccbfa296558cf807f21d52e71a37458dac249e7e47548b42ef9d0f0`)
- **Dataset Target:** `train.jsonl` (SHA-256: `9301df3415cb07a6e116acb4cb6e556c1e43b3e1fc660d3c262b5374baa3acbf`)
- **Prior Ticket Notes:**
  - `940d5cf4-674e-433b-b8ed-a26040e9f68c`: consumed at `2026-12-22T09:46:48.728630+00:00` (preflight passed, no candidate checkpoint written).
  - `79efa1de-98bb-4ec8-9d33-1d57455db3c1`: expired at `2026-12-22T10:08:41.345628+00:00`.
- **Next Actions:**
  1. Locate Epoch 3 checkpoint, dataset, `APPROVALS/approvals.db`, HMAC secret, and training artifacts from another Drive account/backup before migrating GPU quota.
  2. Verify SHA-256 hashes before issuing a new single-use approval via `approve_800m_training.py`.
  3. Output Epoch 4 candidates to `/content/TRAINED_EPOCH4_CANDIDATE` without overwriting Epoch 3.
