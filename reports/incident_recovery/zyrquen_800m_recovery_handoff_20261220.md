# ZYRQUEN 800M Recovery and GPU Handoff — 2026-12-20

## Current disposition

The original 800M checkpoint was not recovered. A Drive scan searched:
- `/content/drive/MyDrive/ZYRQUEN_800M_RUNS`
- `/content/drive/MyDrive/ZYRQUEN_BACKUP`
- `/content`

No checkpoint candidate matched the expected SHA-256:
`1876b2949b91bb82c4a4d71bb6608ae0177c1569d710e76616431d834342efa6`.

A subsequent inventory found zero checkpoint candidates and one evidence file:
`/content/drive/MyDrive/ZYRQUEN_800M_RUNS/first_real_training/training_report.json`.

## What the previous report claims

The preserved report identifies:
- Architecture: `ZYRQUEN_800M_INDEPENDENT`
- Parameter count: 800,401,408
- Previous device: Tesla T4
- Training examples: 7
- Validation examples: 4
- Epochs recorded: 1
- Train loss: 5.729437669118245
- Validation loss: 5.699982643127441
- Initial parameter SHA-256: `214eaab3d22212b0cff1f10e709b61469aecc81f4abbc81f2c681901f5aa99f9`
- Final parameter SHA-256: `25656a5559cd1b1444aee520e7b15407b5b98987156da3f91f8bc27111e95183`
- Reported checkpoint SHA-256: `1876b2949b91bb82c4a4d71bb6608ae0177c1569d710e76616431d834342efa6`
- Unseen evaluation: `NOT_RUN_NO_UNSEEN_SPLIT`

These are claims preserved in the report, not independently verified checkpoint evidence. The checkpoint itself is currently missing. Seven training examples and four validation examples are insufficient to establish real-world repair capability.

## Current runtime status

At inspection time:
- PyTorch: `2.14.1+cpu`
- CUDA available: `False`
- Free disk under `/content`: approximately 107.49 GB

No new 800M training was started. Do not launch the run on this CPU-only runtime.

## GitHub/source inspection

GitHub code searches in `maewhyxng2-prog/zyrquen-platform` for:
- `ZYRQUEN_800M_INDEPENDENT`
- `zyrquen_800m_verified_repair`
- `real_training_report.v1`
- `800401408`

returned no matches. The training implementation and original dataset have not yet been located or validated.

## Handoff: next actions after switching account/runtime

1. Enable a GPU runtime (prefer a T4 or better) in the Colab account that will run training.
2. Verify `torch.cuda.is_available()` and record GPU model and VRAM.
3. Recover or reconstruct the exact model definition and training script from repository history, Drive, or source artifacts. Do not assume the old architecture from its report label alone.
4. Recover and validate source training/validation data. Create a separate unseen evaluation split with leakage checks before training.
5. If the original code/data cannot be recovered, declare a new run with a new run ID and freshly documented architecture/data provenance. Do not claim it resumes the missing checkpoint.
6. Save checkpoints, SHA-256 manifests, training logs, validation results, and unseen evaluation results to Drive and commit the reports/code to GitHub.
7. Do not report success based only on parameter count, step count, changed weights, or training loss. Require reproducible tests on unseen repair tasks.

## Integrity rules

- Do not overwrite or impersonate the missing checkpoint.
- Do not fabricate training data, metrics, or test results.
- Keep the old report as historical evidence.
- Any new checkpoint must have a new filename, run ID, SHA-256, and provenance record.
- No training was executed as part of this recovery/handoff update.

## Preparation audit update — source branch recovered, no training executed

A follow-up audit found the original 800M training implementation on the non-default branch
`fix/800m-t4-training-approval`. It was not present on `main`. The files were read from GitHub;
they were not merged, modified, or executed.

Verified source files on that branch:
- `python_core/zyrquen_800m/model.py` — independent decoder-only Transformer; config
  vocab=258, d_model=2048, 16 layers, 16 heads, d_ff=5400, max_seq_len=2048.
  Its parameter count derives to 800,401,408.
- `python_core/zyrquen_800m/train.py` — CUDA-only continuation trainer. Requires the exact
  checkpoint format `zyrquen.800m.repair_checkpoint.v1`, model and optimizer state, and a
  SHA-bound one-use approval. It refuses CPU fallback and missing checkpoint. It does not run
  unseen evaluation.
- `python_core/zyrquen_800m/prepare_real_repair_splits.py` — builds train, validation and
  held-out splits from genuine VERIFIED repair records; rejects synthetic rows, insufficient
  commit groups and train/validation commit overlap.
- `tools/approve_800m_training.py` — creates an explicit one-use approval bound to both
  dataset SHA-256 and base-checkpoint SHA-256.
- Supporting gates: `python_core/training_gate.py` and
  `python_core/approval_secret.py`. Approval secret is read from the existing private Drive
  secret file or configured Secret Manager; the loader does not create or rotate a secret.

Source blob SHAs read:
- model.py: `6e4ee7132d63e28e8e59ed4d87cd056e6ff9a36d`
- train.py: `3d6ebe236f0d2e384b532b75f6636ca539f679d9`
- prepare_real_repair_splits.py: `aea125c2e5da49c5ab90243b7cad3ae0000c0be7`
- approve_800m_training.py: `837988b40138b265e44598f3a19dc15b052b94db`
- training_gate.py: `dcc524d456526bda56fd08c5372c0e878d7feff3`
- approval_secret.py: `b90bab5ebc8e956a4f094044ced9340d817dffe4`

### Remaining hard blockers before any training
1. The exact original checkpoint is still missing; its required SHA-256 remains
   `1876b2949b91bb82c4a4d71bb6608ae0177c1569d710e76616431d834342efa6`.
2. No authoritative source JSONL containing the VERIFIED real-repair records has yet been
   located in the inspected Drive folders or repository search. The old report's 7 train / 4
   validation examples are not an adequate substitute.
3. The persistent approval secret file / Secret Manager availability has not been checked in
   the GPU account. Do not print or expose the secret.
4. No GPU preflight, backward test, split generation, training, or unseen evaluation has been
   run as part of this preparation audit.
5. The source branch has not been merged into main. Do not copy only selected scripts into a
   different code version; use the branch as a coherent source snapshot after reviewing its
   dependencies and commit history.

### Safe next sequence after switching account
- Mount Drive and inspect (without printing contents) whether the persistent approval secret file
  exists and is at least 32 characters.
- Clone/fetch the exact branch and record its commit SHA; verify all source blob SHAs above.
- Locate the authentic VERIFIED source JSONL and verify its SHA against its source manifest.
- Run split preparation into a new timestamped output directory only; inspect counts, repo/commit
  boundaries, duplicate/leakage checks, and sequence-length compatibility. Keep held-out unseen
  data separate from training and validation.
- Verify the exact checkpoint by SHA and format. If it remains missing, stop: the current trainer
  is a continuation-only runner and cannot safely start from random weights.
- Only after all artifacts pass, check CUDA device/VRAM, run the non-updating backward preflight,
  then obtain the owner's explicit SHA-bound approval. No approval and no training before this.
- Save any future output to a new run directory, never overwrite historical evidence; verify
  checkpoint reload, file SHA, parameter SHA change, validation, and separately held-out repair
  tests before making capability claims.

**Disposition:** preparation only. Existing source and historical evidence are preserved. No
checkpoint was recreated, no branch was merged, no secret was accessed, and no training was run.

