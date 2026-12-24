# Evidence Update 2026-12-24

**Append-only evidence record.** This is a new file, intended to follow `evidence_miner_v2_ci_run_20261223.md` and `evidence_800m_lineage_audit_20261222.md`; it does not modify either prior document.

**Evidence provenance:** Values below come from terminal/Colab output pasted by the user in chat and small metadata/JSON content read through the Drive connector. No secret contents were read. The assistant did not execute code on the user's device. User-reported terminal output is identified as such and is not independently reproduced here.

## Status summary

| Area | Status |
|---|---|
| Smoke test (small model, split_v3) | **PASS — EXECUTION ONLY** |
| Model capability (all models) | **UNVERIFIED** |
| 800M training | **NOT RUN** |
| Epoch 2 checkpoint hash | **PASS** — hash reportedly checked 3 times |
| Epoch 3 checkpoint (`e7fe319e…`) | **UNVERIFIED** |
| Usable Tier-2 ticket | **NONE** |
| Verified Repair CI | **NOT RUN** |
| This document backed up/uploaded to Drive or GitHub | Before this GitHub commit: **NOT DONE**; see repository publication record after commit |

The small-model result (NativeTransformerLM, tool-assisted dataset) must not be combined with native-model or 800M results.

## 1. Miner 500 — commit and evidence

- GitHub Actions run `51255073379` (`workflow_dispatch`, `max_commits=500`) on branch `feature/miner-v2-test-execution-sandbox`: status `success`.
- `miner_commit=d81b17e3`; `source_head=2b050dd9`.
- `patch_validation`: 357 pairs; SHA_EQUAL 357/357; unique 357. **Source: user-reported terminal output.**
- Stage status:
  - `discovery_extraction=COMPLETED` (file existence checked only).
  - `patch_application=COMPLETED` (file existence checked only).
  - `test_execution=TESTS_PASSED`, scope `CONTROLLED_PRINT_SMOKE_ONLY`.
  - `repair_correctness=UNVERIFIED`.
- Probe: 198 commits inspected; 32 commits changed both src and test (.py) and are **CANDIDATES ONLY**, not proven fixes. Of 53 test files observed, 16 did not use third-party imports (first-pass filter).
- Verified Repair harness: user created two files and reported matching SHA-256:
  - `zyrquen_autonomous_miner/verified_repair.py` — `5ac8aacdce3195e78f78429ab21860e56f45e87b50a04575adca6e2c6e447999`
  - `.github/workflows/miner-v2-verified-repair.yml` — `061ee320fb8d48f381e1ee1ca7fc811529958b076c1027c7bbd8cc83e2bf18e8`
  - Local commit `9e4fc4e`; push was rejected (non-fast-forward), so this commit was not confirmed on GitHub. CI run: **NOT RUN**.
- First candidate `0e411f10` was a feature commit (`governance require_explicit_secret`), not a bug fix, and was never run through the harness.

## 2. 800M Recovery Audit — checkpoint, dataset, SHA-256

- Epoch 2 checkpoint:
  - SHA-256: `aed8f26c853c7d489dccf6bb1c12e3a8b99c9b4c60446b318a22fe6317d1b20b`
  - Size: `6,403,317,071 B`
  - Hash reportedly checked three times; latest user-pasted status on 2026-12-24 02:54 Thailand time: `CHECKPOINT HASH VERIFIED`.
- Dataset used for epochs 1–3:
  - train: `873,024 B`, SHA-256 `be4c34cfce3b80a4bcbf79a3b10bf20d3d92aaf825af58399ba2671367d0ea4c`
  - validation: `44,364 B`, SHA-256 `012ab5c30fad3b33e9e6a259b381abb898d5d31774134a88446fbd2ac59ee66b`
  - unseen: no hash available in that view.
- Drive evidence files in Work07 (JSON contents were read through the Drive connector and reported to match the user's pasted records):
  - `800M_CHECKPOINT_SHA256_VERIFICATION.json`: status `VERIFIED`, `training_started=false`, source commit `3813004e58d793a740329b44b0f7ffd4ecff4ce0`, plus paired `.sha256`.
  - `800M_DATASET_SHA256_VERIFICATION.json`: status `VERIFIED`, `training_started=false`, plus paired `.sha256`.
- Work07 was inferred to be the Drive account mounted in Colab by comparing evidence-file creation times (19:54/19:55 UTC) with the user's run times.
- Multiple `TRAINED_800M_NEW` locations were found (Work2, Work0, Work07); their contents differ.
- Security:
  - Work07 `.zyrquen` folder permissions were reported as “anyone with the link can view”.
  - Changing it to Restricted and creating a new approval secret are **NOT VERIFIED**.
  - A temporary credential had appeared in chat; the user instructed that it be discarded. It was not used to sign any ticket.
  - No usable Tier-2 ticket: `7e358cba…` was used; `44cda30f…` expired.

## 3. Epoch 3 — findings and unresolved items

### Reported findings

From `training_report.json` in Work07, folder “โฟลเดอร์ไม่มีชื่อ”:

- Report states `TRAINED`, Tesla T4, `base_checkpoint_epoch=2`, base SHA-256 `aed8f26c…` (matching the Epoch 2 hash above), `completed_epoch=3`.
- `train_sha256=be4c34cf…`; `validation_sha256=012ab5c3…` (the same dataset files listed above).
- Reported output checkpoint SHA-256: `e7fe319e5ccbfa296558cf807f21d52e71a37458dac249e7e47548b42ef9d0f0`.
- History: epoch 1 (of the rerun) train_loss `2.8814`, validation_loss `2.7314`; unseen evaluation `NOT_RUN_NO_UNSEEN_SPLIT`.
- `approvals.db` in the same folder had modification time `2026-12-22 07:26:25 UTC`, matching the time the user reported the ticket was used. The database rows were not read in this audit.

### Unverified

- The .pt file matching SHA `e7fe319e…` was not found by filename/metadata search across the seven Drive accounts. Work07 folder `EPOCH3_RERUN_20261222` was empty; Work0 search did not find files inside.
- `training_report.json` is a self-generated report, not an HMAC approval ticket.
- Reported validation loss `2.7314` is close to `2.731` previously measured on a different validation file (SHA `a7472a79…`, 48,464 B); the matching result is unexplained and is not treated as verification.
- Earlier measurements on 2026-12-22 data (train SHA `9301df34…`, 945,024 B; unseen SHA `35ff8a99…`): init seed `20261220` VAL `5.677` / UNSEEN `5.701`; `e7fe319e` VAL `2.731` / UNSEEN `2.906`. These are loss values only, not capability evidence.
- Epoch 4 attempt using AdamW ended in T4 OOM; ticket `7e358cba` was consumed without training. The official trainer uses SGD.
- Operational conclusion: do not retrain from `aed8f26c…` with `be4c34cf…` as though it were a new epoch; this would repeat the Epoch 3 base/data combination. Locate and verify the actual `e7fe319e…` checkpoint file first.

## 4. Dataset split — original leakage and split_v3

### Original split (`data/tool_train.txt`, `tool_val.txt`, `tool_unseen.txt`)

- `data/tool_trajectories_v2.jsonl`: 220 rows = 55 tools × 4 goal phrases, generated from keywords associated with each tool.
- The original splitter distributed rows from the same tool across all splits. Every tool appeared in train/val/unseen (110/55/55 rows); inputs and observations were identical while only goal phrasing differed. Therefore unseen was not genuinely unseen and results from this split are unusable for generalization claims.
- The target tool ID was correlated with the keyword source used to create the goal, allowing lookup-style shortcuts.

### split_v3 (grouped by hashed capability_id)

The user-pasted script assigned each capability to one split using SHA-256(capability_id) modulo 100 and asserted that capability IDs did not overlap:

| Split | Rows | Distinct tools | JSONL SHA-256 |
|---|---:|---:|---|
| train | 120 | 30 | `a13e09d068730b513114519f601bdbb78edca0cb7279aea33d3b9d825e327af7` |
| val | 72 | 18 | `49521679aed172229002c5f3b0b9ecaa70ca10fa0b61ff175b48b36a3c4ff14e` |
| unseen | 28 | 7 | `95458be44bfb31258a329252e000886838402f8d976b435dd84b2620393f20ba` |

- Total: 220 rows / 55 tools.
- Capability ID overlap assertions across all three splits passed in the pasted run.
- Observation hash overlap reported: train–val = 1; train–unseen = 0.
- **Not measured in the pasted run:** val–unseen observation overlap. Therefore no claim is made that all observation hashes are disjoint across all three splits.
- Unseen has only seven held-out tools (seven independent tool groups), so results are highly variable.
- Goal labels still derive from tool keywords, a possible shortcut.
- New files under `data/split_v3/` and `scripts/collect_tool_trajectories.py` were not committed in the user's reported local state; original data was not modified.

Raw manifest summary pasted by the user:

```json
{
  "train": {"rows": 120, "tools": 30},
  "val": {"rows": 72, "tools": 18},
  "unseen": {"rows": 28, "tools": 7},
  "obs_overlap": {"train_val": 1, "train_unseen": 0},
  "label": "tool-assisted, real tool outputs, group-held-out by tool"
}
```

Source file: `data/tool_trajectories_v2.jsonl`, 220 rows, 266,590 B.

## 5. Smoke test — PASS — EXECUTION ONLY

- User-pasted command ran in `~/zyrquen-platform` (Termux), with `PYTHONPATH=.:python_core` and `timeout 600`:
  `train_neural_model(train.txt, val.txt, unseen.txt, max_seq_len=192, target_vocab_size=1024, epochs=1, allow_cpu=True)`.
- Model: small `NativeTransformerLM`, pure Python CPU path, one epoch, default seed. Dataset classification: tool-assisted. This is not the 800M model and is not evidence of native capability.

Raw terminal output:

```text
sec 417.7 ok True status TRAINED
{'initial_train_loss': 7.34, 'initial_val_loss': 7.313, 'initial_test_loss': 7.4251, 'final_train_loss': 3.1749, 'final_val_loss': 4.8545, 'test_loss': 4.3723, 'test_accuracy': 0.3069}
```

### Interpretation limits

- One run completed within the timeout; this supports execution success and shows train loss decreased.
- Train loss (3.1749) is substantially below validation loss (4.8545), consistent with a generalization gap.
- Unseen loss (4.3723) below validation loss (4.8545) can occur due to sampling variation; only seven held-out tools were present.
- The definition of `test_accuracy` has not been inspected: `METRIC_DEFINITION=UNVERIFIED`. It may be next-token accuracy, not correct tool selection.
- **Important input limitation:** the pasted split script's `.txt` serializer includes `GOAL`, `TOOL`, `INPUT`, `OBS <status>`, and `NEXT`; it does not serialize `observation.output`. Thus, despite the JSONL source containing tool observations, this smoke-test text input did not include the detailed actual tool output. It cannot demonstrate learning to interpret tool outputs.
- No baseline and no repeated-seed runs were performed.
- Checkpoint persistence from this smoke test is unknown: **UNVERIFIED**.
- Labels: `SMOKE_TEST=PASS — EXECUTION ONLY`; `MODEL_CAPABILITY=UNVERIFIED`; `UNSEEN_EVALUATION=PROVISIONAL`.
- Do not combine this result with native-model or 800M results.
- The first smoke test on the original leaking split did not return a result: `NOT RUN`; that split is invalid for capability evaluation regardless.

## 6. Open work and recovery status

- User-side actions still requiring confirmation:
  - Set Work07 `.zyrquen` permissions to Restricted.
  - Create/secure a new approval secret through the approved process; do not expose secret contents.
  - Locate the actual .pt file for SHA `e7fe319e…` and verify its full hash.
  - Decide the Epoch 4 data/training plan.
  - Issue a Tier-2 ticket only when ready and through the existing approval gate.
- To resume the rejected Verified Repair push: fetch, inspect the diff, and reconcile with a safe rebase (no force push) before running Verified Repair CI.
- Before this publication, Drive backup/upload of this document was **NOT DONE**. GitHub publication is recorded in the commit containing this file; this does not imply Drive backup.
- No training, checkpoint mutation, approval-gate bypass, or Verified Repair CI execution is authorized or performed by this evidence update.


## Appendix A — split_v3 manifest and on-disk SHA-256 verification (2026-12-24 19:18 Thailand time)

**Append-only addendum.** The preceding sections are retained unchanged. Source: user-pasted Termux output from `~/zyrquen-platform`, including `cat manifest.json && sha256sum …`; the assistant did not execute these commands.

### Original manifest output

```json
{
  "train":  {"rows": 120, "tools": 30, "sha256": "a13e09d068730b513114519f601bdbb78edca0cb7279aea33d3b9d825e327af7"},
  "val":    {"rows": 72,  "tools": 18, "sha256": "49521679aed172229002c5f3b0b9ecaa70ca10fa0b61ff175b48b36a3c4ff14e"},
  "unseen": {"rows": 28,  "tools": 7,  "sha256": "95458be44bfb31258a329252e000886838402f8d976b435dd84b2620393f20ba"},
  "obs_overlap": {"train_val": 1, "train_unseen": 0},
  "label": "tool-assisted, real tool outputs, group-held-out by tool"
}
```

Formatting was expanded for readability; values are as pasted. The manifest does not report val–unseen observation overlap.

### SHA-256 values reported by `sha256sum`

| File | SHA-256 |
|---|---|
| `data/split_v3/train.jsonl` | `a13e09d068730b513114519f601bdbb78edca0cb7279aea33d3b9d825e327af7` |
| `data/split_v3/val.jsonl` | `49521679aed172229002c5f3b0b9ecaa70ca10fa0b61ff175b48b36a3c4ff14e` |
| `data/split_v3/unseen.jsonl` | `95458be44bfb31258a329252e000886838402f8d976b435dd84b2620393f20ba` |
| `data/split_v3/train.txt` | `467bbfba7d6136edd0a3e436492af98998d3a2027b9f8264d9f32b003a61491e` |
| `data/split_v3/val.txt` | `bc9994190c78acd5ebde9467d86db49dbd2617965afdea25701cc40c51a7e288` |
| `data/split_v3/unseen.txt` | `603c6de6885df51367530b05082a20ea33a7df7cbf727f4dc2e0f06d570aa1f1` |
| `data/tool_trajectories_v2.jsonl` | `f9e443d2ad89eb6604e505cf4539c77006ed70150237b879174e56b9ebdc0de7` |

### Verification interpretation

- The three on-disk `.jsonl` SHA-256 values match the corresponding hashes printed in the manifest: **PASS — HASH CONSISTENCY**, based on the pasted terminal output.
- The source `tool_trajectories_v2.jsonl` hash begins `f9e443d2ad89eb66`, matching the prefix reported at creation time. This is a prefix comparison only, not a full historical hash comparison.
- The three `.txt` hashes are first recorded values in this evidence; there is no earlier value for comparison.
- `git status --short` showed only `?? scripts/collect_tool_trajectories.py`; it showed no `data/` files and no modified tracked files. The reason split data does not appear (possibly an ignore rule) was not inspected: **UNVERIFIED**. No commit was made for those local files in the pasted session.
- The repeated smoke-test output (`sec 417.7`, `final_val_loss 4.8545`, `test_loss 4.3723`, `test_accuracy 0.3069`) matches the previously recorded output. This is a repeated paste, not a second training run.
- The terminal also shows the initial invocation from `~` failing because `data/tool_trajectories_v2.jsonl` was not found there; rerunning from `~/zyrquen-platform` succeeded. This is a working-directory issue, not evidence that the repository data was missing.
- Pasting the JSON manifest as shell commands produced `/bin/sh: … not found` messages. Those messages do not indicate a split-generation failure and do not establish that the files were modified.

### Status after this addendum

- Split JSONL hash consistency: **PASS — BASED ON USER-PASTED SHA256SUM OUTPUT**.
- Observation overlap: train–val = 1; train–unseen = 0; val–unseen = **NOT MEASURED**.
- Smoke test: **PASS — EXECUTION ONLY**; no new run occurred in this addendum.
- Model capability: **UNVERIFIED**.
- 800M training: **NOT RUN**.
- Epoch 3 checkpoint: **UNVERIFIED**.
- Drive backup of this document and split_v3 files: **NOT DONE / NOT VERIFIED**.
- GitHub publication: this addendum is being appended to the existing evidence file in a new commit; this does not imply Drive backup or commit of the user's local split files.
