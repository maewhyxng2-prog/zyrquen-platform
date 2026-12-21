# Exp B Tier-2 training, evidence, and recovery

## Live request and execution flow

The existing code-training experiment endpoint is now request-only. It does not train:

1. `POST /api/developer/code-training/experiment` creates an isolated workflow run, writes a canonical dataset snapshot and a baseline checkpoint snapshot, binds their SHA-256 values plus the immutable config, and creates a pending Tier-2 approval.
2. `POST /api/developer/code-training/approval/:id/decide` accepts only an authenticated project owner (configured server-side with `ZYRQUEN_PROJECT_OWNER_USER_ID`) or authenticated admin. Identity and role are taken from the server session, never the request body.
3. `POST /api/developer/code-training/experiment/:runId/execute` accepts the run ID and approval ticket. The runner verifies the stored manifest and live dataset, then recomputes the SHA binding immediately before every optimizer update. The one-use ticket is atomically consumed before the first AdamW update. A mismatch, missing secret, expired/rejected/consumed ticket, or invalid signature aborts before the update.
4. Each optimizer step is logged to a run-scoped JSONL evidence log. A candidate checkpoint is saved separately from the base, copied into a versioned recovery directory, and verified against its SHA-256 manifest.
5. Train/validation/test losses are compared. Regression eligibility is evidence only; it does not promote or approve the candidate.

The legacy internal `run_code_training_experiment` dispatch is fail-closed and cannot start training directly.

## Components

- `python_core/exp_b_gate.py`: SHA-bound approval request, owner/admin decision, read-only verification, one-use consume.
- `python_core/exp_b_runtime.py`: dedicated workflow DB, durable request artifacts, Secret Manager lookup, API execution orchestration, run status and evidence.
- `python_core/exp_b_evidence.py`: fsynced JSONL events, immutable checkpoint snapshots, SHA manifests, recovery verification, regression eligibility.
- `python_core/code_problem_training.py`: invokes the authorization callback immediately before each AdamW update and records optimizer-step count.
- `tests/test_exp_b_gate.py`, `tests/test_exp_b_evidence.py`, and `tests/test_exp_b_optimizer_boundary.py`: approval scope/single-use, tamper/recovery, and callback-before-update tests.

## Runtime configuration

- Set `ZYRQUEN_PROJECT_OWNER_USER_ID` in the server environment to the owner's authenticated account ID. Do not accept this value from clients.
- Set `GOOGLE_CLOUD_PROJECT` (or `ZYRQUEN_APPROVAL_SECRET_RESOURCE`) and grant the Python runtime Secret Manager Secret Accessor on the existing `zyrquen-approval-secret`.
- The workflow approvals are stored in a dedicated `workflow_governance.db` under `ZYRQUEN_DATA_DIR`. This flow does not read or modify the separate legacy approvals database.
- No secret is generated, rotated, or printed. Missing credentials or secret access fail closed.

## Recovery and promotion boundary

Recovery artifacts live under `ZYRQUEN_DATA_DIR/exp_b/recovery`; request snapshots and event logs live under `ZYRQUEN_DATA_DIR/exp_b/runs/<run_id>`. A recovery manifest must pass size and SHA verification before it is trusted. Candidate checkpoints are never written over the base checkpoint.

Promotion remains a separate authorized operation. A passing regression report alone does not promote a model.

## Operational status

The code path is wired in this PR, but it is not production-verified until CI passes and the deployment has the owner ID, existing Secret Manager access, and shared persistent `ZYRQUEN_DATA_DIR` configured. No secret, legacy approval DB, old ticket, or training run was touched while implementing this change.
