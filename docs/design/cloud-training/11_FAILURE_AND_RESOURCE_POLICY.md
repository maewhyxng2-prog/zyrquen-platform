# 11 — Failure Handling & Resource Enforcement Policy

- **Document ID:** `ZYRQUEN-CT-11`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Extends:** `apps/core/workflow/resource_guard.py`, `apps/core/training/cost_limits.py`
- **Depends On:** `01_SYSTEM_REQUIREMENTS.md`, `03_JOB_STATE_MACHINE.md`, `06_CHECKPOINT_AND_RECOVERY.md`, `07_LEASE_AND_FENCING.md`

---

## 1. Failure & Resource Reaction Matrix

| Condition / Trigger | Threshold / Detection | Immediate Action | Terminal / Target State | Retryable? |
|---|---|---|---|---|
| **GPU / CUDA Missing** | `nvidia-smi` absent, `torch` missing, `cuda_available=false`, or `verify_cuda_backend` fail | Reject start immediately; **NO CPU fallback** | `BLOCKED_GPU_UNAVAILABLE` | Only after healthy GPU becomes available |
| **Missing / Invalid Tier-2 HMAC** | No token, expired, tampered, wrong `plan_sha256`, or already consumed | Refuse GPU provision, training, or promotion | `BLOCKED_APPROVAL_REQUIRED` | Requires fresh Admin HMAC |
| **Worker Lost** | Missed heartbeat `> 90s` (`WORKER_LOST_THRESHOLD_SEC`) | Revoke lease, `fencing_token += 1`, terminate old machine, launch recovery | `RECOVERING` → `LEASED` | Yes (up to `max_recovery_attempts = 2`) |
| **Stale Fencing Token** | `worker_token < current_fencing_token` | Return `409 Conflict`; ignore state & drop checkpoint commit | Unchanged (zombie halted) | No |
| **Loss NaN / Inf** | `not math.isfinite(loss)` or grad NaN before `optimizer.step()` | Abort step without updating weights; preserve last valid checkpoint | `FAILED` (`LOSS_DIVERGED_NAN_INF`) | **No** (non-retryable under same config) |
| **RAM Soft Limit** | Process RSS `> 3.0 GB` (3,072 MB) | Log `RAM_SOFT_EXCEEDED` warning, run `gc.collect()` / CUDA cache clear, alert UI | `RUNNING` (monitored) | N/A |
| **RAM Hard Limit / OOM** | Process RSS `> 3.5 GB` (3,584 MB) or `torch.cuda.OutOfMemoryError` | Abort step cleanly before corruption, `torch.cuda.empty_cache()`, preserve prior checkpoint | `BLOCKED_RESOURCE_LIMIT` / `FAILED` | **No** without reducing batch/seq |
| **Disk Reserve Breach** | Free disk `< 2.0 GB` or new job usage `> 1.0 GB` | Block checkpoint write/start; prune expired temp only (never delete `best_6g.pt` or `/data/*`) | `BLOCKED_RESOURCE_LIMIT` | Only after disk headroom restored |
| **CPU Thread Breach** | Active threads `> 2` | Enforce `OMP/MKL/torch` thread cap `<= 2` pre-run; fail preflight if overridden | `BLOCKED_RESOURCE_LIMIT` | No |
| **GPU Thermal Alert** | `gpu_temp_c > thermal_threshold_c` (e.g. `85°C` warn, `90°C` critical) | Warn UI toast at threshold; auto-`PAUSE` + safe checkpoint at critical thermal ceiling | `PAUSED` (`THERMAL_THROTTLED`) | Manual/cooldown `RESUME` |
| **Experiment Timeout** | Elapsed `> 1200s` (20 min) | Save safe checkpoint if finite, terminate experiment cleanly | `FAILED` / `PAUSED` (`EXP_TIMEOUT_1200S`) | Resume via new approved continuation |
| **Training Loop Timeout** | Elapsed `> 3600s` (60 min) | Force `STOP` + safe checkpoint + terminate cloud GPU machine | `ABORTED` / `FAILED` (`LOOP_TIMEOUT_3600S`) | Resume via new approved continuation |
| **Budget Exceeded** | Accrued cost `>= max_budget_usd` | Issue `STOP`, save checkpoint, call `GpuProvider.terminate()` | `BLOCKED_BUDGET_EXCEEDED` | Requires new Tier-2 budget approval |
| **SHA-256 / Leakage Mismatch** | Dataset, tokenizer, config, plan, or checkpoint hash mismatch or split overlap | Halt immediately; quarantine corrupted candidate; preserve read-only baselines | `BLOCKED_INTEGRITY_FAILED` | **No** |

---

## 2. Billing Safety Net (Cloud GPU Orphan Prevention)

1. Every ephemeral Cloud GPU container is launched with a provider-side **hard auto-shutdown timer** (`loop_timeout_s + 120s = 3720s`).
2. Control Plane's `15s` watchdog verifies that no machine remains `READY/PROVISIONING` when its owning job is `COMPLETED`, `FAILED`, `ABORTED`, or `BLOCKED_*`. Any orphaned machine triggers immediate `GpuProvider.terminate()` + audit alert.
