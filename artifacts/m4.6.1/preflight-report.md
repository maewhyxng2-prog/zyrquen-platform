# ZYRQUEN M4.6.1 — Phase A Preflight & Worker Host Provisioning Spec

Generated: 2026-12-29T17:50:40Z  
Source of truth: `artifacts/m4.6.1/environment-probe.json`

## 1. Repository & Working Tree Audit
- **Git metadata**: `.git` directory is NOT present in the imported container workspace (`git status` / `git rev-parse HEAD` returned `fatal: not a git repository`). No branch change, reset, commit, push, merge, or deploy performed.
- **Previous M4.6 evidence**:
  - `artifacts/m4.6/M4.6-report.md`: present
  - `artifacts/m4.6/SHA256SUMS.txt`: present (`sha256sum -c` passed 13/13 earlier)
- **Database schema (`db/schema.sql`)**: Read-only check confirmed comment only (`-- Tables are initialized idempotently by server/persistence.ts at startup.`). Zero schema changes and zero migrations run.
- **Codebase components audited**:
  - `server/appBuilder.ts` (owner-scoped via `AsyncLocalStorage` `runWithWorkspaceOwner`)
  - `server/terminalEvidence.ts` (owner-scoped via `buildOwnerEvidenceRelativeCwd` + segment-by-segment symlink check)
  - `server/infrastructureReadinessM46.test.ts` (M4.6 + M4.6.1 tests)
  - `server/workerIsolation.ts`, `server/resourceLimits.ts`, `server/workerRunner.ts`, `server/workerPolicy.ts`
  - `server/auth.ts`, `server/workspace.ts`, `server/workflow.ts`, `server/persistence.ts`, `server.ts`
- **No-touch verification**: `HomeDashboard`, `TerminalView`, `TOOL_REGISTRY`, `package.json` dependencies, and `db/schema.sql` were NOT modified.

## 2. Live Environment Audit
- **OS**: Debian GNU/Linux 12 (bookworm)
- **Kernel**: `Linux localhost 4.19.0-gvisor #1 SMP Sun Jan 10 15:06:54 PST 2016 x86_64 GNU/Linux` (gVisor sandbox)
- **Node.js / npm**: `v22.24.0` / `10.9.9`
- **UID / GID**: `uid=1000(appuser) gid=1000(appuser) groups=1000(appuser)`
- **Max user namespaces**: `2147483647`
- **Filesystems**: `overlay` on `/` and `/tmp` (ephemeral container filesystem)
- **Tool Availability**:
  - `prlimit`: `/usr/bin/prlimit` (5/5 limits proven)
  - `unshare`: `/usr/bin/unshare` (present, **NOT accepted as substitute for `bwrap`**)
  - `git`: `/usr/bin/git`, `python3`: `/usr/bin/python3`
  - `bwrap`: **MISSING**
  - `proot`: **MISSING**
  - `sudo`: **MISSING** (cannot install OS packages; `canInstallSystemPackages: false`)
  - `psql` / `postgres` / `pg_isready`: **MISSING**
  - `docker` / `podman`: **MISSING**
  - `java` / `javac` / `gradle` / `adb` / `sdkmanager`: **MISSING** (deferred to M4.9)
- **Environment Variable Presence (values hidden)**:
  - `UNSET`: `DATABASE_URL`, `DATABASE_SSL`, `ZYRQUEN_AUTH_ISSUER`, `ZYRQUEN_AUTH_JWKS_URL`, `ZYRQUEN_AUTH_AUDIENCE`, `ZYRQUEN_AUTH_CLIENT_ID`, `ZYRQUEN_AUTH_SCOPES`, `ZYRQUEN_AUTH_ADMIN_ROLE_CLAIM`, `ZYRQUEN_AUTH_ADMIN_ROLE_VALUE`, `ZYRQUEN_WORKSPACE_ROOT`, `DATA_DIR`, `ANDROID_HOME`, `ANDROID_SDK_ROOT`, `JAVA_HOME`, `NODE_ENV`, `PORT`, `APP_URL`

## 3. Provisioning Specification for Real Linux Worker Host (Admin Action Required)
Because this runtime is an unprivileged gVisor container with no `bwrap`, no `sudo`, no persistent volume, and no database/OIDC credentials, do **NOT** weaken sandbox security. Provision a dedicated Linux host/VM matching:

1. **OS / Kernel**: Debian 12 or Ubuntu 22.04/24.04 LTS x86_64/arm64, standard Linux kernel (non-gVisor) with unprivileged user, mount, PID, network, IPC, and UTS namespaces enabled (`sysctl kernel.unprivileged_userns_clone=1` if required).
2. **Required OS Packages**:
   - `bubblewrap` (system package `bwrap >= 0.8.0` from distro apt repo — required for filesystem, user, network, PID, and mount namespace isolation)
   - `util-linux` (provides `prlimit` for CPU/RAM/fileSize/openFiles/process limits)
   - `nodejs >= 22` + `npm`
   - `postgresql-client` (optional for read-only DB diagnostics)
3. **Runtime User**: Run ZYRQUEN backend as non-root service account (`uid != 0`), with no `sudo` granted to Worker jobs.
4. **Persistent Storage**: Mount a durable volume (e.g., ext4/XFS/PD) and set:
   - `ZYRQUEN_WORKSPACE_ROOT=/srv/zyrquen/workspaces`
   - `DATA_DIR=/srv/zyrquen/data`
   - Permissions `0700` owned by the non-root service account.
5. **OIDC Identity Provider**: Configure real HTTPS issuer and supply via secret manager:
   - `ZYRQUEN_AUTH_ISSUER`, `ZYRQUEN_AUTH_JWKS_URL`, `ZYRQUEN_AUTH_AUDIENCE`, `ZYRQUEN_AUTH_CLIENT_ID`, `ZYRQUEN_AUTH_SCOPES`, `ZYRQUEN_AUTH_ADMIN_ROLE_CLAIM`, `ZYRQUEN_AUTH_ADMIN_ROLE_VALUE`
6. **PostgreSQL Database**: Managed/self-hosted PostgreSQL with TLS (`DATABASE_SSL=true` for remote), URL supplied via secret manager (`DATABASE_URL`). Do not run migrations until schema review is approved.
7. **Post-Provisioning Verification**: Re-run `npm run check:env`, `npx tsx server/workerIsolationProbe.ts`, `npx tsx server/resourceLimitsProbe.ts`, and `npx tsx server/workerExecutionProbe.ts`. Only unlock M4.7 when all 20 checks pass and `executionProofReady === true`.
