# 04 — Outbound-Only GPU Worker Protocol

- **Document ID:** `ZYRQUEN-CT-04`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Depends On:** `03_JOB_STATE_MACHINE.md`
- **Used By:** `05_GPU_PROVIDER_INTERFACE.md`, `07_LEASE_AND_FENCING.md`, `09_SECURITY_AND_AUTHORIZATION.md`, `11_FAILURE_AND_RESOURCE_POLICY.md`

---

## 1. Communication Topology

Cloud GPU Workers frequently operate behind provider NATs, firewalls, or ephemeral containers (RunPod, Vast, Colab/Cloud instances). Therefore:
- **Zero Inbound Ports on GPU Worker:** The GPU Worker MUST NOT expose SSH, public HTTP APIs, or open ports to the internet.
- **Outbound-Only HTTPS + WSS Tunnel:** The worker initiates all connections outbound to the Control Plane (`ZYRQUEN_CONTROL_PLANE_URL`, HTTPS/TLS 1.3) authenticating with a scoped short-lived Worker Token + Worker ID (`09_SECURITY_AND_AUTHORIZATION.md`).

---

## 2. Worker Lifecycle & Endpoints

| Step | Worker → Control Plane Request | Purpose & Validation |
|---|---|---|
| **1. Register** | `POST /v1/workers/register` | Submits `worker_id`, `provider`, `instance_id`, GPU inventory (`nvidia-smi` output), CUDA/PyTorch versions, RAM, free disk. Fails closed if `cuda_available == false` or `torch` missing. |
| **2. Claim Lease** | `POST /v1/workers/{worker_id}/claim` | Requests next `APPROVED` / `RECOVERING` job matching `min_vram_mb`. Control Plane issues `lease_id`, `fencing_token`, `lease_ttl_s=90`, signed `TrainingPlan`, and checkpoint sync manifest. |
| **3. Preflight Ack** | `POST /v1/workers/{worker_id}/leases/{lease_id}/ready` | Worker verifies `plan_sha256`, runs `verify_cuda_backend.py`, verifies disk `>= 2GB` & RAM headroom, and transitions job `LEASED -> RUNNING`. |
| **4. Heartbeat (30s)** | `POST /v1/workers/{worker_id}/heartbeat` | Sent every **`30 seconds`**. Renews lease (`+90s` window) **only if** `fencing_token` matches current DB token. Returns pending operator commands (`PAUSE`, `RESUME`, `STOP`, `CHECKPOINT_NOW`, `ABORT`). |
| **5. Telemetry Batch** | `POST /v1/training/jobs/{job_id}/telemetry` | Sends real step metrics (`step`, `train_loss`, `val_loss`, `lr`, `perplexity`, `is_finite`) + real GPU metrics (`gpu_util_pct`, `vram_used_mb`, `vram_total_mb`, `gpu_temp_c`, `power_w`) + `ram_rss_mb`, `disk_free_mb`, `cpu_threads`. |
| **6. Log Stream** | `POST /v1/training/jobs/{job_id}/logs` (or WSS) | Sends structured redacted log lines with monotonic `seq_no` and `fencing_token`. |
| **7. Checkpoint Commit** | `POST /v1/training/jobs/{job_id}/checkpoints/commit` | Commits uploaded checkpoint metadata (`step`, `checkpoint_sha256`, `manifest_sha256`, `storage_uri`, `size_bytes`, `fencing_token`). Control Plane rejects stale tokens. |
| **8. Terminal Report** | `POST /v1/training/jobs/{job_id}/complete` | Reports `COMPLETED`, `FAILED`, or `ABORTED` with final SHA-256 `EvidenceReport` bundle. |

---

## 3. Timing & Lost-Worker Contract

- **Heartbeat Interval:** `30 seconds` (hard constant `HEARTBEAT_INTERVAL_SEC = 30`).
- **Lease TTL / Worker Lost Threshold:** `90 seconds` (hard constant `WORKER_LOST_THRESHOLD_SEC = 90`, i.e., 3 missed heartbeats).
- **Control Plane Watchdog:** Runs every `15 seconds` inside the Control Plane scheduler:
  - If `now_utc - last_heartbeat_at > 90s` for a job in `LEASED`, `RUNNING`, or `CHECKPOINTING`:
    1. Immediately mark worker `LOST` and revoke its lease.
    2. Increment `fencing_token = fencing_token + 1` atomically in DB.
    3. Transition job to `RECOVERING` and trigger `CrossWorkerRecoveryCoordinator` (`06_CHECKPOINT_AND_RECOVERY.md`).
    4. Any delayed packets from the dead worker carrying the old `fencing_token` receive `409 STALE_FENCING_TOKEN` and are dropped cleanly.

---

## 4. Command Delivery & Execution Semantics

When an operator triggers `PAUSE`, `RESUME`, `STOP`, `CHECKPOINT_NOW`, or `ABORT` via the Mobile Control API:
1. Control Plane inserts an ordered row into `worker_commands` (`command_id`, `job_id`, `command`, `issued_at`, `status='PENDING'`).
2. Worker receives pending commands via the 30s heartbeat response **and** via the persistent WSS control channel (sub-second delivery when connected).
3. Training loop checks an in-process atomic control flag (`IPC pipe / shared mmap file`) **at every step boundary** (and inside `CheckpointManager` hooks):
   - **`CHECKPOINT_NOW`**: Completes current step gradient update, runs atomic checkpoint + SHA-256 + remote upload, acks `EXECUTED`, continues training.
   - **`PAUSE`**: Completes current step, runs atomic checkpoint + SHA-256 + remote upload, transitions to `PAUSED`, acks `EXECUTED`, awaits `RESUME` or `STOP`.
   - **`RESUME`**: Verifies latest checkpoint SHA-256 (if reloaded) + GPU health, transitions `PAUSED -> RUNNING`, acks `EXECUTED`.
   - **`STOP`**: Completes current step, writes final safe checkpoint (if state is finite), cleans temp files, releases GPU, transitions to `ABORTED`, acks `EXECUTED`.
   - **`ABORT`**: Immediately terminates training subprocess (`SIGTERM` -> `SIGKILL` after 5s), preserves last valid checkpoint (never partial writes), releases GPU, transitions to `ABORTED`.

---

## 5. Telemetry Authenticity Rule

- Worker telemetry payloads MUST be tagged `"source": "nvml_or_nvidia_smi"` with device UUID and timestamp.
- If `nvidia-smi` / NVML fails during `RUNNING` for `>= 3` consecutive polls, the worker MUST report `gpu_telemetry_status = "UNAVAILABLE"` and halt/block safely rather than sending cached or placeholder numbers.
