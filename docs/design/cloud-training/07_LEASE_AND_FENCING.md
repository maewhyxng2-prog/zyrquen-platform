# 07 — Distributed Lease & Monotonic Fencing Design

- **Document ID:** `ZYRQUEN-CT-07`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Depends On:** `03_JOB_STATE_MACHINE.md`, `04_WORKER_PROTOCOL.md`, `06_CHECKPOINT_AND_RECOVERY.md`

---

## 1. Threat Model: Split-Brain & Zombie Workers

In distributed Cloud GPU execution, network partitions or transient provider stalls can cause **Worker A** to pause and resume after Control Plane has already declared it lost and leased the job to **Worker B**. Without strict lease and monotonic fencing enforcement:
- Worker A could overwrite checkpoints uploaded by Worker B.
- Worker A could emit stale step telemetry or falsely transition the job to `COMPLETED` / `FAILED`.

---

## 2. Lease Contract

Every active job lease in `job_leases` guarantees **single-writer exclusivity** across the cluster:

| Field | Type / Rule | Description |
|---|---|---|
| `lease_id` | `UUID` | Unique identifier for one worker ownership session |
| `job_id` | `UUID` (Partial Unique Index where `status='ACTIVE'`) | Enforces at most 1 active lease per job in the database |
| `worker_id` | `String(128)` | Registered GPU worker holding the lease |
| `fencing_token` | `BigInteger` (Strictly Monotonic) | Incremented atomically per lease grant/recovery on `cloud_training_jobs.current_fencing_token` |
| `heartbeat_interval_s` | `30` (Constant) | Expected worker renewal cadence |
| `ttl_s` | `90` (Constant) | `WORKER_LOST` threshold (`3 × 30s`) |
| `acquired_at` | `DateTime(tz)` | Lease issue timestamp |
| `last_heartbeat_at` | `DateTime(tz)` | Updated on every valid renewal |
| `expires_at` | `DateTime(tz)` | `last_heartbeat_at + 90s` |
| `status` | `ACTIVE \| RELEASED \| EXPIRED \| REVOKED` | Lease lifecycle status |

---

## 3. Atomic Lease Acquisition & Renewal SQL Contract

### 3.1 Claim / Acquire Lease
Executed inside a single serializable / row-locked (`SELECT ... FOR UPDATE`) DB transaction:
1. Verify `job.status IN ('APPROVED', 'RECOVERING')` and no `ACTIVE` lease exists.
2. Increment `job.current_fencing_token = job.current_fencing_token + 1`.
3. Insert `job_leases` with `status='ACTIVE'`, `fencing_token = job.current_fencing_token`, `expires_at = NOW() + 90s`.
4. Transition `job.status -> 'LEASED'` and append immutable `workflow_audit_logs` entry.

### 3.2 Heartbeat Renewal (Every 30 Seconds)
1. Worker sends `(worker_id, lease_id, fencing_token)`.
2. Control Plane performs conditional atomic update:
   ```sql
   UPDATE job_leases
   SET last_heartbeat_at = :now,
       expires_at = :now_plus_90s
   WHERE lease_id = :lease_id
     AND worker_id = :worker_id
     AND fencing_token = :fencing_token
     AND status = 'ACTIVE'
     AND expires_at > :now;
   ```
3. If `rowcount == 0`: return `409 Conflict (LEASE_REVOKED_OR_STALE_TOKEN)`. Worker **MUST** immediately terminate its local training subprocess and release GPU resources.

---

## 4. Storage & State Fencing Enforcement

Every mutation endpoint and storage commit validates `fencing_token == cloud_training_jobs.current_fencing_token`:
- **Telemetry Ingestion (`POST /telemetry`)**: Rejects stale tokens (`409`); prevents zombie telemetry from polluting live charts.
- **Checkpoint Upload & Commit (`POST /checkpoints/commit`)**: Storage paths are namespaced by `(job_id, fencing_token, step)` during staging, and final manifest pointer update runs an atomic CAS check (`fencing_token == current_fencing_token`). Even if a zombie worker finishes writing a temp blob, it can **never** update `latest_verified_checkpoint` or overwrite another worker's checkpoint.
- **Terminal Completion (`POST /complete`)**: Rejected unless `(lease_id, fencing_token)` is currently `ACTIVE`.

---

## 5. Lease Expiry & Watchdog Behavior

- A dedicated background loop on the Control Plane runs every `15s` under a single DB scheduler lock.
- Any `ACTIVE` lease with `expires_at <= NOW()`:
  1. Marked `status = 'EXPIRED'`, `revoked_reason = 'WORKER_LOST_90S_TIMEOUT'`.
  2. Triggers `CrossWorkerRecoveryCoordinator` (`06_CHECKPOINT_AND_RECOVERY.md`) to bump `fencing_token`, transition job to `RECOVERING`, and terminate the unresponsive cloud machine (`GpuProvider.terminate`) to stop billing.
