# ZYRQUEN 800M recovery inventory — 2026-12-21

This inventory separates recorded mining evidence from source files that are actually present in GitHub, and separates a historical training report from a checkpoint binary that can be re-verified now.

## Architecture and training contract

- Independent decoder-only model; not Native V2 and not a step-count increase to the 420K baseline.
- Vocabulary: 258 byte-level tokens; hidden width: 2,048; 16 Transformer blocks; 16 attention heads; SwiGLU width: 5,400; context limit: 2,048.
- Expected instantiated parameter count: 800,401,408.
- Trainer requires an existing `zyrquen.800m.repair_checkpoint.v1` checkpoint containing model, optimizer, and config state.
- Tier-2 `training.execute` approval is single-use and SHA-bound to both the exact train JSONL and base checkpoint.
- No random-start fallback, Native V2 checkpoint conversion, synthetic repair data, or CPU training is allowed.

## Real-repair mining evidence recorded in GitHub

The V7 miner records only count a repair as VERIFIED when linked tests fail before the patch and pass after it. FAILED and UNVERIFIED rows must not be used as training examples. The recorded runs below all state `training: NOT RUN`, `checkpoint_modified: false`, and `synthetic_data_included: false`.

| Repository | Candidate commits | VERIFIED | FAILED | UNVERIFIED | Dataset SHA-256 |
|---|---:|---:|---:|---:|---|
| httpx | 14 | 8 | 3 | 3 | `545d9f99e07689556b6b1e52a32715372da2bdfc33df2e5611cc9939b3bde0e0` |
| requests | 9 | 2 | 7 | 0 | `a86ce0c53168090301272a3e919a783f94862d07030b6205052e7d079e44d602` |
| httpcore | 3 | 1 | 2 | 0 | `eeaecf0669f990c4726c1b56606f9df6d32f9751516cbbb1dc22cc2b566e24da` |
| anyio | 66 | 1 | 16 | 49 | `5589e53ef6091a891d5f8faac5c7d2246cfaae583afbbca91cb88e67d50e6290` |
| uvicorn | 2 | 0 | 0 | 2 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` (empty) |
| click (latest recorded run) | 27 | 14 | 5 | 8 | `fe3c780bc04e8a49b3944ddc90b047b2ac6c4982f26c957b90857842bc6c3e7b` |

Recorded total: 121 candidate commits, 26 VERIFIED, 33 FAILED, and 62 UNVERIFIED. This is a count of verified mining records, **not** the final number of usable training windows. The converter must re-check every record's evidence and the window builder must reject oversized changes without truncation. The mining reports explicitly say the target of hundreds of verified repairs was not met.

The earlier HTTPX V6 record reports 49 candidates: 9 VERIFIED, 38 UNVERIFIED, 2 FAILED. Its README also records a trial-miner SHA mismatch and excludes that trial miner from evidence.

## Recorded Drive archive locations and hashes

These values are copied from the committed `MINING_RESULTS.md` files. They are **recorded hashes, not a claim that the Drive archives were re-read and verified in this session**.

| Mining output | Drive archive | Recorded archive SHA-256 |
|---|---|---|
| httpx + requests | `MyDrive/ZYRQUEN_BACKUP/real_repair_mining/round_20261220_144123.tar.gz` | `f902843bf0b8f4ca7835a077fca0f7d0d7a90b19d7211581da31f0430eff6765` |
| httpcore | `MyDrive/ZYRQUEN_BACKUP/real_repair_mining/round_20261220_145434.tar.gz` | `91d00efffba185cf739742d969ddd055853214b2b695ea9d6b83b55bbc1ff421` |
| anyio | `MyDrive/ZYRQUEN_BACKUP/real_repair_mining/round_20261220_145946.tar.gz` | `29fef8b0aee7dbf8ae79b594f29ab8b7f700566ee36fa39b91d3bfe408bd8049` |
| uvicorn (empty verified set) | `MyDrive/ZYRQUEN_BACKUP/real_repair_mining/round_20261220_145614.tar.gz` | `c5ff3ee2c5a08cb3febf134d1d23fc3d3b7d7990e7caa1b0776e7a41aa690c2e` |
| click (latest recorded run) | `MyDrive/ZYRQUEN_BACKUP/real_repair_mining/round_20261220_152116.tar.gz` | `dc98e34fd24b4fe4083a826adb8c6c05256d1da8ecc545530ccf5328074cc661` |

The raw `v6_real_repair_pairs.jsonl` payloads are not committed in the repository; GitHub currently contains the manifests and result summaries. Do not reconstruct or replace the source records from summary counts alone.

## Checkpoint evidence

The historical first-run report records:
- 800,401,408 parameters on Tesla T4;
- 7 training examples and 4 validation examples;
- initial parameter SHA-256 `214eaab3d22212b0cff1f10e709b61469aecc81f4abbc81f2c681901f5aa99f9`;
- final parameter SHA-256 `25656a5559cd1b1444aee520e7b15407b5b98987156da3f91f8bc27111e95183`;
- checkpoint SHA-256 `1876b2949b91bb82c4a4d71bb6608ae0177c1569d710e76616431d834342efa6`;
- historical Drive path `MyDrive/ZYRQUEN_800M_RUNS/first_real_training/zyrquen_800m_repair.pt`.

That report is historical evidence only. The checkpoint binary is not in GitHub, and this inventory did not access Drive to re-verify its existence or SHA. Unseen evaluation was explicitly NOT RUN. Therefore the report does not establish current checkpoint recoverability or generalization.

The separate complete-backup seed file `INIT_800M/init_seed20261220.pt` has recorded SHA-256 `b60f0bb26e068f380ec276d2eb95b6a5924e6b0fb93fa122afc8ce101f086f3c`. It is not the same SHA as the historical trained continuation checkpoint and must not be substituted for it.

## Current blockers and next safe sequence

1. Recover the exact historical continuation checkpoint and verify its SHA-256 against `1876b294...342efa6`; do not replace it with the seed file.
2. Recover the raw mining archives from Drive, verify each archive SHA-256 against the recorded values, and extract only the real-repair JSONL files into a new staging directory.
3. Run `tools/prepare_800m_verified_repair_splits.py` on the recovered raw records. Require non-empty train and validation splits with zero commit overlap; preserve held-out repositories outside training.
4. Back up the resulting train/validation JSONL, manifest, source hashes, and recovery state to Drive and Git before GPU training.
5. Only after the checkpoint and data pass SHA/evidence checks, use the explicit Tier-2 approval flow. The approval must bind the exact dataset and checkpoint hashes.
6. Train on T4 with the new RoPE cache, gradient accumulation, and per-epoch immutable checkpoints. Measure step time, peak allocated/reserved VRAM, loss, validation, and actual weight SHA change.
7. Run the separate held-out evaluation only after its repository isolation is audited.

No approval secret, approval database, approval ticket, checkpoint binary, or training process was accessed or modified while preparing this inventory.
