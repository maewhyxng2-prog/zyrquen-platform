# 06 — Checkpoint Integrity, Retention (Max 10) & Cross-Worker Recovery

- **Document ID:** `ZYRQUEN-CT-06`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Extends:** `apps/core/training_infrastructure/recovery/checkpoint_recovery.py`, `apps/core/native/checkpoint.py`, `apps/core/workflow/recovery.py`
- **Depends On:** `01_SYSTEM_REQUIREMENTS.md`, `03_JOB_STATE_MACHINE.md`, `07_LEASE_AND_FENCING.md`

---

## 1. Preserved Baseline & Dataset Protection (Read-Only)

The following verified repository assets are **permanently read-only** and MUST NEVER be overwritten, pruned, renamed, or modified:
- `/checkpoints/phase6e_loop/best_6g.pt` (6G2 BEST, 4.3 MB) and `/checkpoints/phase6e_loop/best_loop.pt` (4.3 MB)
- `/data/learn_v2/*` (`manifest.json`, `train.jsonl`, `val.jsonl`, `unseen.jsonl`, `generation_report.json`, `rejected_examples.jsonl`)
- `/data/learn_hard_v4/*` (`train.jsonl`, `train_6g.jsonl`, `train_6g2.jsonl`, `val.jsonl`, `unseen.jsonl`)
- `FROZEN_BASELINE_NAMES` (`v7`, `v8`, `v9`) in `apps/core/native/registry.py`

When a Cloud Training job inherits `best_6g.pt` (`init_mode="inherit_readonly_checkpoint"`):
1. Source SHA-256 is verified prior to mount and verified again after loading.
2. Source is mounted read-only (`ro`); all new checkpoints write exclusively to isolated job paths: `artifacts/jobs/{job_id}/checkpoints/ckpt_step_{step:06d}.pt`.

---

## 2. Atomic Checkpoint Format & Maximum 10 Retention

Reconciling the existing `keep_last=3` discrepancy in `checkpoint.py` and `checkpoint_recovery.py`:
- **Canonical Retention Cap:** `MAX_CHECKPOINTS_PER_JOB = 10` (`keep_last = 10`).
- **Atomic Write Sequence (Zero Partial Corruption):**
  1. Pre-check `TrainingRuntimeGuard`: verify `disk_free >= 2.0 GB`, `new_disk_usage <= 1.0 GB`, `ram_rss <= 3.5 GB`, and finite loss (`math.isfinite`).
  2. Move model tensors to CPU (`{k: v.detach().cpu() ...}`) and serialize state containing:
     - `step`, `model` state dict, `optimizer` state dict, `scheduler` state dict (if present)
     - `model_config`, `training_config`, `plan_sha256`, `job_id`, `fencing_token`
     - `dataset_version`, `dataset_content_sha256`, `tokenizer_sha256`, `prompt_format`
     - `rng_state` (primitive lists compatible with `torch.load(..., weights_only=True)` — `allow_unsafe_pickle` permanently `False`)
     - `val_loss`, `train_loss`, `metrics_snapshot`
  3. Write to temporary file `ckpt_step_{step:06d}.pt.tmp` → `fsync()` → `os.replace()` to final `.pt`.
  4. Compute SHA-256 and write `.sha256` sidecar + update `zyrquen.checkpoint-manifest.v1` atomically.
  5. Upload `.pt` + `.sha256` + manifest to Remote Artifact Storage, verifying server-side SHA-256 and `fencing_token == current_fencing_token`.
  6. Only **after** the new checkpoint is verified committed, prune oldest **unpinned** checkpoints exceeding `10` (best-val checkpoint + latest checkpoint are always pinned).

---

## 3. Cross-Worker Recovery Protocol

When `LeaseManager` detects `WORKER_LOST` (`> 90s` without heartbeat) or an ephemeral GPU spot-instance is preempted:

```text
Worker A (Fencing Token = 4) dies at step 240
   │
   ▼ (>90s missed heartbeat)
Control Plane:
   1. Revoke Worker A lease; increment fencing_token -> 5
   2. Job state -> RECOVERING
   3. Locate latest checkpoint in Remote Storage with verified SHA-256 & manifest
      (e.g., step 200, ckpt_sha256 = abc123...)
   │
   ▼
CloudGpuProvisioner assigns Worker B (Token = 5)
   1. Worker B passes CUDA preflight
   2. Worker B downloads step 200 checkpoint + manifest
   3. Worker B verifies:
      - actual_sha256 == expected ckpt_sha256
      - plan_sha256 == job.plan_sha256
      - dataset_content_sha256 == plan.dataset_spec.content_sha256
      - tokenizer_sha256 == plan.tokenizer_spec.tokenizer_sha256
      - model_config == plan.model_spec
   │  [Any mismatch -> ABORT & BLOCKED_INTEGRITY_FAILED]
   ▼
Worker B restores model + optimizer + RNG state, resumes at step 201 -> 500
Control Plane records RecoveryEvent in `recovery_evidence[]`
```

---

## 4. `RecoveryEvent` Evidence Record

Every recovery attempt appends an immutable audit record:
```json
{
  "recovery_id": "uuid",
  "job_id": "uuid",
  "failed_worker_id": "worker-a",
  "replacement_worker_id": "worker-b",
  "failure_reason": "WORKER_LOST_90S_TIMEOUT",
  "old_fencing_token": 4,
  "new_fencing_token": 5,
  "resumed_from_step": 200,
  "checkpoint_sha256": "...",
  "sha256_verified": true,
  "identity_verified": true,
  "recovered_at_utc": "2026-12-03T11:00:00Z"
}
```
- **Max Automated Recovery Attempts:** Default `2` per job (`max_recovery_attempts = 2`) to avoid infinite GPU billing loops; on exhaustion, transition safely to `FAILED` with preserved last valid checkpoint.
