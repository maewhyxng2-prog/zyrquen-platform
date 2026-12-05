# PHASE 6G3 / 6G4 STATUS - LOCKED

## BEST (PRESERVED / READ-ONLY)
- best_6g.pt | 6G2 | Steps 10500 | SHA [STRIPPED 65 bytes] VAL 96/99 / UNSEEN 196/200 / SCORE 292
- Repro: 8/8 METRICS MATCH

## 6G3 - NOT PROMOTED
- Training DONE / Score 290 (VAL 95/99 + UNSEEN 195/200)
- Resolved 3 / Regression 5 / Both Failed 4
- Checkpoint: NOT PROMOTED, do not overwrite best_6g.pt

## 6G4 - NOT PROMOTED
- Training DONE / Score 291 (VAL 96/99 + UNSEEN 195/200)
- Checkpoint: NOT PERSISTED / NO FILE *6g4*.pt FOUND
- SHA reported = SHA of best_6g.pt (old file), NOT new checkpoint
- Do NOT create fake checkpoint from 6G2 / Do NOT edit metadata

## Exact 100%
- NOT ACHIEVED
