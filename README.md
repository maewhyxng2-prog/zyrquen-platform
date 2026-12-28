# ZYRQUEN — Portable Agent and Execution Platform

## Runtime

- React/Vite frontend and Express control plane share one HTTP origin.
- `npm run dev` starts Express with Vite middleware and HMR.
- `npm run build` builds the frontend into `dist/`.
- `npm start` serves the production build and API on `PORT` (default 3000).
- Health: `GET /api/health`
- Terminal status: `GET /api/terminal/status`

## Terminal security boundary

The control plane is intentionally **fail-closed**. It does not spawn processes, invoke a shell, evaluate command strings, or claim resource isolation.

Routes: `GET /api/terminal/status`, `POST /sessions`, `POST /preflight`, `POST /approvals`, `POST /executions`, and `POST /executions/:executionId/stop` (under `/api/terminal`).

Until trusted backend authentication, server-side Admin Approval, and an isolated execution worker are integrated, session creation, approvals, execution, and cancellation remain blocked. Frontend approval state is not authority. `approved` remains false unless an authenticated Admin decision is verified server-side.

CPU/RAM/Disk values in the UI are request values only. The API explicitly reports `resourceLimitsEnforced: false`.

## Deployment

Set `PORT` to the platform-provided port. Build with `npm run build`, then run `npm start`. Never commit real `.env` files or secrets.

## Gate before enabling execution

1. Integrate a real identity provider and bind each session to an authenticated user.
2. Implement server-side Admin approval and immutable decisions.
3. Issue short-lived, single-use grants bound to user, project, session, execution, cwd, and command/argument hash.
4. Deploy a separate isolated worker with OS-enforced CPU, memory, disk, process, time, filesystem, and network boundaries.
5. Add durable storage, replay protection, shared rate limiting, and security regression tests.
6. Verify the complete chain end-to-end before changing status from BLOCKED.
