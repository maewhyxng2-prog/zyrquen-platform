# ZYRQUEN Epoch 4 recovery and Agent integration work package

Status: **IN PROGRESS — mid-epoch trainer recovery and optional verified Drive mirroring implemented in source; CI/runtime verification pending**.

Audit basis: branch `fix/800m-t4-training-approval`, source/evidence head
`4703a3826681f5aca6a33a0b97b449228fc27330` (2026-12-24).

## Verified gaps

1. `python_core/zyrquen_800m/train.py` writes its checkpoint and report after the
   epoch loop. There is no configurable mid-epoch checkpoint interval.
2. The trainer does not persist/restore the current epoch row cursor, shuffled
   row order, Python/Torch/CUDA RNG state, or GradScaler state. A mid-epoch
   checkpoint therefore cannot yet promise exact continuation.
3. The trainer writes locally. A Drive copy and read-back SHA verification are
   external steps; this code cannot claim that a remote copy succeeded.
4. The repository has a Tool Center registry/orchestrator and a restricted
   Python sandbox. This audit has not established a verified end-to-end route
   from the 800M model's generated tool decision to an authorized tool call.
   Do not describe this as a working autonomous terminal agent yet.

## Added in this branch

- `python_core/zyrquen_800m/checkpoint_io.py`: atomic Torch/JSON writes and
  immutable recovery snapshot copy with size + SHA-256 read-back verification.
- `python_core/zyrquen_800m/train.py`: configurable optimizer-step recovery
  checkpoints (default 500 steps), saved shuffled order/cursor, optimizer and
  GradScaler state, Python/Torch/CUDA RNG state, partial-epoch loss counters,
  dataset SHA guards, and optional versioned Drive snapshots via `--backup-dir`, plus verified report copies and recovery manifests.
- `tests/python_core/zyrquen_800m/test_checkpoint_io.py`: tests for loadability,
  JSON validity, hash/size reporting, temp cleanup, and verified snapshot copy.
- `.github/workflows/zyrquen-checkpoint-tests.yml`: CI compile and focused test job.

## Required before Epoch 4 uses periodic recovery

- Run the new CI tests and a deterministic interruption/resume equivalence test.
- Validate mounted Google Drive behavior and available free space before a full
  800M run. Supply `--backup-dir` on the training command; without it the report
  explicitly says `NOT_CONFIGURED`.
- Verify snapshots and manifests from Drive independently after the run.
- Confirm the selected checkpoint cadence and storage budget before Epoch 4.

## Required before claiming autonomous tool use

- Trace model output through parser/planner -> capability registry -> policy
  authorization -> sandbox/worker execution -> independent result verification.
- Add a narrowly scoped workspace file/terminal capability. Do not expose an
  unrestricted shell; require path confinement, command allowlists, time/output
  limits, and explicit approval for destructive/network actions.
- Add integration tests proving a task can create/edit a file, run tests, read
  test output, and stop safely on denied permissions.
- Benchmark actual held-out repository repair tasks (patch correctness and test
  pass rate). Training loss alone is not a capability result.

## Safety boundary

This branch is isolated from the training branch. No checkpoint, secret,
approval database, or Drive file is modified. Merge only after tests and a
reviewed runtime integration.
