# 10 — Mobile-First Control API & Dashboard Specification

- **Document ID:** `ZYRQUEN-CT-10`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Target Clients:** `apps/web/` (Mobile-First Responsive Console) & `android/app/src/main/java/com/zyrquen/realitycheck/` (`com.zyrquen.realitycheck`)
- **Depends On:** `03_JOB_STATE_MACHINE.md`, `08_EVIDENCE_AND_VERIFICATION.md`, `09_SECURITY_AND_AUTHORIZATION.md`

---

## 1. Zero-Simulation Mobile UI Contract

1. **No Fake Controls:** Every interactive control reads `allowed_commands[]` and capability flags directly from the backend. If the GPU is unavailable (`BLOCKED_GPU_UNAVAILABLE`) or Tier-2 HMAC is missing (`BLOCKED_APPROVAL_REQUIRED`), action buttons render as **disabled** with the exact server-provided `blocked_reason`.
2. **No Synthetic Telemetry:** When no GPU worker is leased, GPU Utilization, VRAM, and Temperature display **`UNAVAILABLE`** (never `0%` placeholder dressed as live health).
3. **TLS 1.3 & Encrypted Storage:** Android client enforces `ApiFactory.tls13OnlyConnectionSpec()` and `EncryptedSharedPreferences` (`AES256_GCM`).

---

## 2. Backend Endpoints Mapped to All 14 Required Mobile Controls

| # | Mobile Action / View | HTTP Method & Path | Request / Response Contract (Key Fields) |
|---|---|---|---|
| **1** | **Start Training** | `POST /v1/training/jobs` | Req: `{ plan_input, approval_id }` -> Creates `TrainingPlan`, verifies Tier-2 HMAC, dispatches GPU provisioner. Returns `job_id`, `status`, `plan_sha256`, `blocked_reason?` |
| **2** | **Stop Training** | `POST /v1/training/jobs/{job_id}/commands` | Req: `{ "command": "STOP", "idempotency_key": "uuid" }` -> Enqueues graceful stop + checkpoint + GPU release |
| **3** | **Pause Training** | `POST /v1/training/jobs/{job_id}/commands` | Req: `{ "command": "PAUSE", "idempotency_key": "uuid" }` -> Pauses at step boundary with verified checkpoint |
| **4** | **Resume Training** | `POST /v1/training/jobs/{job_id}/commands` | Req: `{ "command": "RESUME", "approval_id"?: "uuid", "idempotency_key": "uuid" }` -> Requires Tier-2 token if GPU re-provisioning is needed |
| **5** | **Checkpoint Now** | `POST /v1/training/jobs/{job_id}/commands` | Req: `{ "command": "CHECKPOINT_NOW", "idempotency_key": "uuid" }` -> Forces atomic checkpoint + SHA-256 sync |
| **6** | **Monitor GPU** | `GET /v1/gpus` & `GET /v1/training/jobs/{job_id}/telemetry/stream` | SSE/REST returning `worker_id`, `provider`, `gpu_model`, `gpu_utilization_pct`, `source` (`"nvml_or_nvidia_smi"` or `"UNAVAILABLE"`) |
| **7** | **Monitor VRAM** | `GET /v1/training/jobs/{job_id}/telemetry/stream` | `vram_used_mb`, `vram_total_mb`, `vram_pct` |
| **8** | **Monitor Temperature** | `GET /v1/training/jobs/{job_id}/telemetry/stream` | `gpu_temp_c`, `thermal_threshold_c`, `overheat_alert: bool` |
| **9** | **View Training Steps** | `GET /v1/training/jobs/{job_id}` | `status`, `blocked_reason`, `current_step`, `max_steps (<=500)`, `fencing_token`, `lease_expires_at`, `allowed_commands[]` |
| **10** | **View Loss** | `GET /v1/training/jobs/{job_id}/telemetry?limit=200` | Array of `{ step, train_loss, val_loss, lr, perplexity, is_finite, recorded_at }` |
| **11** | **View Training Logs** | `GET /v1/training/jobs/{job_id}/logs?cursor={seq}` | Redacted worker & training log stream + SSE tailing |
| **12** | **View Checkpoint History** | `GET /v1/training/jobs/{job_id}/checkpoints` | Up to 10 job checkpoints `{ step, checkpoint_sha256, manifest_sha256, val_loss, verified, created_at }` + protected `best_6g.pt` status |
| **13** | **View Evaluation Results** | `GET /v1/evaluation/runs?job_id={job_id}` | Unified `EvidenceReport` (`exact_match`, `syntax_accuracy`, `ast_accuracy`, `functional_accuracy`, `unseen_results`, `regression_results`) |
| **14a** | **View Recovery Status** | `GET /v1/training/jobs/{job_id}/recovery` | `recovery_count`, `active_lease`, `fencing_token`, `events[]` (`RecoveryEvent` list) |
| **14b** | **Approve / Reject Promotion** | `POST /v1/workflows/approvals/{id}/decision` + `POST /v1/models/registry/{version}/promote` | Admin-only Tier-2 decision (`approve: true\|false`, `reason`) & gated promotion (rejects if `zero_regression != true` or `eval_passed != true`) |

---

## 3. Mobile-First Layout Architecture (360px+ Portrait Priority)

Both `apps/web` (`/training`) and Android `MainActivity` follow a 4-tab thumb-friendly architecture:
1. **Monitor Tab (Live Telemetry & Controls)**:
   - Top Status Banner (`RUNNING` / `PAUSED` / `BLOCKED_GPU_UNAVAILABLE` with exact cause).
   - 2×2 Compact Telemetry Cards: `Step (x/500)`, `Loss (train/val)`, `GPU / VRAM`, `GPU Temp (°C)`.
   - Sticky Action Bar: `Start`, `Pause / Resume`, `Checkpoint Now`, `Stop` (bound strictly to `allowed_commands[]`).
2. **Logs & Steps Tab**:
   - Live Loss Curve + Scrollable Monospace Log Viewer with cursor auto-tail and copy/export.
3. **Checkpoints & Recovery Tab**:
   - Checkpoint History list (`<= 10` items with copyable SHA-256) + Cross-Worker Recovery Timeline (`fencing_token`, `lease_expires_at`).
4. **Eval, Approvals & Promote Tab**:
   - Coding Accuracy Cards (`Exact Match`, `Syntax`, `AST`, `Functional`, `Unseen`, `Regression Delta`).
   - Pending Tier-2 Approvals & **Approve / Reject Promotion** Action Cards (Admin only, showing `plan_sha256`, `report_sha256`, and budget summary before signing).
