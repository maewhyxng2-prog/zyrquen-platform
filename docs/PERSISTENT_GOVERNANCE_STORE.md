# Persistent Session, Approval, Grant and Audit Store

Set `DATABASE_URL` to PostgreSQL. Optionally set `DATABASE_SSL=require` for TLS with certificate verification. The server initializes tables, indexes, state constraints and mutation guards idempotently at startup; the database role needs schema/function/trigger privileges during initial setup.

- Authenticated users can create persistent ACTIVE sessions.
- Session owners create execution intents bound to a registered task profile, exact workspace, command/cwd fingerprints and a signed Worker source-snapshot digest.
- Admin-only decisions are stored against the exact pending intent. The approval record retains the same source digest and profile.
- Only an actual Admin `APPROVED` decision sets `approved:true`; execution remains disallowed until the owner consumes a one-time grant.
- PostgreSQL atomically consumes each intent once, creates a unique grant JTI, and appends the grant-issued audit event.
- Worker results are persisted as COMPLETED, FAILED or UNCERTAIN. Uncertain dispatches are never automatically retried.
- Audit records retain their hash payload, verify the chain and persisted columns, and reject UPDATE/DELETE. Approval rows are append-only. Intent and grant rows have database-enforced one-way state transitions.
- Users can read approval history for their own sessions; verified Admins can read any session.

A PostgreSQL 16 service is started in CI and the opt-in integration test exercises session creation, exact intent binding, Admin approval, grant consumption, replay rejection, result recording and audit-chain verification. Production still requires a separately managed PostgreSQL service, least-privilege role, backups/PITR and restricted database-owner access.

The control plane dispatches only fixed registered profiles to the separate Worker, and only when authenticated Worker health confirms the hardened runtime, digest-pinned executor image and all resource controls. No Worker or production database is provisioned by this repository.
