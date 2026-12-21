# Exp B Tier-2 training, evidence, and recovery

## Current components

- `python_core/exp_b_gate.py`: binds a pending/approved one-use Tier-2 request to the run ID and checkpoint, dataset, and config SHA-256 values.
- `python_core/exp_b_evidence.py`: writes fsynced JSONL evidence events, creates immutable versioned checkpoint snapshots with SHA manifests, verifies recovery artifacts, and evaluates before/after loss metrics.
- `tests/test_exp_b_evidence.py`: tests snapshot verification, tamper detection, metric regression handling, and event logging.

## Required runtime order

The application integration must use the server-authenticated identity and configured owner identity. Never accept user ID, role, owner ID, secret, or approval status from a request body.

1. Resolve the selected dataset, initial checkpoint, and immutable training config from trusted server-side records.
2. Call `verified_binding` with the actual files and config.
3. Call `request_approval`; this creates a pending request only.
4. Owner/admin decides through an authenticated server route.
5. Immediately before the first optimizer update, recompute the binding from disk and call `consume_before_optimizer`. If any SHA, run ID, step, status, expiry, or signature check fails, abort before optimizer state is created or modified.
6. Emit run-start and optimizer-step events with `append_event`. Do not include secrets, raw credentials, or private dataset contents.
7. At configured intervals and at run completion, call `snapshot_checkpoint` into a versioned recovery directory. Never point it at the base checkpoint path.
8. Before resume, call `verify_recovery_manifest`; refuse to load on any size or SHA mismatch.
9. Evaluate the same audited train/validation/test splits before and after training. `evaluate_candidate` reports eligibility only; it does not approve or promote a checkpoint.
10. Promote only through a separate, explicitly authorized model-promotion action. Preserve the previous approved checkpoint.

## Important boundary

These helpers do not themselves expose an HTTP route, discover a production WorkflowStore, configure a secret provider, or wrap the optimizer in `run_code_problem_experiment`. Until those integration points are connected and exercised end-to-end, Exp B training must remain blocked. Unit tests of evidence helpers are not proof that the live training route is gated.
