# Terminal Runtime Security Gate

## Decision

**NO-GO for command execution. GO for the fail-closed control-plane foundation only.**

## Trust boundaries

1. Browser UI is an untrusted request source; frontend command classification and approval display are advisory.
2. Express control plane validates request shape, applies basic per-process throttling and response security headers. It currently has no authenticated user identity and cannot grant execution.
3. Admin authority is not integrated. A chat message, browser state, or client-supplied `approved` flag is never an Admin decision.
4. Isolated worker is not integrated. This application starts no shell or child process.

## Threats and remaining controls

| Threat | Current control | Remaining requirement |
|---|---|---|
| Command injection | No command execution implementation | Worker must use structured argv and `shell:false` |
| Approval forgery | All execution blocked; API reports `approved:false` | Authenticated Admin decision and signed single-use grant |
| Cross-user access | Session API disabled | Identity binding and per-resource authorization |
| Replay/token reuse | No execution token issued | Short TTL, one-time JTI, atomic consume |
| Resource exhaustion | 32 KiB JSON limit and per-process request throttle | Shared rate limit and worker-enforced quotas |
| Path traversal/symlinks | API has no host filesystem access | Canonical path resolution inside per-job workspace |
| Secret leakage | No command execution or command logging | Redaction and secret-free audit design |
| Worker escape/network pivot | No worker exists | Dedicated VM/container boundary and egress policy |

## Explicit non-claims

- CPU, RAM, and disk limits are **not enforced**.
- No process isolation, shell execution, streaming, or cancellation is available.
- In-memory rate limiting is per process, not a distributed security boundary.
- Authentication and Admin approval are not implemented.

## Required tests before execution can be enabled

- Reject missing/invalid identity and cross-user session access.
- Reject approval spoofing, expired/replayed grants, and command/argument hash mismatch.
- Reject path traversal, symlink escape, oversized requests/output, and disallowed executables.
- Verify timeout, CPU, memory, disk, PID, network egress, and cancellation from worker host.
- Verify audit records contain actor, decision, request hash, execution ID, timestamps, and final state without secrets.
