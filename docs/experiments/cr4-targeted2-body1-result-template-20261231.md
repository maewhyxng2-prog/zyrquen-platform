# CR4 TARGETED2_BODY1 Result Template

Date:
Run status: NOT RUN / ALIGNMENT_FAIL / TRAINED / EVAL_ONLY
Cell file: scripts/experiments/zyrquen-targeted2-body1-from-cr4-cell-v2.py
Cell commit:
Base: BASE_CR4
Base SHA-256: [STRIPPED 65 bytes]Candidate path:
Candidate SHA-256:
Candidate size:
Main checkpoint overwritten: NO

## Alignment Probe

- TARGETED2_ALIGNMENT_OK: YES / NO
- Probe row:
- Decoded labels preview:
- Weight values:
- Alignment failure message:

## Training

- Rows: 168
- Families: 14
- Epochs: 1
- Steps: 24
- Peak LR: 1.2e-6
- Loss recent by step:
- Training completed: YES / NO

## Metrics

| Metric | BASE_CR4 | TARGETED2_BODY1 | Gate |
| --- | ---: | ---: | --- |
| Foundation | 6/6 |  | 6/6 |
| diag27 native | 1/27 |  | above 1 or rows60 above 1 |
| rows60 native | 1/60 |  | above 1 or diag27 above 1 |
| NAME60 name_ok | 47/60 |  | at least 47/60 |
| NAME60 args_ok | 42/60 |  | at least 42/60 |
| NAME60 both_ok |  |  | record |
| NAME60 no_def | 2 |  | record |
| NAME60 name_extended | 0 |  | near 0 |
| NAME60 name_truncated | 0 |  | record |
| Teacher val120 loss |  |  | record |
| Teacher val120 target_acc |  |  | record |
| Teacher val120 signature_acc |  |  | no large collapse |

## Miss Examples

- 
- 
- 

## Decision

Decision: REJECT / KEEP_CANDIDATE_UNVERIFIED / PROMOTE_AFTER_SHA_READBACK
Reason:
Next patch:
GitHub evidence commit:
