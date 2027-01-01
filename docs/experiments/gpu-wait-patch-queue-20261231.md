# GPU Wait Patch Queue

Date: 2026-12-31
Status: GPU unavailable. CPU and preparation patches only. No training run.

## Already In GitHub

- b896349: TARGETED1 failed cell archived
- b4692e2: NAME60 evidence and TARGETED2 plan
- aac9ac2: TARGETED2 body1 cell v1, superseded before running
- 510f181: TARGETED2 body1 cell v2, experiment ledger, result template

Current base remains BASE_CR4. TARGETED1 remains rejected.
TARGETED2_BODY1 remains NOT RUN.

## CPU Audit Done While Waiting

Script: scripts/experiments/audit-code-repair-dataset.py

Local audit result on data/code_repair_v1:

- Train rows: 1700
- Validation rows: 300
- Train categories: bug_repair 425, edge_cases 255, refactoring 170,
  regression 170, repository 85, root_cause 255, specification 340
- Validation categories: bug_repair 75, edge_cases 45, refactoring 30,
  regression 30, repository 15, root_cause 45, specification 60
- Families: 40 train, 40 validation
- Overlap ids: 0
- Overlap prompts: 0
- Overlap function names: 153
- Non-def targets are root_cause rows; def targets parse cleanly in audit.
- Every TARGETED2 family has at least 12 available train rows after removing
  validation prompts.
- Several TARGETED2 families have zero train rows whose function name is absent
  from validation, so function-name overlap is a dataset property to remember
  when interpreting NAME60. Prompt overlap is zero.

## Prepared While GPU Is Out

- scripts/experiments/audit-code-repair-dataset.py
  CPU-only dataset audit. No torch, no GPU, no file written.
- scripts/experiments/zyrquen-name60-eval-cell.py
  Read-only NAME60 evaluation cell for BASE_CR4 or TARGETED2 candidate.
  If exact old ROW60_IDS are not supplied, it creates deterministic
  ROWS60_V3_DEF_ONLY and labels it not comparable to old NAME60.
- docs/experiments/gpu-wait-patch-queue-20261231.md
  This queue and run order.

## When GPU Returns

1. Pull branch feat/m44-from-zip-20261229 in Colab.
2. Run only scripts/experiments/zyrquen-targeted2-body1-from-cr4-cell-v2.py
   in the CR4 namespace.
3. If TARGETED2_ALIGNMENT_FAIL appears, stop and record decoded labels.
   Do not train.
4. If candidate is saved, record candidate SHA-256 and size.
5. Run NAME60 eval cell for BASE_CR4 and TARGETED2 candidate with the same
   row selection. Prefer exact old ROW60_IDS if recovered; otherwise use ROWS60_V3_DEF_ONLY for both and record the BASE baseline before judging candidate.
6. Fill docs/experiments/cr4-targeted2-body1-result-template-20261231.md
   into a dated result file and patch it into GitHub.
7. Promote nothing unless foundation, NAME60, diag27 or rows60, teacher
   validation120, and SHA read-back gates all pass.

## Board

Foundation 6/6. NAME60 BASE_CR4 name_ok 47/60, args_ok 42/60.
diag27 1/27. rows60 1/60. TARGETED1 rejected. BASE_CR4 kept.
