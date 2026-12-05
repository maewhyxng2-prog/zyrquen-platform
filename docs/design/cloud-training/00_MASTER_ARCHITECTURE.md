# 00 — ZYRQUEN Ω∞ Cloud GPU Training & Mobile Control: Master Architecture

- **Document ID:** `ZYRQUEN-CT-00`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Repository Baseline:** `maewhyxng2-prog/zyrquen-platform`
- **Supersedes / Expands:** `docs/design/ZYRQUEN_Cloud_Training_Orchestrator_Design_v1.1.md`
- **Approval Scope:** Documentation design only. No source code, database schema, configuration, GPU provisioning, training execution, or production deployment is authorized by this document.

---

## 1. Mission & Architectural North Star

**ZYRQUEN Ω∞** is an Autonomous Foundational Intelligence (NGI) platform engineered to **develop, train, evaluate, recover, and govern its own native neural models** (`ZyrquenModel` / `NativeTransformerLMV2`) through **Cloud GPU execution**, while providing **real, deterministic mobile and web control** over every lifecycle stage.

This architecture resolves the structural limitations identified in the Phase A/B repository audit:
1. **Decouples Control Plane from Execution Plane**: Eliminates single-process API-coupled executors (`apps/api/training_jobs.py` `ThreadPoolExecutor` and `apps/core/workflow/queue.py` in-process worker) so API restarts or worker crashes never destroy active training state.
2. **Enforces Fail-Closed GPU Governance**: Removes all silent CPU fallbacks (`apps/core/training_infrastructure/gpu/resource_manager.py::select_device()`) and hardcoded CPU locks (`apps/core/native/train/__init__.py`, `apps/core/training/orchestrator.py`, `apps/core/workflow/handlers/groups.py`) when Cloud GPU is required—transitioning strictly to **`BLOCKED_GPU_UNAVAILABLE`** when GPU is absent.
3. **Unifies Resource & Retention Limits**: Locks every layer to the canonical ZYRQUEN governance budget (`<= 5M` parameters, `seq_len <= 256`, `batch_size <= 4`, `steps <= 500/experiment`, `CPU threads <= 2`, `RAM soft 3.0GB / hard 3.5GB`, `Disk reserve >= 2GB`, `New disk <= 1GB`, `max_checkpoints = 10`, `experiment_timeout = 1200s`, `loop_timeout = 3600s`).
4. **Guarantees Cross-Worker Reliability**: Introduces persistent job state, **30s Heartbeat / 90s Worker-Lost Threshold**, distributed **Leases**, monotonic **Fencing Tokens**, and SHA-256 verified **Cross-Worker Checkpoint Recovery**.
5. **Preserves Native Independence & Historical Assets**: Zero external pretrained weights, zero external AI APIs, zero Hugging Face / Qwen dependencies, and strict **read-only protection** of `/checkpoints/phase6e_loop/best_6g.pt` and `/data/*`.

---

## 2. System Context & Plane Separation

```text
+-----------------------------------------------------------------------------------+
|                            CLIENT CONTROL SURFACE                                 |
|   [Mobile-First Web UI: apps/web]      [Android App: com.zyrquen.realitycheck]    |
|     - 14 Real Backend Controls           - TLS 1.3 + EncryptedSharedPreferences   |
|     - Zero Mock Metrics / Buttons        - Real Telemetry / Approvals / Promote   |
+-----------------------------------------+-----------------------------------------+
                                          | HTTPS (TLS 1.3)
                                          v
+-----------------------------------------------------------------------------------+
|                   EDGE GATEWAY (infra/cloudflare/api-gateway)                     |
|   - Control Plane Proxy ONLY (NO training execution, NO GPU keys, NO weights)     |
|   - Correlation-ID injection, cache-control: no-store, strict HTTPS upstream      |
+-----------------------------------------+-----------------------------------------+
                                          | HTTPS + JWT / RBAC
                                          v
+-----------------------------------------------------------------------------------+
|                      CONTROL PLANE (apps/api + apps/core/workflow)                |
|   - Training Orchestrator & Immutable TrainingPlan Builder (plan_sha256)          |
|   - Tier-2 Single-Use HMAC Authorization Gate (WorkflowGovernance)                |
|   - Persistent Job Queue, State Machine, LeaseManager & FencingController         |
|   - CloudGpuProvisioner, Evidence Verifier, ModelRegistry (promote/rollback)      |
|   - Mobile Control API (/v1/training/jobs/*, /v1/gpus, /v1/models/registry/*)     |
+-------------------+---------------------------------------------+-----------------+
                    | Outbound-Only Worker Tunnel (HTTPS/WSS)     | Verified Uploads
                    | (30s Heartbeat, 90s Lost, Fencing Token)    | (SHA-256 + Fence)
                    v                                             v
+-----------------------------------------+     +-----------------------------------+
|      EXECUTION PLANE (Cloud GPU)        |     |   IMMUTABLE ARTIFACT STORAGE      |
|   - GpuWorkerDaemon (CUDA Preflight)    |---->|   - Preserved Baselines (RO):     |
|   - Isolated Training Subprocess        |     |     checkpoints/phase6e_loop/     |
|     (ZyrquenModel / ZyrquenV5Trainer)   |     |     data/learn_v2/, data/learn_*  |
|   - Live Signal Hooks:                  |     |   - Job Checkpoints (max 10/job)  |
|     PAUSE / RESUME / STOP / CKPT_NOW    |     |   - Evidence & Audit Logs (WORM)  |
|   - Coding AST + Sandbox Evaluator      |     |   - ModelRegistry Artifacts       |
+-----------------------------------------+     +-----------------------------------+
```

---

## 3. Core Subsystem Responsibilities

### A. Control Plane (`02`, `03`, `07`, `09`, `10`)
- **Training Orchestrator & Job Queue**: Compiles a deterministic `TrainingPlan` with `plan_sha256`, checks dataset integrity (`manifest.json`), validates resource bounds, enqueues jobs into persistent storage, and coordinates recovery.
- **Authorization Gate (`apps/core/workflow/governance.py`)**: Enforces Tier-2 single-use HMAC-SHA256 signatures bound to `(approval_id, job_id, action_type, plan_sha256, max_budget_usd, expires_at)` before dispatching GPU provisioning, training, or model promotion.
- **Lease & Fencing Controller**: Grants 90-second leases renewed every 30 seconds and issues strictly monotonic `fencing_token` integers validated on every state mutation and artifact commit.
- **Mobile Control API (`10_MOBILE_CONTROL_API.md`)**: Exposes real REST + SSE endpoints for all 14 required mobile/web controls, dynamically advertising `allowed_commands[]` so disabled or blocked states never render fake active controls.

### B. Execution Plane (`04`, `05`, `11`)
- **Cloud GPU Provisioner (`05_GPU_PROVIDER_INTERFACE.md`)**: Extends `apps/core/training_infrastructure/gpu/provisioner.py::GpuProvider` with strict budget ceilings and mandatory preflight (`tools/gpu_probe.py` + `tools/verify_cuda_backend.py`). Fails closed with `BLOCKED_GPU_UNAVAILABLE` if CUDA is unavailable.
- **GPU Worker & Heartbeat (`04_WORKER_PROTOCOL.md`)**: Connects outbound-only to the Control Plane; reports real NVML/`nvidia-smi` GPU utilization, VRAM used/total, GPU temperature, CPU threads (`<= 2`), RAM RSS, and disk reserve every `30s`.
- **Training Subprocess**: Runs `ZyrquenModel` / `ZyrquenV5Trainer` inside guarded runtime boundaries supporting graceful `PAUSE`, `RESUME`, `STOP`, and `CHECKPOINT_NOW` without corrupting weights.

### C. Model Training & Coding Evaluation (`02`, `06`, `08`)
- **Native Transformer & Coding Training**: Trains strictly from random initialization or verified read-only native checkpoints (e.g. a copy of `best_6g.pt` mounted read-only—never mutated in place).
- **Split Isolation**: Enforces zero overlap across `train`, `validation`, `test`, and `unseen` splits prior to training (`data/learn_v2/manifest.json` & `apps/core/native/dataset.py`).
- **AST & Sandbox Verification**: Evaluates code generation and correction using `python_core/v4/core/ast_validator.py::ASTValidator` and `python_core/tool_center/sandbox.py::run_python_sandbox` (`python -I`, stripped env, blocked network/shell/external AI SDKs).
- **Continual Learning**: Reuses `python_core/v5/v5_trainer.py::ZyrquenV5Trainer` structural weighting and leak-filtered `ExperienceReplayBuffer` with regression gates.

### D. Reliability & Evidence (`06`, `07`, `08`, `11`)
- **Checkpoint Manager**: Writes atomically via `os.replace`, enforces `weights_only=True`, attaches `.sha256` sidecars, retains at most **10 checkpoints**, and verifies SHA-256 on upload and resume.
- **Cross-Worker Recovery**: When a worker misses heartbeats for `> 90s` (`WORKER_LOST`), Control Plane revokes its lease, increments `fencing_token`, provisions/assigns a healthy GPU worker, transfers the latest SHA-256 verified checkpoint, and records a `RecoveryEvent`.
- **Evidence Gate**: Computes an immutable `EvidenceReport` combining native loss, coding accuracy (`exact_match`, `syntax_accuracy`, `ast_accuracy`, `functional_accuracy`), `unseen` & `regression` deltas, GPU telemetry, SHA hashes, and approval audit.

---

## 4. Conflict Resolutions Applied Across This Design Suite

The Phase A/B discovery audit uncovered five direct conflicts in the existing codebase. All 13 documents in `docs/design/cloud-training/` enforce the following canonical resolutions:

1. **Step & Timeout Caps (`resource_guard.py` & `training_schemas.py` vs Governance)**:
   - *Conflict found*: `WorkflowResourceGuard` allowed `1000` steps and `14400s` loop timeout; `training_schemas.py` allowed `max_steps <= 1000`.
   - *Canonical Resolution*: Locked to **`steps <= 500` per experiment**, **`experiment_timeout = 1200s`**, **`loop_timeout = 3600s`** (`01_SYSTEM_REQUIREMENTS.md`).
2. **Checkpoint Retention (`checkpoint.py` & `checkpoint_recovery.py` vs Governance)**:
   - *Conflict found*: `keep_last=3` default in both checkpoint managers.
   - *Canonical Resolution*: Locked to **`max_checkpoints = 10`** (`06_CHECKPOINT_AND_RECOVERY.md`).
3. **CPU Fallback & Hardcoded CUDA Blocking (`resource_manager.py`, `native/train/__init__.py`, `orchestrator.py`, `groups.py`, `coding.py`)**:
   - *Conflict found*: `ResourceManager.select_device()` falls back to `"cpu"` when GPUs are absent; `native/train/__init__.py` unconditionally raises `PermissionError` for `"cuda"`; `orchestrator.py` and `groups.py` hardcode `device="cpu"`.
   - *Canonical Resolution*: Zero CPU fallback when Cloud GPU is required (`BLOCKED_GPU_UNAVAILABLE`). GPU execution is gated cleanly by a **Tier-2 Single-Use HMAC Token + Signed `TrainingPlan`** (`05_GPU_PROVIDER_INTERFACE.md`, `09_SECURITY_AND_AUTHORIZATION.md`).
4. **API-Coupled Executors & Immediate Crash Failure (`training_jobs.py`, `queue.py`, `routers/training.py:_reconcile_run`)**:
   - *Conflict found*: Training runs inside API server threads and `_reconcile_run` immediately marks orphaned runs `failed` on restart.
   - *Canonical Resolution*: Execution moves to remote GPU workers with **30s Heartbeat / 90s Timeout / Fencing Tokens / Cross-Worker Recovery** (`04`, `06`, `07`).
5. **Parallel Control Stacks (`server.ts` vs `apps/api`) & Missing `dataset_v11` Import**:
   - *Conflict found*: `server.ts` exposes separate local training endpoints while Next.js & Android target `apps/api`; `apps/api/routers/datasets.py` imports absent `apps/core/native/dataset_v11`.
   - *Canonical Resolution*: `apps/api` (FastAPI) is designated the sole Canonical Control Plane API; `server.ts` training endpoints are marked `DEPRECATED_CANDIDATE`, and `dataset_v11` remediation is explicitly scheduled in `12_IMPLEMENTATION_AND_TEST_PLAN.md`.

---

## 5. Document Map (`docs/design/cloud-training/`)

| File | Scope | Primary Dependencies |
|---|---|---|
| `00_MASTER_ARCHITECTURE.md` | Master overview, plane separation, conflict resolutions | All (`01`–`12`) |
| `01_SYSTEM_REQUIREMENTS.md` | Requirements, resource bounds, governance locks | `00` |
| `02_TRAINING_PLAN_SCHEMA.md` | Immutable `TrainingPlan`, `plan_sha256`, validation | `01`, `06`, `09` |
| `03_JOB_STATE_MACHINE.md` | 12 core/active states + 5 `BLOCKED_*` states, transitions | `01`, `02`, `04`, `07` |
| `04_WORKER_PROTOCOL.md` | Outbound-only HTTPS/WSS, 30s heartbeat, commands, logs | `03`, `07`, `09` |
| `05_GPU_PROVIDER_INTERFACE.md` | `GpuProvider` adapters, CUDA preflight, no CPU fallback | `01`, `04`, `11` |
| `06_CHECKPOINT_AND_RECOVERY.md` | Atomic checkpoints (max 10), SHA-256, cross-worker recovery | `01`, `03`, `07` |
| `07_LEASE_AND_FENCING.md` | 90s leases, 30s renewal, monotonic fencing tokens | `03`, `04`, `06` |
| `08_EVIDENCE_AND_VERIFICATION.md` | Unified evidence, AST/sandbox coding eval, anti-false-PASS | `01`, `02`, `06` |
| `09_SECURITY_AND_AUTHORIZATION.md` | Tier-2 HMAC, RBAC, Cloudflare & tunnel boundaries | `01`, `02`, `04`, `10` |
| `10_MOBILE_CONTROL_API.md` | 14 real mobile/web actions, REST/SSE contracts, UX gates | `03`, `08`, `09` |
| `11_FAILURE_AND_RESOURCE_POLICY.md` | Failure reactions, thermal/RAM/disk/timeout policies | `01`, `03`, `05`, `06`, `07` |
| `12_IMPLEMENTATION_AND_TEST_PLAN.md` | Migration plan, conflict remediation, test matrix, sign-off | `00`–`11` |
