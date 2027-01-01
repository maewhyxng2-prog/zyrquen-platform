# CR4 NAME60 Evidence and TARGETED2_BODY1 Plan

Date: 2026-12-31
Status: BASE_CR4 kept. TARGETED1 rejected. TARGETED2_BODY1 not trained yet.

## Checkpoints

- BASE_CR4 SHA-256: d565bf275b11b5a6e13cbda2ab71036133a60ecd83aa5998b19be4355e0ea412
- TARGETED1 SHA-256: d7ed8cfe48175d6d8d136f26fe3d33bacaf0f044fdcfc6daa91cd67b4715147e
- TARGETED1 cell archived in GitHub commit: b896349
- Checkpoint .pt files are not stored in GitHub.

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

NAME60 rows: 60 of validation 300.
Diag27 plus rows60 union: 80 rows.
Prompt extraction check: name_ok 80/80, args_ok 80/80, no_match 0.

## Diagnosis

The bottleneck is no longer the function signature. Extracting the name and
args from the prompt is perfect on the union set, and prefilling the correct
signature does not improve executed pass rate.

Observed body failures from BASE_CR4 with assisted signature:

- includes_item(values, needle): body used `next` and misspelled `needle` as `neadle`.
- mean_value_or_zero(xs): body generated `x % 0` instead of a mean-or-zero template.
- value_or_default(data, key, default): conditional syntax was invalid.

TARGETED1 long-name renaming hurt name boundaries. Examples include
`repeat_word_ter`, `lookup_value_or_or`, `item_or_default_default`, and
`max_or_default_default`. Do not repeat long rename augmentation.

BASE_CR4 name misses were mostly byte-level spelling corruption, for example
`smallest_or` to `slulul_or`, `in_range_inclusive` to `inin_range_inclusive`,
`how_many_above` to `hog_many_above`, and `overlay_dict` to `overlat_dict`.

## TARGETED2_BODY1 Plan

Goal: patch body generation from BASE_CR4 without damaging name boundaries.

- Base: BASE_CR4 only. Do not continue from TARGETED1.
- Data: train split only, 168 rows, original train function names and args.
- No long rename augmentation.
- Focus families: membership, average_or_zero, lookup_default,
  max/min_or_default, first_or_default, get_or_default, safe_divide,
  merge_override, unique_preserve, flatten_once, count_above, remove_value,
  sum_even, sign_label.
- Loss weights: signature about 0.25, body 1.0, body identifiers copied from
  args about 3.0. Exact implementation requires inspecting batch_tensors token
  alignment before writing the training cell.
- Training: 1 epoch first, about 24 steps at batch 7 targeted rows plus 1
  foundation replay row per batch.
- Peak LR: about 1.2e-6, lower than TARGETED1 at 2.5e-6 for 2 epochs.
- Candidate path name:
  ZYRQUEN_CANDIDATE_CR4_TARGETED2_BODY1_BEST_UNVERIFIED.pt
- Do not overwrite BASE_CR4 or the main checkpoint.

## Promotion Gates

Candidate is not promoted unless all gates pass:

- Foundation: 6/6
- NAME60 name_ok: at least 47/60
- NAME60 args_ok: at least 42/60
- NAME60 name_extended: near 0, no TARGETED1-style suffix extension
- diag27 native or rows60 native: improves above 1
- Prefill body-only evaluation also recorded to isolate body improvement
- Teacher validation120 recorded; no large signature_acc collapse

## Next Step

Inspect `batch_tensors` in the Colab session to confirm input_ids, labels, and
weights alignment. Then write the TARGETED2_BODY1 cell with body-weighted loss.
No training has been run for TARGETED2_BODY1 yet.
