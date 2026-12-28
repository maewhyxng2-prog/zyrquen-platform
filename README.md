# ZYRQUEN — Engineering Workspace

<p align="center">
  <img src="public/brand/zyrquen-banner.svg" alt="ZYRQUEN Engineering Workspace" width="100%" />
</p>

<p align="center">
  <strong>Inspect repositories. Improve code. Verify changes. Preserve evidence.</strong>
</p>

ZYRQUEN is an engineering workspace focused on practical project and repository workflows. Its product scope is organized around inspectable changes and verifiable results—not unverified AI or model claims.

## Workspace

- **Projects & Workspace** — organize project work and its working context.
- **Repository Inspection** — review repository structure and source files.
- **Code Repair & Diff** — make changes reviewable through explicit diffs.
- **Build & Tests** — run supported build and test workflows and report their actual outcomes.
- **Workflows** — coordinate project tasks with clear execution state.
- **Evidence & Backup** — preserve outputs and verification records.
- **RestoreProof** — support recovery workflows with evidence.
- **Settings & Memory** — manage workspace preferences and retained project context.

## Runtime

- React/Vite frontend and Express control plane share one HTTP origin.
- `npm run dev` starts Express with Vite middleware and HMR.
- `npm run build` builds the frontend into `dist/`.
- `npm start` serves the production build and API on `PORT` (default 3000).
- Health endpoint: `GET /api/health`
- Terminal status endpoint: `GET /api/terminal/status`

## Terminal security boundary

The terminal control plane is intentionally **fail-closed**. It does not spawn processes, invoke a shell, evaluate command strings, or claim resource isolation.

Routes are exposed under `/api/terminal`: status, session creation, preflight, approvals, executions, and execution cancellation.

Until trusted backend authentication, server-side Admin approval, and an isolated execution worker are integrated and verified, session creation, approvals, execution, and cancellation remain **BLOCKED**. Frontend approval state is not authority. `approved` must remain `false` unless an authenticated Admin decision is verified server-side.

CPU/RAM/Disk values shown in a request are not proof of enforcement. The API reports `resourceLimitsEnforced: false`.

## Local development

```bash
npm install
npm run dev
```

Production build:

```bash
npm run build
npm start
```

Set `PORT` to the platform-provided port. Keep real environment files and secrets out of Git.

## Requirements before enabling terminal execution

1. Integrate a trusted identity provider and bind each session to an authenticated user.
2. Implement server-side Admin approval with durable, auditable decisions.
3. Issue short-lived, single-use grants bound to the user, project, session, execution, working directory, and command/argument hash.
4. Run work in a separate isolated worker with OS-enforced CPU, memory, disk, process, time, filesystem, and network boundaries.
5. Add durable storage, replay protection, shared rate limiting, and security regression tests.
6. Verify the complete authorization-to-worker chain end-to-end before changing any blocked status.

## Project principles

- Report only outcomes supported by real execution evidence.
- Keep approval decisions on the trusted backend; never infer approval from chat text or UI state.
- Preserve diffs, test results, manifests, hashes, and recovery evidence where applicable.
- Keep incomplete capabilities visible as blocked or unverified rather than presenting them as ready.
