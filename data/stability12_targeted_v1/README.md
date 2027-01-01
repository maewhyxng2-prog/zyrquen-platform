# ZYRQUEN Stability12 Targeted Dataset V1

Targeted data for epoch38 stability failure classes: operator binding, index binding, return-constant binding, exact signatures, guard syntax, and cross-family contamination.

The exact 12 stability prompts are excluded from train, validation, and unseen. Unseen uses alias function names that do not appear in train or validation. This dataset does not authorize training by itself; training requires a separate explicit order.

Counts: train 828, validation 138, unseen 24. Seed: 20270101.

Rebuild:

```bash
python3 scripts/experiments/build_stability12_targeted_dataset.py
```
