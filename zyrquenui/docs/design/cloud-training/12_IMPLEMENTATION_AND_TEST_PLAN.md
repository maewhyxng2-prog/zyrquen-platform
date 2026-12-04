# 12 — Migration, Implementation & Verification Plan

- **Document ID:** `ZYRQUEN-CT-12`
- **Status:** `DESIGN SPECIFICATION (PHASE C — IMPLEMENTATION NOT AUTHORIZED)`
- **Depends On:** `00_MASTER_ARCHITECTURE.md` through `11_FAILURE_AND_RESOURCE_POLICY.md`

---

## 1. Current Gate Status (Honest Baseline Assessment)

| Gate | Current Status | Verified Reason |
|---|---|---|
| **Phase C Architecture Docs (`00..12`)** | `IN_PROGRESS -> COMPLETE` | Written under `docs/design/cloud-training/` with zero source mutations |
| **Code Implementation** | **`NOT AUTHORIZED`** | Awaits explicit owner approval after Phase C documentation review |
| **GPU Provisioning** | **`BLOCKED / NOT AUTHORIZED`** | Local host has `NO_NVIDIA_SMI` and `TORCH_NOT_INSTALLED`; paid GPU not authorized |
| **Real Training Execution** | **`BLOCKED / NOT AUTHORIZED`** | Blocked by missing GPU/torch and missing Tier-2 HMAC runtime approval |
| **Git Push / Merge / Prod Deploy** | **`NOT AUTHORIZED`** | Prohibited without separate explicit owner sign-off |

---

## 2. Migration & Conflict Remediation Roadmap (Post-Approval Only)

### Phase I1 — Governance Bounds & Fail-Closed GPU Remediation
- **Files to Update (when authorized):**
  - `apps/core/workflow/resource_guard.py`: Align `WorkflowResourceGuard` to `500` steps, `1200s` experiment timeout, `3600s` loop timeout.
  - `apps/api/training_schemas.py`: Lock `max_steps <= 500`.
  - `apps/core/workflow/autonomous_training_loop.py`: Align `MAX_STEPS = 500`, `LOOP_TIMEOUT = 3600`.
  - `apps/core/native/checkpoint.py` & `apps/core/training_infrastructure/recovery/checkpoint_recovery.py`: Set `keep_last = 10` (`max_checkpoints = 10`).
  - `apps/core/training_infrastructure/gpu/resource_manager.py`: Remove `"cpu"` fallback in `select_device(require_gpu=True)` -> raise `GpuUnavailableError`.
  - Resolve missing `apps/core/native/dataset_v11` import referenced by `apps/api/routers/datasets.py:20` and `tests/native/test_checkpoint_resume.py`.

### Phase I2 — Control Plane Persistence, `TrainingPlan`, Lease & Fencing
- Add Alembic migration (`202612xx_10_cloud_training_control_plane.py` descending from `20261122_09_api_keys_auto_rotate.py`) creating `cloud_training_jobs`, `worker_nodes`, `job_leases`, `worker_commands`, `job_checkpoints`, `job_recovery_events`, and `job_evidence_reports`.
- Implement `TrainingPlanBuilder` (`plan_sha256`), `CloudJobStateMachine`, `LeaseManager`, and `FencingController`.
- Retire in-process `apps/api/training_jobs.py` (`ThreadPoolExecutor`) in favor of persistent queue dispatch.
- Deprecate duplicate local training endpoints in `server.ts` so `apps/api` is the single Control Plane authority.

### Phase I3 — GPU Provider Adapters, Worker Daemon & Live Training Hooks
- Implement `DedicatedCudaWorkerProvider` + cloud adapters under `apps/core/training_infrastructure/gpu/`.
- Implement outbound-only `GpuWorkerDaemon` (`30s` heartbeat, `90s` lost threshold, authentic NVML/`nvidia-smi` telemetry, redacted log streaming).
- Refactor `apps/core/native/train/__init__.py` & `python_core/v5/v5_trainer.py` so `cuda` is permitted **only** when executing a valid `plan_sha256` with verified Tier-2 HMAC, and add per-step `PAUSE`/`RESUME`/`STOP`/`CHECKPOINT_NOW` control hooks.

### Phase I4 — Unified Coding/Native Evaluation & Evidence Gate
- Update `apps/core/native/evaluation/coding.py` to support GPU inference (when GPU required) and emit separated `exact_match`, `syntax_accuracy`, `ast_accuracy` (`ASTValidator`), and `functional_accuracy` (`run_python_sandbox`).
- Implement `EvidenceReport` builder & `ModelRegistry` gate linkage.

### Phase I5 — Mobile Control API & Web/Android Consoles
- Implement `/v1/training/jobs/*`, `/v1/gpus`, `/v1/workers/*` routes (`10_MOBILE_CONTROL_API.md`).
- Upgrade `apps/web/src/components/TrainingPipelinePanel.tsx`, `WorkflowConsole.tsx`, and `android/.../realitycheck/` (`Api.kt`, `MainActivity.kt`) with all 14 real backend-wired controls.

---

## 3. Verification & Test Matrix (Required Before Production Sign-Off)

| Test Suite | Scope & Mandatory Assertions |
|---|---|
| **`test_training_plan_schema.py`** | Rejects `> 5M` params, `seq > 256`, `batch > 4`, `steps > 500`, `allow_cpu_fallback=true`; verifies deterministic `plan_sha256` |
| **`test_gpu_fail_closed.py`** | With no GPU / `torch` missing, asserts state transitions strictly to `BLOCKED_GPU_UNAVAILABLE` and **never** falls back to CPU |
| **`test_lease_and_fencing.py`** | Tests `30s` heartbeat renewal, `90s` expiry -> `WORKER_LOST`, `fencing_token` increment, and `409 Conflict` on stale-token telemetry/checkpoint writes |
| **`test_checkpoint_retention_10.py`** | Verifies atomic `os.replace`, `weights_only=True`, SHA-256 verification, `max_checkpoints=10` pruning, and read-only immutability of `best_6g.pt` & `/data/*` |
| **`test_cross_worker_recovery.py`** | Simulates Worker A termination mid-run -> Lease expiry -> Worker B resume from SHA-256 checkpoint -> verifies `RecoveryEvent` accuracy |
| **`test_coding_eval_and_sandbox.py`** | Verifies `exact_match`, `syntax_accuracy`, `ast_accuracy`, `functional_accuracy`, split zero-overlap, and blocking of external LLM modules in sandbox |
| **`test_tier2_hmac_security.py`** | Tests single-use HMAC consumption, replay rejection, `plan_sha256` mismatch rejection, non-admin `403`, and redacted audit logs |
| **`test_mobile_control_api.py`** | Verifies all 14 endpoints, `allowed_commands[]` gating, honest `UNAVAILABLE`/`BLOCKED` responses without mock data, plus Vitest & Android Gradle tests |

---

## 4. Production Readiness Acceptance Sign-Off

No Cloud Training deployment is complete until:
1. All 8 test suites above pass 100% (`pytest`, `vitest`, `tsc`, Android `./gradlew test`).
2. A live end-to-end soak test on a real CUDA GPU worker proves `START` → `CHECKPOINT_NOW` → `PAUSE` → `RESUME` → `WORKER_LOST` cross-worker recovery → `COMPLETED` → `EvidenceReport` → Admin Promotion without corrupting `best_6g.pt` or `/data/*`.
3. Zero external pretrained weights, zero external AI APIs, and zero fabricated metrics exist anywhere in the execution path.
