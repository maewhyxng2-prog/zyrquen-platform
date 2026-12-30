# ZYRQUEN — Portable Agent and Execution Platform

ZYRQUEN is a portable agent control plane for authenticated, approval-gated workspaces and isolated command execution. The repository contains a React/Vite frontend and an Express backend that are served from the same origin.

The platform is fail-closed by design. A request is never considered executable until authentication, PostgreSQL persistence, workspace policy, process isolation, resource limits, and per-execution approval are all ready.

## Current status

| Area | Status |
| --- | --- |
| Frontend | React 19, Vite, Tailwind CSS |
| Backend | Express control plane on the same origin |
| Authentication | OIDC JWT verification through remote JWKS |
| Persistence | PostgreSQL-backed sessions, approvals, and audit data |
| Worker | Bubblewrap isolation with resource-limit checks |
| Execution | Disabled automatically when any required gate is unavailable |
| Streaming and cancellation | Not available yet |

The public demo can show the frontend, but a production deployment must configure the backend environment and all security gates before execution is enabled.

## Requirements

- Node.js `>=24 <25`
- npm compatible with the installed Node.js version
- PostgreSQL for sessions, approvals, and audit records
- An OIDC identity provider that publishes a remote JWKS document
- Linux worker capabilities required by the isolation probes, including Bubblewrap and `prlimit`

The required Node.js version is recorded in `.nvmrc` and `package.json`. Use Node 24 for local development and CI.

## Quick start

```bash
git clone https://github.com/maewhyxng2-prog/zyrquen-platform.git
cd zyrquen-platform

nvm use                 # if nvm is installed
npm ci
cp .env.example .env
npm run check:env
npm run dev
```

The development server listens on `http://localhost:3000` unless `PORT` is set. It serves the Vite frontend with hot module replacement and exposes the API from the same origin.

Open `http://localhost:3000` in a browser. Check the service with:

```bash
curl http://localhost:3000/api/health
curl http://localhost:3000/api/terminal/status
curl http://localhost:3000/api/auth/status
```

A new installation normally reports `BLOCKED` or `DISABLED`. This is expected until the required authentication, database, workspace, isolation, and resource-limit settings are configured.

## Environment configuration

Copy `.env.example` to `.env` for local development. Never commit `.env` or real credentials.

### Application and server

| Variable | Required | Description |
| --- | --- | --- |
| `APP_URL` | Production | Public application URL used for links and OAuth callbacks |
| `PORT` | No | HTTP port; defaults to `3000` |
| `NODE_ENV` | Production | Set to `production` when serving the built frontend |

### OIDC authentication

| Variable | Required | Description |
| --- | --- | --- |
| `ZYRQUEN_AUTH_JWKS_URL` | Yes | HTTPS URL of the identity provider's JWKS document |
| `ZYRQUEN_AUTH_ISSUER` | Yes | Exact expected JWT issuer |
| `ZYRQUEN_AUTH_AUDIENCE` | Yes | Exact API audience |
| `ZYRQUEN_AUTH_CLIENT_ID` | Browser auth | Public OIDC client ID |
| `ZYRQUEN_AUTH_SCOPES` | No | Defaults to `openid profile email` |
| `ZYRQUEN_AUTH_ADMIN_ROLE_CLAIM` | No | JWT claim containing roles; defaults to `roles` |
| `ZYRQUEN_AUTH_ADMIN_ROLE_VALUE` | No | Required admin role; defaults to `admin` |

Production requires an HTTPS JWKS URL. Tokens must be valid Bearer JWTs signed with RS256 or ES256, and must match the configured issuer and audience.

### PostgreSQL and worker policy

| Variable | Required | Description |
| --- | --- | --- |
| `DATABASE_URL` | Execution | PostgreSQL connection string |
| `DATABASE_SSL` | Provider-dependent | Enable when the PostgreSQL provider requires certificate-verified TLS |
| `ZYRQUEN_WORKSPACE_ROOT` | Execution | Absolute root directory that bounds worker working directories |

The persistence layer initializes its tables idempotently at server startup. The worker stays blocked when `ZYRQUEN_WORKSPACE_ROOT` is empty or points outside the allowed policy.

Example configuration shape:

```dotenv
APP_URL=http://localhost:3000
PORT=3000
NODE_ENV=development

ZYRQUEN_AUTH_JWKS_URL=https://id.example.com/.well-known/jwks.json
ZYRQUEN_AUTH_ISSUER=https://id.example.com/
ZYRQUEN_AUTH_AUDIENCE=zyrquen-api
ZYRQUEN_AUTH_CLIENT_ID=your-public-client-id
ZYRQUEN_AUTH_SCOPES="openid profile email"
ZYRQUEN_AUTH_ADMIN_ROLE_CLAIM=roles
ZYRQUEN_AUTH_ADMIN_ROLE_VALUE=admin

DATABASE_URL=postgresql://user:password@localhost:5432/zyrquen
DATABASE_SSL=false
ZYRQUEN_WORKSPACE_ROOT=/var/lib/zyrquen/workspaces
```

Use provider-issued values for OIDC settings. Do not use the example values in a deployed environment.

## Available npm commands

| Command | Purpose |
| --- | --- |
| `npm run dev` | Start Express with Vite middleware and HMR |
| `npm run build` | Build the frontend into `dist/` |
| `npm start` | Serve the production build and API |
| `npm run preview` | Preview the Vite production build |
| `npm run lint` | Run the TypeScript compiler without emitting files |
| `npm test` | Run server and frontend tests |
| `npm run check:env` | Check environment variable completeness and safety |
| `npm run clean` | Remove the Vite build output |

Run the complete local verification before opening a pull request:

```bash
npm ci --no-audit --no-fund
npm run lint
npm test
npm run build
```

## Production build and deployment

Build and start the application as a single-origin service:

```bash
npm ci --omit=dev --no-audit --no-fund
npm run build
NODE_ENV=production PORT=3000 npm start
```

Set the platform-provided `PORT` value when deploying to a managed host. Keep the backend and frontend on the same origin so API requests, authentication callbacks, and browser security policy remain consistent.

Before exposing the service publicly:

1. Configure the OIDC provider and verify the issuer, audience, and JWKS URL.
2. Configure PostgreSQL and confirm that the service can connect.
3. Set an absolute `ZYRQUEN_WORKSPACE_ROOT` with the expected ownership and permissions.
4. Run `GET /api/terminal/status` and confirm that every required worker gate is ready.
5. Run the test suite and isolation probes in the target deployment environment.
6. Confirm that secrets are supplied through the platform secret manager, not committed files.

## API reference

All API responses are JSON. API requests that have no valid gate return `state: "BLOCKED"`, `approved: false`, and `executionAllowed: false`.

### Service and capability status

- `GET /api/health` — service, persistence, worker, and execution summary.
- `GET /api/terminal/status` — detailed terminal capabilities and blockers.
- `GET /api/workspace/status` — authentication and PostgreSQL status for workspace features.
- `GET /api/auth/status` — reports authentication configuration completeness.
- `GET /api/auth/config` — returns browser-safe public authentication configuration.

### Authentication

- `GET /api/auth/me` — requires a valid Bearer token and returns the verified subject and admin-role status.
- `GET /api/auth/admin-check` — requires a valid admin token.

The API never trusts a client-provided identity or an `approved` flag. The backend verifies the token and derives the identity from the token subject.

### Terminal lifecycle

The terminal API is mounted under `/api/terminal`.

- `POST /sessions` — create an authenticated session. Optional body field: `workspaceProjectId`.
- `POST /preflight` — validate the request shape and report all execution blockers.
- `POST /approvals` — admin-only decision for a specific session, execution ID, project, and command hash.
- `GET /sessions/:sessionId/approvals` — list approvals visible to the authenticated requester.
- `GET /audit/verify` — admin-only audit-chain verification.
- `POST /executions` — claim a matching approval and run the worker when every gate is ready.
- `POST /executions/:executionId/stop` — currently returns that cancellation is unavailable.

A preflight or execution request uses this shape:

```json
{
  "sessionId": "00000000-0000-0000-0000-000000000000",
  "executionId": "11111111-1111-1111-1111-111111111111",
  "workspaceProjectId": "demo-project",
  "command": "node --version",
  "cwd": "/var/lib/zyrquen/workspaces/demo-project"
}
```

The API calculates a SHA-256 hash over the canonical request. Admin approval must use the same hash and the same session, execution, project, command, and working directory values. An approval is single-use and is consumed before execution.

A successful execution requires all of the following:

- valid requester authentication;
- connected PostgreSQL persistence;
- a valid workspace policy;
- proven process isolation;
- enforced resource limits;
- a matching, authenticated admin approval.

## Security model

ZYRQUEN uses a fail-closed control plane:

- The frontend is an untrusted request source.
- Authentication is verified by the backend against the configured OIDC issuer and JWKS.
- Admin decisions are stored server-side and bound to the request hash.
- Worker paths are checked against the configured workspace root.
- Isolation and resource-limit probes must report ready before execution.
- The API applies security headers and a per-process request throttle.
- Execution remains blocked when any gate is missing.

The current implementation does not provide stdout streaming or mid-execution cancellation. The request throttle is in-memory and per process, so it is not a distributed rate-limit boundary.

Read the detailed documents before changing the execution boundary:

- [`docs/AUTH_INTEGRATION.md`](docs/AUTH_INTEGRATION.md)
- [`docs/TERMINAL_SECURITY_GATE.md`](docs/TERMINAL_SECURITY_GATE.md)
- [`docs/PERSISTENT_GOVERNANCE_STORE.md`](docs/PERSISTENT_GOVERNANCE_STORE.md)
- [`SECURITY.md`](SECURITY.md)

## Repository layout

```text
src/                    React frontend
server.ts               Express entrypoint and API registration
server/auth.ts          OIDC JWT verification and role checks
server/persistence.ts   PostgreSQL sessions, approvals, and audit storage
server/terminalSecurity.ts
                        Request validation and execution hashing
server/workerPolicy.ts  Workspace and job policy validation
server/workerIsolation.ts
                        Process-isolation readiness probe
server/resourceLimits.ts
                        Resource-limit readiness probe
server/workerRunner.ts  Isolated worker execution
server/*.test.ts        Backend security and behavior tests
db/schema.sql           Database schema reference
scripts/check-env.ts    Environment safety checks
.github/workflows/      CI and isolation proof workflows
```

## CI and contribution workflow

Every change to `main` must go through a pull request. The repository requires the `verify` and `isolation-proof` checks, one approving review, code-owner review, conversation resolution, and a linear history. Force-pushes and deletion of `main` are disabled.

Dependabot is configured for npm dependencies and GitHub Actions. See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the local verification commands and [`CODEOWNERS`](.github/CODEOWNERS) for review ownership.

## Known limitations and next steps

- Add distributed rate limiting for multi-instance deployments.
- Add durable process registry and cancellation support.
- Add output streaming with size limits and secret redaction.
- Add deployment-specific egress controls and worker lifecycle management.
- Add operational metrics, alerting, and backup/restore procedures.

Do not change the platform from `BLOCKED` to `ENABLED` by editing frontend state. Enable execution only after the backend gates and end-to-end security tests pass in the target environment.

## License

No repository license has been declared yet. Add an appropriate license before distributing or accepting external contributions.
