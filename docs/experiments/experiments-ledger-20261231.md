# ZYRQUEN Code Repair Experiment Ledger

Date: 2026-12-31
Branch: feat/m44-from-zip-20261229
Main checkpoint: not overwritten.
Current base: BASE_CR4.
TARGETED1: rejected.
TARGETED2_BODY1: cell prepared, not run yet.

## Board

| Metric | BASE_CR4 | TARGETED1 |
| --- | ---: | ---: |
| Foundation | 6/6 | 6/6 |
| NAME60 name_ok | 47/60 | 36/60 |
| NAME60 args_ok | 42/60 | 29/60 |
| NAME60 no_def | 2 | 2 |
| NAME60 name_extended | 0 | 12 |
| NAME60 name_truncated | 0 | 0 |
| diag27 native | 1/27 | 0/27 |
| rows60 native | 1/60 | not measured |
| diag27 tool-assisted prefill | 1/27 | not measured |
| rows60 tool-assisted prefill | 1/60 | not measured |

## GitHub Record

- b896349: docs(experiment): archive TARGETED1 failed cell
  - scripts/experiments/zyrquen_targeted1_from_cr4_cell.py
- b4692e2: docs(experiment): record NAME60 body bottleneck and TARGETED2 plan
  - docs/experiments/cr4-name60-targeted2-body1-20261231.md
- aac9ac2: chore(experiment): add TARGETED2 body1 cell
  - scripts/experiments/zyrquen-targeted2-body1-from-cr4-cell.py
  - Superseded by v2 before running. Do not run v1.
- Pending hardening patch:
  - scripts/experiments/zyrquen-targeted2-body1-from-cr4-cell-v2.py
  - docs/experiments/experiments-ledger-20261231.md
  - docs/experiments/cr4-targeted2-body1-result-template-20261231.md

## Checkpoints

- BASE_CR4 SHA-256: [STRIPPED 65 bytes]- TARGETED1 SHA-256: d7ed8cfe48175d6d8d136f26fe3d33bacaf0f044fdcfc6daa91cd67b4715147e
- TARGETED2 candidate name:
  ZYRQUEN_CANDIDATE_CR4_TARGETED2_BODY1_BEST_UNVERIFIED.pt
- Checkpoint .pt files are not stored in GitHub.

## Diagnosis

Signature extraction from prompt was 80/80 for name and args on diag27 plus
rows60 union. Prefilling the correct signature did not improve executed pass
rate. The bottleneck is body generation: identifier copying, syntax, and
common repair templates.

TARGETED1 long rename augmentation damaged name boundaries and produced
suffix extensions. Do not repeat it.

## Next Run Order

1. In the Colab CR4 session, run only
   scripts/experiments/zyrquen-targeted2-body1-from-cr4-cell-v2.py.
2. If TARGETED2_ALIGNMENT_FAIL appears, stop. Do not train. Record the decoded
   label preview and fix alignment first.
3. If training completes, record base and post metrics in the result template.
4. Run NAME60 read-only evaluation on BASE_CR4 and TARGETED2 candidate with
   the same rows60 selection. Record name_ok, args_ok, both_ok, no_def,
   name_extended, and name_truncated.
5. Promote nothing unless every gate passes.

## Promotion Gates

- Foundation: 6/6
- NAME60 name_ok: at least 47/60
- NAME60 args_ok: at least 42/60
- NAME60 name_extended: near 0
- diag27 native or rows60 native: improves above 1
- Teacher validation120 recorded with no large signature_acc collapse
- Candidate SHA-256 and read-back verified before any promotion decision
