# Terminal Runtime Security Gate

## Decision

**NO-GO for command execution. GO for the fail-closed control-plane foundation only.**

## Trust boundaries

1. Browser UI is an untrusted request source; frontend command classification and approval display are advisory.
2. Express control plane validates request shape, applies basic per-process throttling and response security headers. OIDC/JWKS bearer-token verification is implemented when configured; missing or invalid configuration fails closed.
3. Admin authority is enforced through a configured OIDC role claim. Admin decisions are persisted only against an owner-created execution intent whose workspace and command fingerprint match.
4. The isolated worker is a separate Python service under `worker/`; the Express web process starts no shell or child process. The worker must be deployed on a dedicated VM before runtime isolation can be considered live.

## Threats and remaining controls

| Threat | Current control | Remaining requirement |
|---|---|---|
| Command injection | Only fixed registered profiles; worker invokes fixed argv with `shell:false`; no raw shell API | Verify the deployed executor image and profile policy |
| Approval forgery | OIDC Admin role; durable decision bound to owner intent and source snapshot; signed short-lived grant | Deploy and verify the control-plane/worker shared secret |
| Cross-user access | Session ownership enforced for intent creation; approval listing filters by owner or Admin | Add broader resource authorization tests |
| Replay/token reuse | PostgreSQL consumes each intent once; Worker consumes JTI and execution ID in persistent SQLite | Verify replay database persistence and backup/restore on the worker host |
| Resource exhaustion | Bounded request bodies; Docker CPU/memory/PID caps, no-network, bounded tmpfs and storage option in worker code | Verify gVisor and host disk quotas on the deployed worker |
| Path traversal/symlinks | Worker resolves workspace under a fixed root, filters escaping symlinks, and snapshots a bounded archive | Verify workspace mount permissions on the dedicated host |
| Secret leakage | `.env*`, private keys and package-manager credentials excluded from snapshots; raw stdout/stderr not returned | Add deployment-specific secret inventory and retention review |
| Worker escape/network pivot | gVisor runtime required; execution container has `network_mode=none`, read-only rootfs and dropped capabilities | Verify runtime and network isolation on the actual worker host |

## Explicit non-claims

- CPU, RAM, PID, filesystem and network controls exist in the worker code, but are **not verified on a deployed worker host** in this environment.
- No live Worker or production PostgreSQL endpoint has been configured here; health remains fail-closed until both are reachable and verified.
- Streaming and cancellation are not implemented.
- In-memory request throttling is per process, not a distributed security boundary.
- OIDC authentication and Admin approval are implemented in code but still require production provider configuration.

## Required tests before execution can be enabled

- Reject missing/invalid identity and cross-user session access.
- Reject approval spoofing, expired/replayed grants, and command/argument hash mismatch.
- Reject path traversal, symlink escape, oversized requests/output, and disallowed executables.
- Verify timeout, CPU, memory, disk, PID, network egress, and cancellation from worker host.
- Verify audit records contain actor, decision, request hash, execution ID, timestamps, and final state without secrets.

## Execution intent lifecycle

- The authenticated session owner submits `POST /api/terminal/intents` with a session ID, execution UUID, workspace project ID, command and working directory.
- The API stores only SHA-256 fingerprints of the command/workspace tuple and working directory; it does not persist the raw command.
- The intent is bound to the active session owner and exact workspace. A different user, workspace, command fingerprint, missing intent, or reused execution ID is rejected.
- An authenticated Admin may decide only the matching pending intent. The decision and audit event are committed in one PostgreSQL transaction.
- An `APPROVED` decision is governance evidence only. The approval API reports `approved:true` only after an authenticated Admin actually approves; `executionAllowed:false` remains until the owner consumes the one-time grant through the Worker.
- Audit verification checks the previous-hash links, payload hashes for new-format records, and the stored audit head. Legacy records without retained payloads are reported as `PARTIAL`, not fully verified.
- PostgreSQL triggers reject UPDATE/DELETE against approval and audit rows. The database owner/superuser remains a higher trust boundary; production must use a restricted application role and separately protect backups.

## Real PostgreSQL integration test

Run the opt-in integration test only against a dedicated test database:

```sh
ZYRQUEN_RUN_PERSISTENCE_INTEGRATION=true DATABASE_URL='postgresql://...' npm test
```

The test creates uniquely named session/intent/approval/grant records and checks replay rejection, one-time result recording and audit-chain verification. CI starts an ephemeral PostgreSQL 16 service and runs this test with the opt-in environment. This verifies the code against real PostgreSQL in CI, not a production database.

## Isolated worker implementation status

A separate Python worker service now exists under `worker/`. It accepts only fixed task profiles (no arbitrary shell/argv), requires a short-lived HMAC grant signed by the control plane, binds the grant to the exact workspace archive SHA-256, and consumes grant JTI plus execution ID in a persistent SQLite replay ledger. Its container profile specifies gVisor, no network, read-only rootfs, non-root UID, dropped capabilities, no-new-privileges, CPU/memory/PID limits, bounded tmpfs and a Docker storage quota.

The worker reports READY only when Docker, the configured hardened runtime, a digest-pinned executor image, service/grant secrets, and operator-verified host disk quota are present. The control plane only probes authenticated worker health; it does **not** yet issue grants, fetch trusted workspace snapshots, or dispatch executions. Therefore the public execution API remains disabled. Python policy tests validate request/grant rules but do not prove a live Docker/gVisor host.

## End-to-end approval-gated dispatch path

1. Session owner submits an intent. The API accepts only a registered profile mapped from an exact command string and requires the canonical `/workspace` working directory.
2. The control plane obtains a signed SHA-256 source snapshot from the Worker. The intent stores this digest, task profile, command fingerprint, and working directory fingerprint.
3. An authenticated Admin decides the exact pending intent. The approval row copies the immutable source digest and profile; the Admin response exposes both.
4. The session owner may request execution. The control plane re-fetches the signed source snapshot and requires an exact match with the approved digest.
5. PostgreSQL atomically consumes the intent, checks the APPROVED decision and owner, inserts a unique grant JTI, and appends an audit event. Intent state transitions are constrained to PENDING → DECIDED → CONSUMED.
6. The control plane signs a two-minute HMAC grant bound to the approval ID, Admin subject, execution ID, workspace, registered profile, source digest, issuer, audience, and expiry.
7. The Worker verifies the signature and all grant claims, then atomically consumes the JTI and execution ID in its persistent replay ledger before starting a fresh isolated container.
8. The control plane persists the worker result or marks the grant UNCERTAIN. Uncertain dispatches are never automatically retried.

The PostgreSQL integration test is opt-in and exercises the persistent approval/grant transaction. The Worker policy tests exercise signature, snapshot and replay validation. The PostgreSQL CI test is live against PostgreSQL 16. Neither it nor the worker policy tests substitutes for a deployed Docker/gVisor Worker and verified host disk quotas.
