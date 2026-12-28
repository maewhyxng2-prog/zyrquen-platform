# Persistent Session, Approval and Audit Store

Set `DATABASE_URL` to PostgreSQL. Optionally set `DATABASE_SSL=require` for TLS with certificate verification. The server initializes tables and indexes idempotently at startup; the database role needs CREATE privileges during initial setup.

- Authenticated users can create persistent ACTIVE sessions.
- Admin-only approval decisions are stored against a session and unique execution UUID.
- Decisions store the exact command SHA-256, project, Admin subject and reason.
- Session creation and decisions append a SHA-256-linked audit event in the same transaction.
- Reusing an execution UUID is rejected.
- Users can read approvals for their own sessions; verified Admins can read any session.

Approval is a governance record only. Responses remain `approved:false` and `executionAllowed:false`. No command is launched. Isolated worker, one-time grant consumption, OS-enforced resource/network/filesystem limits and backup/retention controls remain prerequisites.

Use a least-privilege PostgreSQL role, managed backups/PITR, and restrict UPDATE/DELETE on `terminal_audit` after initial schema setup. `/api/health` reports DB connectivity, not full production readiness.
