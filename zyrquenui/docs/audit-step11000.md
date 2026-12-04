# AUDIT ZYRQUEN V2 Step 11000

## Status
HOLD_STEP_11000 - NO PROMOTE - NO 12000 - NO DEPLOY

## Reference checkpoint
- 11000_c: 49fb737161bffd0d237ea0185db711bd4d95c9b16a6c6d7c9d265f672e8f5f3f
- 11000: 74acfe1e6ecd0557da87418b0c6fea7820d37293d29e0056e9ad2e1c91764b9c
- 11000_b: 4d7df29d4f0c594d71839894632594caed8762ad1516343037506d072ba2bb31

## Findings
- Optimizer m/v exact match: max_abs_diff 0.0, nonzero 0
- Params/m/v/history identical across 3 files, config_hash identical
- Only torch_rng_state differs
- RNG metadata bug: rng_restored only tracks py_rng, not torch_rng
- Validation regression: 10000 loss 4.6283 ppl 102.337 acc 0.5353 -> 11000 loss 5.2785 ppl 196.076 acc 0.5317

## Source
- Save: python_core/v2/zyrquen_v2_pure.py:2412 torch_rng_state
- Load: python_core/v2/zyrquen_v2_pure.py:2642-2644 torch.set_rng_state
- Metadata bug: 2637-2653 rng_restored only py_rng

## Regression Finding - lm_head Dominant Drift (NOT Root Cause Confirmed)
- lm_head_w mean drift 0.1446, max 0.6368, highest vs tok_emb 0.006, layers 0.0256, final_gamma 0.0434
- Eval 10000: loss 4.6283 ppl 102.337 acc 0.5353 -> Eval 11000_c: loss 5.2785 ppl 196.076 acc 0.5317, train loss 0.2670
- Hypothesis pending test: lm_head overfit, LR 0.00225 trigger. Need isolated experiment before Root Cause Confirmed.
- Baseline: Step 10000. HOLD: Step 11000_c. NO 12000.
