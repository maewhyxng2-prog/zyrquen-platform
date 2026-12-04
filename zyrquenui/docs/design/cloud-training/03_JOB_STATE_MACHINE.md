# 03 — Cloud Training Job State Machine

- **Document ID:** `ZYRQUEN-CT-03`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Depends On:** `01_SYSTEM_REQUIREMENTS.md`, `02_TRAINING_PLAN_SCHEMA.md`
- **Used By:** `04_WORKER_PROTOCOL.md`, `06_CHECKPOINT_AND_RECOVERY.md`, `07_LEASE_AND_FENCING.md`, `10_MOBILE_CONTROL_API.md`, `11_FAILURE_AND_RESOURCE_POLICY.md`

---

## 1. Canonical Job States

This state machine replaces the 4-state enum (`queued`, `running`, `completed`, `failed`) in `apps/api/training_models.py` and formalizes `docs/design/ZYRQUEN_Cloud_Training_Orchestrator_Design_v1.1.md` with explicit pause/checkpointing and blocked diagnostics.

### 1.1 Lifecycle States (12 Active / Terminal States)
1. **`CREATED`**: Initial DB record created from request; `TrainingPlan` not yet validated.
2. **`VALIDATED`**: `TrainingPlan` passed schema, parameter, dataset SHA-256, leakage, and resource cap checks; `plan_sha256` sealed.
3. **`APPROVED`**: Valid, unconsumed **Tier-2 single-use HMAC token** consumed/bound for this `job_id` + `plan_sha256`.
4. **`PROVISIONING`**: `CloudGpuProvisioner` is allocating or verifying a CUDA GPU machine (`provider_preference`).
5. **`LEASED`**: Healthy GPU Worker passed CUDA preflight (`verify_cuda_backend.py`) and acquired Lease + `fencing_token`.
6. **`RUNNING`**: Training subprocess is actively executing steps on GPU and streaming heartbeats/telemetry every 30s.
7. **`CHECKPOINTING`**: Explicit `CHECKPOINT_NOW` or interval atomic checkpoint + SHA-256 sync is in progress.
8. **`PAUSED`**: Training halted cleanly at a step boundary on operator `PAUSE` command; latest checkpoint SHA-256 verified and stored; GPU lease may be retained or released per policy.
9. **`RECOVERING`**: Triggered when active worker exceeds `90s` heartbeat timeout (`WORKER_LOST`) or transient GPU preemption occurs; `RecoveryCoordinator` is reassigning lease and syncing latest verified checkpoint to a new worker.
10. **`COMPLETED`** *(Terminal)*: Target steps (`<= 500`) finished OR early convergence achieved, final checkpoint SHA-256 verified, and `EvidenceReport` sealed (`overall_status` evaluated honestly).
11. **`FAILED`** *(Terminal)*: Non-recoverable failure (`NaN/Inf`, OOM after retry exhaustion, timeout `1200s/3600s` exceeded without resume authorization, or CUDA runtime crash).
12. **`ABORTED`** *(Terminal)*: Clean operator `STOP` / `ABORT` or security kill; final safe checkpoint preserved if valid, GPU released.

### 1.2 Blocked States (5 Non-Fabricated Fail-Closed States)
Whenever a prerequisite gate fails, the system **MUST** enter one of these explicit `BLOCKED_*` states with a machine-readable `blocked_reason`—**never** `PASS` and **never** CPU fallback:

1. **`BLOCKED_GPU_UNAVAILABLE`**: No NVIDIA/CUDA GPU available, `nvidia-smi` failed, PyTorch CUDA missing, or `verify_cuda_backend.py` failed.
2. **`BLOCKED_APPROVAL_REQUIRED`**: Missing, pending, expired, or invalid Tier-2 single-use HMAC approval token.
3. **`BLOCKED_BUDGET_EXCEEDED`**: Estimated or accrued GPU cost exceeds `max_budget_usd` or tenant quota (`CostController`).
4. **`BLOCKED_INTEGRITY_FAILED`**: `plan_sha256`, dataset manifest SHA-256, tokenizer SHA-256, checkpoint SHA-256, leakage gate, or `fencing_token` mismatch.
5. **`BLOCKED_RESOURCE_LIMIT`**: Violation of hard limits (`params > 5M`, `seq > 256`, `batch > 4`, `steps > 500`, `RAM > 3.5GB`, `disk_free < 2GB`, `new_disk > 1GB`).

---

## 2. State Transition Diagram

```text
CREATED ──[valid plan]──▶ VALIDATED ──[HMAC verified]──▶ APPROVED ──[request GPU]──▶ PROVISIONING
   │                          │                             │                             │
   │ [invalid schema/limit]   │ [missing HMAC]              │ [budget/quota]              │ [no GPU / CUDA fail]
   ▼                          ▼                             ▼                             ▼
BLOCKED_RESOURCE_LIMIT  BLOCKED_APPROVAL_REQUIRED     BLOCKED_BUDGET_EXCEEDED      BLOCKED_GPU_UNAVAILABLE

PROVISIONING ──[worker preflight PASS + lease]──▶ LEASED ──[subprocess start]──▶ RUNNING
                                                    │                               │
                     ┌──────────────────────────────┘                               ├──▶ CHECKPOINTING ──▶ RUNNING
                     │ [worker lost >90s]                                           ├──[cmd: PAUSE]────▶ PAUSED
                     ▼                                                              ├──[cmd: STOP]─────▶ ABORTED
                 RECOVERING ◀──────────────[heartbeat >90s / preemption]────────────┤
                     │                                                              ├──[max_steps + evidence]──▶ COMPLETED
                     ├──[healthy GPU + ckpt SHA ok]──▶ LEASED                       └──[NaN/OOM/Timeout/Fatal]───▶ FAILED
                     └──[no GPU available]───────────▶ BLOCKED_GPU_UNAVAILABLE
```

---

## 3. Transition & Fencing Rules

1. **Monotonic Fencing Guard**: Every transition from `LEASED`, `RUNNING`, `CHECKPOINTING`, or `PAUSED` submitted by a worker MUST carry `lease_id` and the current `fencing_token`. Any request with `token < current_fencing_token` returns HTTP `409 Conflict` (`STALE_FENCING_TOKEN`) and is ignored.
2. **Idempotent Control Commands**:
   - Issuing `PAUSE` while already `PAUSED` returns `200 OK` (no-op idempotent).
   - Issuing `RESUME` is valid **only** from `PAUSED` or `BLOCKED_GPU_UNAVAILABLE` (once GPU becomes available and a valid Tier-2 token authorizes GPU provisioning if previous GPU was released).
   - Issuing `CHECKPOINT_NOW` is valid only in `RUNNING`.
   - Issuing `STOP` is valid in `PROVISIONING`, `LEASED`, `RUNNING`, `PAUSED`, `CHECKPOINTING`, or `RECOVERING`.
3. **Allowed Commands Derivation**: The Control Plane computes `allowed_commands[]` deterministically from `(job.status, gpu_ready, approval_valid, user.role)` and returns it in every `GET /v1/training/jobs/{job_id}` response so Mobile/Web UI buttons strictly match real backend capability.
