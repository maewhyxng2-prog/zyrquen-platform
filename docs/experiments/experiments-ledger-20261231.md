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
   name_extended, and name_truncated. If exact old ROW60_IDS are unavailable,
   use ROWS60_V3_DEF_ONLY for both; it is not comparable to old NAME60 and
   needs its own BASE baseline.
5. Promote nothing unless every gate passes.

## Promotion Gates

- Foundation: 6/6
- NAME60 name_ok: at least 47/60
- NAME60 args_ok: at least 42/60
- NAME60 name_extended: near 0
- diag27 native or rows60 native: improves above 1
- Teacher validation120 recorded with no large signature_acc collapse
- Candidate SHA-256 and read-back verified before any promotion decision

## Complete Score Board Appendix

### Scope separation

BASE_CR4 and TARGETED1 scores above are separate from ZYRQUEN_ONE epoch38
Termux and Mali GPU scores below. Vulkan component results measure runtime
correctness and timing. They do not by themselves prove complex code repair.

### BASE_CR4 and TARGETED1 additional checks

| Check | Result |
| --- | ---: |
| Prompt signature extraction name_ok on diag27 plus rows60 union | 80/80 |
| Prompt signature extraction args_ok on diag27 plus rows60 union | 80/80 |
| Prompt signature extraction no_match | 0 |
| TARGETED1 decision | rejected |
| TARGETED2_BODY1 | NOT RUN |

Prefilling the correct signature did not improve executed pass rate.
The recorded bottleneck is body generation: identifier copying, syntax,
and common repair templates.

### ZYRQUEN_ONE epoch38 Termux CPU and Mali GPU

| Test | Result |
| --- | ---: |
| Tokenizer and prompt audit | PASS |
| Foundation Termux CPU exec | 6/6 |
| Foundation GPU Mali exec | 6/6 |
| Stability Termux CPU name_ok by exec namespace | 8/12 |
| Stability Termux CPU exec | 2/12 |
| Stability textual function name | 12/12 |
| Stability correct signature | 10/12 |
| Stability GPU Mali name_ok by exec namespace | 8/12 |
| Stability GPU Mali exec | 2/12 |
| Signature-only add prompt on GPU | FAIL, generated return a * b |
| Unseen functional test on Termux | NOT RUN |

Stability by variant family: write_style 0/4, paraphrase 0/2,
fix_style 0/2, fix_paraphrase 2/4. The two passes were divide
fix_paraphrase and get_item fix_paraphrase.

GPU foundation timing scope: 1061 executed positions, 379 generated
tokens including EOS, 104544.747 ms total, 98.534 ms per executed
position including prefill, command recording, submission, waiting,
and greedy argmax. Record overhead was 6460.692 ms.

GPU stability runtime cleanup: explicit Vulkan cleanup verified after
the earlier FORTIFY destroyed-mutex warning. Process exit was 0, 12 texts
were produced, PGEN_CLEANUP_OK count was 1, FORTIFY destroyed-mutex count
was 0, and generated texts/pass results were identical to pre-cleanup
evidence. Remaining runtime warning: Mali driver could not open
/sys/module/mali_kbase/parameters/large_page_conf. Model result remains
2/12.

### Vulkan runtime correctness and timing

| Evidence | Result | Scope |
| --- | --- | --- |
| Matvec batched max_abs_err values | 1.31e-06, 2.58e-06, 1.31e-06, 1.31e-06 | benchmark only, not runtime |
| Synthetic chain token | 121.852 ms/token, max_abs_err 2.29e-06 | synthetic chain only, not model runtime |
| Synthetic chain layer | 5.798 ms/layer, max_abs_err 5.37e-06 | synthetic chain only |
| Synthetic chain per dispatch | 523.375 ms/token | synthetic chain only |
| Derived matvec-only upper bound | 8.21 tokens/sec | derived, not separately measured |
| Full layer0 | 10.889 ms/layer, overall_max_abs_err 7.6e-07 | layer0 evidence |
| Layer0 decode | 3.071 ms/position, x2_mean_abs_err 9.5e-07 | layer0 decode evidence |
| Layer0 fused MR best | 7.755 ms/layer, overall_max_abs_err 8.3e-07 | layer0 evidence |
| Layer0 LS sweep candidate | 7.508 ms/layer | layer0 candidate timing |
| RoPE KV attention | 0.049192 ms/position, attn_mean_abs_err 1e-07 | attention evidence |
| 28-layer model decode argmax | 34/34 | known-prompt decode |
| 28-layer model decode logits error | max 2.289e-05, mean 4.17e-06 | known-prompt decode |
| 28-layer model decode timing | 87.09 ms/token, 11.482 tokens/sec | known-prompt decode scope |
| Model generation match vs CPU reference | 30/30 | generation feedback evidence |
| Model generation prompt argmax | 34/34 | prompt logits evidence |
| Model generation prompt logits max_abs_err | 2.67e-05 | prompt logits evidence |
| Model generation prefill timing | 88.306 ms/token | recorded generation run |
| Model generation submitted timing | 95.021 ms/submitted token | recorded generation run |

Detailed component evidence remains in the vulkan JSON files under
docs/experiments. Layer0 diag and layer0 fp16 JSON files are retained
as evidence files even where the score scan extracted no scalar score field.

### Dataset and training status

| Item | Status |
| --- | --- |
| BIG1 all40 | NOT_RUN_GPU_OUT |
| TARGETED2_BODY1 | NOT RUN |
| Prompt diversity preview | PREVIEW_NOT_TRAINING, 320 rows |
| Uncovered pattern preview | CPU preview only, NOT APPROVED TO TRAIN |
| Diag27 coverage audit | CPU audit only |
| Targeted2 selection preview | CPU preview only |
| Main checkpoint overwritten | no |

### Interpretation

Foundation is stable at 6/6 in the recorded BASE_CR4 board and in
ZYRQUEN_ONE epoch38 Termux CPU and Mali GPU runs. Stability remains
2/12 on both Termux CPU and Mali GPU, so the GPU runtime reproduces
the measured model behavior instead of hiding the weakness.

The main capability bottleneck remains specification following in body
generation, especially paraphrase and write_style prompts, identifier
copying, operator selection, syntax closure, and edge-case templates.
Runtime correctness scores must not be presented as complex or unseen
repository repair scores.
