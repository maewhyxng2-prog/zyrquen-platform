# ZYRQUEN Code Repair Baseline EP38

Date: 2026-12-31

## Direction

ZYRQUEN is developed from a code generator into a code understanding,
debugging, and autonomous code repair model. Capability is judged by real
task results, not by training loss and not by the number of rounds.

Phases:

- EP34 Generalization
- EP35 Bug Detection
- EP36 Code Repair
- EP37 Edge Cases
- EP38 Regression Repair
- EP39 Repository-Level Repair
- EP40 Independent Evaluation

Target training mix:

| Capability | Target |
| --- | ---: |
| Bug analysis and repair | 25% |
| Specification following | 20% |
| Debug and root cause | 15% |
| Edge cases | 15% |
| Regression testing | 10% |
| Refactoring | 10% |
| Repository understanding | 5% |

This mix is a design target. It is not a claim that training with this mix
has already happened.

## Locked decision from AUTO rounds

Five complete rounds were judged. Round 6 was stopped during evaluation and
had no FINAL_BEST, so it is not used as evidence.

| Item | Status |
| --- | --- |
| Foundation | PASS 6/6 |
| Generalization | NOT CONFIRMED |
| Old unseen evaluator | INVALID FOR CODE REPAIR |
| Main checkpoint | KEEP epoch 38 |
| Round 6 | NOT RUN TO COMPLETION |
| Production | BLOCKED |

Unseen name-check results in the five complete rounds were 3, 4, 3, 5, 4
out of 10. Best 5/10 means five correct function names. It does not mean
five code repair tasks passed real tests.

Per-item name-check results over five complete rounds:

| Function | Result |
| --- | ---: |
| wrap_singleton | 5/5 |
| group_records | 5/5 |
| dump_strict_json | 4/5 |
| dedupe_steps | 3/5 |
| apply_overrides | 1/5 |
| format_duration | 1/5 |
| digest_text | 0/5 |
| transpose | 0/5 |
| last_n | 0/5 |
| merge_intervals | 0/5 |

The old unseen 10 items were used repeatedly for checkpoint selection.
They are downgraded to diagnostic items only. They are no longer an
independent evaluation set and must not be used to select checkpoints.
Validation is used for checkpoint selection. A new independent set is
reserved for EP40 and is used once.

## Evaluator rule

The code repair evaluator checks, in order:

1. Syntax parses.
2. Exact function name exists.
3. Signature and arguments match the task.
4. Code executes.
5. Behavior tests pass.
6. Edge-case tests pass.

A correct name alone is never a pass. Example: `group_records(records)`
fails with SIGNATURE_MISMATCH when the task requires
`group_records(records, key)`.

Diagnosis tasks and code repair tasks use separate output formats.
Diagnosis returns the root cause. Repair returns corrected code.

## Checkpoint identity

Main checkpoint file, stored in Drive and not in GitHub:

`/content/drive/MyDrive/ZYRQUEN_BACKUP/ZYRQUEN_ONE.pt`

| Field | Value |
| --- | --- |
| Epoch | 38 |
| Size bytes | 794563684 |
| SHA-256 | 3e200fb49ef420a5022a4846e0551f8c034046aa04d492980f62c222d1e233e8 |
| vocab_size | 258 |
| d_model | 768 |
| n_layers | 28 |
| n_heads | 6 |
| d_ff | 2048 |
| max_seq_len | 2048 |
| norm_eps | 1e-05 |
| Parameters | 198620928 |
| State dict tensors | 255 |
| Stored dataset label | auto_round |
| Stored objective | target_only |
| Stored result | 11/16 under the old metric |

Stored result 11/16 is foundation 6 plus unseen name-check 5 under the old
metric. It is not a code repair pass rate.

Prompt format in the notebook:

- Byte-level tokens.
- Start token 256.
- Prompt bytes after rstrip, followed by two newline bytes.
- Stop token 257.
- Context window used by greedy generation: last 2048 tokens.
- Foundation generation max_new: 160.

The in-RAM model after the stopped seed 61 round must never be used as a
training base. Reload ZYRQUEN_ONE.pt, verify SHA-256, verify config
compatibility, and load with strict state dict checking before use.

## Baseline verification

Readiness result:

- GPU: Tesla T4, CUDA available.
- Checkpoint exists with the size and SHA-256 above.
- Config matched the model on every field.
- Strict state dict load: all keys matched successfully.
- Loaded epoch: 38.
- Model parameters after load: 198620928.

Baseline foundation outputs from epoch 38 passed the new evaluator 6/6,
including signature, behavior, and added edge cases:

| Task | Result |
| --- | --- |
| foundation_add | PASS |
| foundation_reverse_text | PASS |
| foundation_divide | PASS |
| foundation_first_item | PASS |
| foundation_parse_number | PASS |
| foundation_get_item | PASS |

## Checkpoint acceptance gate

A new checkpoint may replace the main checkpoint only when all gates pass:

- Foundation 6/6.
- Validation better than the previous best validation result.
- Regression suite does not drop.
- Checkpoint reloads and SHA-256 read-back verifies.

## Work order

Evaluator first, then dataset, then readiness check, then one training
round, then real testing. Dataset creation and training start require
separate explicit approval. No dataset creation or training is authorized
by this baseline record.
