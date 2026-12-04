# 01 — System Requirements, Governance Locks & Resource Policy Bounds

- **Document ID:** `ZYRQUEN-CT-01`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Parent Document:** `00_MASTER_ARCHITECTURE.md`

---

## 1. Functional Requirements

### 1.1 Control Plane (`apps/api`, `apps/core/workflow`)
- **FR-CP-01:** Compile every training request into an immutable `TrainingPlan` with a canonical `plan_sha256` before approval or queueing (`02_TRAINING_PLAN_SCHEMA.md`).
- **FR-CP-02:** Persist job queue state, worker registrations, leases, monotonic fencing tokens, commands, checkpoint metadata, and evidence in transactional relational storage (SQLite WAL in dev / PostgreSQL via Alembic in prod).
- **FR-CP-03:** Enforce **Tier-2 single-use HMAC-SHA256 authorization** prior to provisioning paid Cloud GPU, starting real training, staging/promoting a model, or rolling back production (`09_SECURITY_AND_AUTHORIZATION.md`).
- **FR-CP-04:** Never execute training or heavy evaluation inside the API HTTP server process (`apps/api/training_jobs.py` ThreadPoolExecutor is retired in target architecture).
- **FR-CP-05:** Expose real-time state, telemetry, logs, checkpoints, evaluation results, recovery events, and promotion controls via authenticated Mobile Control APIs (`10_MOBILE_CONTROL_API.md`).

### 1.2 Execution Plane (`GpuProvider` + `GpuWorkerDaemon`)
- **FR-EP-01:** Provision Cloud GPU compute strictly through `GpuProvider` adapters (`05_GPU_PROVIDER_INTERFACE.md`) subject to budget caps and Tier-2 authorization.
- **FR-EP-02:** Run mandatory GPU & CUDA parity preflight (`gpu_probe.py` + `verify_cuda_backend.py`) before claiming or executing any training lease.
- **FR-EP-03:** Communicate outbound-only to the Control Plane over HTTPS/WSS (`04_WORKER_PROTOCOL.md`) with **30-second heartbeats** and **90-second worker-lost detection**.
- **FR-EP-04:** Report **only authentic GPU telemetry** (`nvidia-smi` / NVML utilization, VRAM used/total, GPU temperature, power draw). Simulated or fabricated telemetry is strictly forbidden.
- **FR-EP-05:** Support live control commands (`PAUSE`, `RESUME`, `STOP`, `CHECKPOINT_NOW`, `ABORT`) between steps without corrupting model or optimizer state.

### 1.3 Native Model Training & Coding Evaluation
- **FR-MT-01:** Train `ZyrquenModel` / `NativeTransformerLMV2` strictly from random initialization or verified read-only native checkpoints (e.g., an immutable read-only copy of `/checkpoints/phase6e_loop/best_6g.pt`).
- **FR-MT-02:** Support Pretraining, SFT (`zyrquen.sft.v1` with `-100` prompt masking), and Structural/Continual Coding Training (`ZyrquenV5Trainer` with syntax boundary weighting and leak-free Experience Replay).
- **FR-MT-03:** Enforce strict split isolation (`train`, `validation`, `test`, `unseen`) with SHA-256 dataset manifest verification (`apps/core/native/dataset.py`, `/data/learn_v2/manifest.json`) and zero-overlap leakage checks prior to every run.
- **FR-MT-04:** Run coding evaluation using `ASTValidator` (`python_core/v4/core/ast_validator.py`) and isolated execution `run_python_sandbox` (`python_core/tool_center/sandbox.py`, `python -I`) reporting separated `exact_match`, `syntax_accuracy`, `ast_accuracy`, `functional_accuracy`, `unseen_results`, and `regression_results`.

### 1.4 Reliability & Evidence
- **FR-RL-01:** Enforce 90-second lease TTLs and monotonic `fencing_token` checks on every state transition and checkpoint upload (`07_LEASE_AND_FENCING.md`).
- **FR-RL-02:** Write checkpoints atomically with `weights_only=True` compatibility, SHA-256 manifests/sidecars, and **maximum 10 retained checkpoints per job** (`06_CHECKPOINT_AND_RECOVERY.md`).
- **FR-RL-03:** Recover interrupted or `WORKER_LOST` jobs across healthy replacement GPU workers using the latest SHA-256 verified checkpoint and emit `RecoveryEvent` evidence.
- **FR-RL-04:** Require complete, verified `EvidenceReport` + zero regression (`ModelRegistry.compare_versions`) before any model version becomes eligible for promotion (`08_EVIDENCE_AND_VERIFICATION.md`).

---

## 2. Hard Resource Limits (Non-Negotiable Governance Locks)

Every layer (`TrainingPlan` validator, `apps/api/training_schemas.py`, `WorkflowResourceGuard`, `TrainingRuntimeGuard`, and Worker `ResourceMonitor`) **MUST** enforce these exact limits:

| Resource Dimension | Hard Limit | Enforcement Point | Violation Action |
|---|---|---|---|
| **Model Parameters** | `<= 5,000,000` (5M) | `TrainingPlan` preflight + `ZyrquenConfig.validate_parameter_budget` | Reject / `BLOCKED_RESOURCE_LIMIT` |
| **Sequence Length (`max_seq_len` / `block_size`)** | `<= 256` tokens | `TrainingPlan` + `TrainConfig` + SFT collation | Reject / `BLOCKED_RESOURCE_LIMIT` |
| **Batch Size** | `<= 4` | `TrainingPlan` + `TrainConfig` | Reject / `BLOCKED_RESOURCE_LIMIT` |
| **Steps per Experiment** | `<= 500` steps | `TrainingPlan` + `TrainingRuntimeGuard` + training loop | Hard stop at step 500; reject `> 500` |
| **CPU Threads** | `<= 2` threads | `enforce_cpu_thread_cap(2)` (`OMP/MKL/OPENBLAS/torch.set_num_threads`) | Cap pre-start; abort if violated |
| **RAM Soft Limit** | `3.0 GB` (3,072 MB) | Worker `RamMonitor` pre-step & periodic check | Emit `RAM_SOFT_EXCEEDED` warning + audit |
| **RAM Hard Limit** | `3.5 GB` (3,584 MB) | Worker `RamMonitor` pre-step & pre-checkpoint | Immediate safe halt (`BLOCKED_RESOURCE_LIMIT` / `FAILED`) |
| **Disk Reserve** | `>= 2.0 GB` free | `check_disk_reserve` pre-run & pre-checkpoint | Refuse start / pause (`BLOCKED_RESOURCE_LIMIT`) |
| **New Disk Usage** | `<= 1.0 GB` per run | Worker disk delta monitor | Refuse new writes; prune oldest unlocked temp |
| **Maximum Checkpoints** | `10` checkpoints | `CheckpointManager(keep_last=10)` | Rotate oldest **non-frozen** job checkpoint > 10 |
| **Experiment Timeout** | `1200s` (20 minutes) | Subprocess watchdog + `TrainingRuntimeGuard` | Save emergency checkpoint if finite, halt experiment |
| **Training Loop Timeout** | `3600s` (60 minutes) | Orchestrator & Worker loop timer | Save checkpoint, release lease, terminate cleanly |

---

## 3. Governance Prohibitions (Absolute Locks)

1. **NO CPU Fallback When GPU Required:** Whenever a job targets Cloud GPU (`execution_target="cloud_gpu"`), missing NVIDIA GPU, missing CUDA `torch`, or failed `verify_cuda_backend` **MUST** transition the job to **`BLOCKED_GPU_UNAVAILABLE`**. Never silently fall back to `"cpu"`.
2. **NO Mock, Stub, or Hardcoded `PASS`:** Missing telemetry, missing checkpoints, unexecuted evaluations, or unreachable workers **MUST** report `NOT_RUN`, `UNAVAILABLE`, or `BLOCKED_*`—never synthetic scores or dummy success.
3. **NO External Pretrained Weights:** Models must initialize natively or inherit a verified local native checkpoint. Loading external weights from Hugging Face Hub, PyTorch Hub, or third-party checkpoints is forbidden.
4. **NO External AI APIs in Model / Reasoning Path:** OpenAI, Anthropic, Google Gemini/GenAI, Hugging Face Inference, Qwen, or any external LLM endpoint must never serve as ZYRQUEN's inference, coding generation, or reasoning engine (`PROHIBITED_PYTHON_LLM_MODULES` + egress policy).
5. **NO Hugging Face / Qwen Model Paths:** `transformers`, `huggingface_hub`, `Qwen/*`, `safetensors` external downloads are strictly prohibited.
6. **NO Mutation of Preserved Checkpoints & Datasets:** `/checkpoints/phase6e_loop/best_6g.pt`, `/checkpoints/phase6e_loop/best_loop.pt`, `/data/learn_v2/*`, `/data/learn_hard_v4/*`, and `FROZEN_BASELINE_NAMES` (`v7`, `v8`, `v9`) are strictly **immutable / read-only**.
7. **NO Arbitrary Governance Override:** Governance thresholds, Tier-2 HMAC checks, and audit triggers cannot be disabled by CLI flags (`--approve-as-admin` remains permanently banned) or unauthenticated routes.
8. **NO Unapproved Push / Merge / Deploy / Training:** Git mutations, production deployments, paid GPU provisioning, and real training require explicit separate authorization.
9. **NO Real Training Without Tier-2 Single-Use HMAC:** Every real training run and promotion requires an unconsumed, non-expired, scope-matched HMAC-SHA256 approval record.

---

## 4. Resolved Codebase Conflicts (Baseline Alignment)

The following existing codebase discrepancies were identified during Phase A/B and are explicitly resolved in this specification suite:

| Verified Codebase Location | Existing Discrepancy | Canonical Resolution in This Design |
|---|---|---|
| `apps/core/workflow/resource_guard.py` (`MAX_CPU_TRAINING_STEPS=1000`, `MAX_EXPERIMENT_TIMEOUT_SECONDS=3600`, `MAX_LOOP_TIMEOUT_SECONDS=14400`) | Exceeds ZYRQUEN locked limits (`500`, `1200s`, `3600s`) | Canonical limits locked to **`500` steps / `1200s` exp / `3600s` loop** across all layers |
| `apps/api/training_schemas.py` (`max_steps: le=1_000`) | Allows `> 500` steps per experiment | Schema validation locked to **`le=500`** |
| `apps/core/workflow/autonomous_training_loop.py` (`MAX_STEPS=1000`, `LOOP_TIMEOUT=14400`) | Inherits oversized limits from `resource_guard.py` | Inherits canonical `500` / `3600s` limits |
| `apps/core/native/checkpoint.py` & `apps/core/training_infrastructure/recovery/checkpoint_recovery.py` (`keep_last=3`) | Retains only 3 checkpoints instead of 10 | Canonical retention set to **`keep_last=10`** (`max_checkpoints = 10`) |
| `apps/core/training_infrastructure/gpu/resource_manager.py:47-48` (`return "cpu"`) | Silently falls back to CPU when GPU missing | Replaced by fail-closed `GpuUnavailableError` → **`BLOCKED_GPU_UNAVAILABLE`** |
| `apps/core/native/train/__init__.py:214,418` (`PermissionError` on `cuda`) & `orchestrator.py:280,317` / `groups.py:801` / `coding.py` (`device="cpu"`) | Hardcodes CPU and blocks CUDA unconditionally | Gate moved to Control Plane Tier-2 HMAC + `TrainingPlan`; Worker runs CUDA only after valid token & preflight |
| `apps/api/routers/training.py:71-76` (`_reconcile_run` marks runs `failed`) | Destroys interrupted runs instead of recovering | Replaced by `RecoveryCoordinator` + `LeaseManager` cross-worker resume |
