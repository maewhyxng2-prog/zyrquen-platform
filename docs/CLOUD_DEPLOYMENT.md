# Cloud deployment preparation

This repository runs a single unified runtime stack:
**Vite + React SPA (`dist/`) → Express (`server.ts`, port `3000`) → Python 3.11 Native Worker (`python_core/worker.py`)**.

It is **not deployed** to a cloud provider by default, and local Docker Compose is for single-host development/verification only.

> **Retired topology notice:** Legacy `apps/web` (Next.js) and `apps/api` (FastAPI) multi-container definitions are retired and absent from the active deployment path. Do not provision separate Next.js or FastAPI containers for the current root application.

## Application topology

- **Web & API Gateway (`server.ts`):** Node.js 22 serving the compiled Vite + React SPA from `dist/` and exposing `/api/*` and `/api/v1/*` on port `3000` (`0.0.0.0:3000`).
- **Native Core Worker (`python_core/worker.py`):** Persistent NDJSON IPC worker spawned by `server.ts` over `python3` for `zyrquen_core.py`, `db_bridge.py`, SQLite WAL persistence under `ZYRQUEN_DATA_DIR`, `python_core/tool_center/`, and `python_core/restoreproof_backend/`.
- **Fail-Closed Policy:** Silent Node.js in-memory fallback (`server_fallback.ts`) has been removed. If the Python worker is unavailable (or `ZYRQUEN_NODE_FALLBACK=1` is set), API endpoints fail closed with `HTTP 503 Service Unavailable` (`code: "PYTHON_BACKEND_UNAVAILABLE"`, `nativeCore: "offline"`).
- **Persistent storage:** Mount a persistent volume and set `ZYRQUEN_DATA_DIR` (e.g. `/data/zyrquen`) so SQLite state, audit logs, workspace sandboxes, and RestoreProof history survive container restarts.
- **Model storage & GPU:** No trained production weights are bundled in the repository. Mount verified artifacts at `ZYRQUEN_MODEL_PATH` / `ZYRQUEN_MODEL_REGISTRY_ROOT` if running model evaluation; GPU telemetry probes `nvidia-smi` on the host when available.

## Build and production startup

```bash
npm ci --no-audit --no-fund
npm run build
NODE_ENV=production node server.ts
```

Verification helpers included in `scripts/`:
- `npm run verify:ci-repro` — runs `npm ci`, verifies lockfile immutability & integrity, writes `tmp/build_ci.log`
- `npm run verify:prod` — verifies build artifacts, Python compile, production server boot probe, and generates `readiness.json`

## Runtime configuration and secrets

Configure production secrets through the cloud provider's secret/environment manager; never commit `.env` files:

| Variable | Required configuration |
|---|---|
| `PORT` | HTTP listen port (default `3000`, bound to `0.0.0.0`). |
| `NODE_ENV` | Set to `production` when serving pre-built `dist/` assets. |
| `APP_URL` | Public HTTPS origin of the deployed service (used for OAuth callbacks). |
| `ZYRQUEN_DATA_DIR` | Persistent directory for SQLite WAL DB, audit logs, and sandbox workspaces. |
| `ZYRQUEN_SESSION_SECRET` | High-entropy secret for HMAC session tokens. |
| `ZYRQUEN_APPROVAL_SECRET` | High-entropy secret for Tier-2 HMAC governance tickets. |
| `ZYRQUEN_ADMIN_PASSCODE` | Bootstrap admin claim passcode (optional if first-user admin claim is completed). |
| `ZYRQUEN_ENABLE_EXTERNAL_RUNTIME` | Must remain unset/`false` in Native-Only operation (`DISABLED_BY_DEFAULT`). |
| `GEMINI_API_KEY` | Unused by default; only read if operator explicitly opts into external advisory mode. |
| `ZYRQUEN_MODEL_PATH` / `ZYRQUEN_TOKENIZER_PATH` | Optional paths to verified native model/tokenizer artifacts on persistent storage. |
| `ZYRQUEN_TRAINING_ADMIN_EMAILS` | Comma-separated allowlist of authenticated admin emails permitted to manage training gates. |

See `.env.example` for the full list of supported configuration keys.

## Health checks and readiness

- **HTTP / API Liveness & Readiness:** `GET /api/health`
  - Returns `200 OK` with `{"ok": true, "nativeCore": "ready", ...}` only when both Express and the Python 3.11 worker respond cleanly.
  - Returns `503 Service Unavailable` with `{"ok": false, "nativeCore": "offline"}` when the Python worker is unavailable.
- **Platform Manifest:** `GET /api/platform/manifest` (`200` when ready, `503` when offline).

## Production blockers

Before a public production release can be approved, an operator must provide and verify:

1. Cloud provider runtime (e.g. Cloud Run / VM / Kubernetes) with Node.js 22 and Python 3.11+, public HTTPS ingress, and TLS certificates.
2. Persistent volume mounted at `ZYRQUEN_DATA_DIR` (container storage alone is ephemeral).
3. Secret-manager values for `ZYRQUEN_SESSION_SECRET`, `ZYRQUEN_APPROVAL_SECRET`, and `APP_URL`.
4. Explicit Tier-2 governance approval and external sign-off for production release (`Production Release: NOT APPROVED` in repository governance until signed off).
