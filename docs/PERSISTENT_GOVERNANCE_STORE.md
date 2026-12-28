# Persistent Session, Approval, Grant and Audit Store

Set `DATABASE_URL` to PostgreSQL for runtime queries. Set `DATABASE_MIGRATION_URL` to a separate schema-owner connection for idempotent table/index/constraint/trigger setup; if omitted, migrations use `DATABASE_URL`, which then needs DDL privileges. Optionally set `DATABASE_SSL=require` for TLS with certificate verification.

- Authenticated users can create persistent ACTIVE sessions.
- Session owners create execution intents bound to a registered task profile, exact workspace, command/cwd fingerprints and a signed Worker source-snapshot digest.
- Admin-only decisions are stored against the exact pending intent. The approval record retains the same source digest and profile.
- Only an actual Admin `APPROVED` decision sets `approved:true`; execution remains disallowed until the owner consumes a one-time grant.
- PostgreSQL atomically consumes each intent once, creates a unique grant JTI, and appends the grant-issued audit event.
- Worker results are persisted as COMPLETED, FAILED or UNCERTAIN. Uncertain dispatches are never automatically retried.
- Audit records retain their hash payload, verify the chain and persisted columns, and reject UPDATE/DELETE. This detects in-place tampering but cannot detect a full database rollback/rewrite of both records and head; production must export periodic head hashes to a separate immutable store. Approval rows are append-only. Intent and grant rows have database-enforced one-way state transitions.
- Users can read approval history for their own sessions; verified Admins can read any session.

A PostgreSQL 16 service is started in CI and the opt-in integration test exercises session creation, exact intent binding, Admin approval, grant consumption, replay rejection, result recording and audit-chain verification. Production should use a separate migration owner and a least-privilege runtime role. Grant the runtime role only the operations it needs: SELECT/INSERT on sessions, approvals and audit; SELECT/INSERT/UPDATE on intents and grants; SELECT/UPDATE on `terminal_audit_head`; and USAGE/SELECT on `terminal_audit_id_seq`. Do not grant DELETE/TRUNCATE or schema DDL to the runtime role. Also configure managed backups/PITR and restrict database-owner access.

The control plane dispatches only fixed registered profiles to the separate Worker, and only when authenticated Worker health confirms the hardened runtime, digest-pinned executor image and all resource controls. No Worker or production database is provisioned by this repository.

Example runtime-role grants after the migration owner has created the schema (replace the role name if needed):

```sql
GRANT USAGE ON SCHEMA public TO zyrquen_app;
GRANT SELECT, INSERT ON terminal_sessions, terminal_approvals, terminal_audit TO zyrquen_app;
GRANT SELECT, INSERT, UPDATE ON terminal_execution_intents, terminal_execution_grants TO zyrquen_app;
GRANT SELECT, UPDATE ON terminal_audit_head TO zyrquen_app;
GRANT USAGE, SELECT ON SEQUENCE terminal_audit_id_seq TO zyrquen_app;
GRANT EXECUTE ON FUNCTION terminal_guard_intent_mutation() TO zyrquen_app;
GRANT EXECUTE ON FUNCTION terminal_guard_grant_mutation() TO zyrquen_app;
GRANT EXECUTE ON FUNCTION terminal_reject_mutation() TO zyrquen_app;
```

The CI integration uses a separate migration-owner connection and this restricted runtime role; it checks the required privileges before exercising the full approval/grant/audit lifecycle.
