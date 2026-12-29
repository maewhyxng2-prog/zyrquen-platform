# ZYRQUEN Infrastructure Provisioning & Deployment Guide (M4.6.1 → M5.1)

Generated: 2026-12-29T17:58:35Z  
Source probe: `artifacts/infrastructure/infrastructure-probe.json`

## 1. Current Container Limitations (Cannot Be Provisioned Here)
This runtime is an unprivileged Debian 12 **gVisor** container (`uid=1000`, `CapEff=0000000000000000`, no `sudo`, no `bwrap`, no `proot`, no `docker`/`podman`, ephemeral `overlay` root/tmp). Therefore the following **must** be provisioned by an authorized administrator on external Linux infrastructure:
- Dedicated non-gVisor Linux Worker host with `bubblewrap` (`bwrap`)
- External OIDC identity provider configuration
- Managed or dedicated PostgreSQL instance with TLS
- Durable persistent volume for `ZYRQUEN_WORKSPACE_ROOT` and `DATA_DIR`
- *(M4.9 only)* JDK, Gradle, Android SDK, `build-tools`, `adb`, and signing keystore

## 2. Target Linux Worker Host Provisioning (Debian 12 / Ubuntu 22.04–24.04 LTS)
Run as admin on the target host (do **not** run ZYRQUEN itself as root):

```bash
# Install required OS packages (bubblewrap + prlimit + optional pg diagnostics)
sudo apt-get update
sudo apt-get install -y bubblewrap util-linux ca-certificates curl git postgresql-client

# Verify bwrap & kernel user namespace support
bwrap --version
prlimit --version
cat /proc/sys/user/max_user_namespaces
# If Ubuntu/Debian restricts unprivileged userns (AppArmor/sysctl):
# sudo sysctl -w kernel.unprivileged_userns_clone=1

# Create non-root service account & durable 0700 storage dirs on mounted volume
sudo useradd --system --create-home --shell /usr/sbin/nologin zyrquen
sudo mkdir -p /srv/zyrquen/workspaces /srv/zyrquen/data
sudo chown -R zyrquen:zyrquen /srv/zyrquen
sudo chmod 0700 /srv/zyrquen /srv/zyrquen/workspaces /srv/zyrquen/data
```

## 3. Environment Secret Manager Configuration (No Secrets in Repo or `.env` Commits)
Supply via your secret manager / systemd `EnvironmentFile` (`0600`, owned by root):

```bash
NODE_ENV=production
PORT=3000
DATA_DIR=/srv/zyrquen/data
ZYRQUEN_WORKSPACE_ROOT=/srv/zyrquen/workspaces

# OIDC Provider (must be HTTPS in production)
ZYRQUEN_AUTH_ISSUER=https://<your-oidc-issuer>
ZYRQUEN_AUTH_JWKS_URL=https://<your-oidc-issuer>/.well-known/jwks.json
ZYRQUEN_AUTH_AUDIENCE=<your-api-audience>
ZYRQUEN_AUTH_CLIENT_ID=<your-web-client-id>
ZYRQUEN_AUTH_SCOPES=openid profile email
ZYRQUEN_AUTH_ADMIN_ROLE_CLAIM=roles
ZYRQUEN_AUTH_ADMIN_ROLE_VALUE=admin

# PostgreSQL (TLS required for remote hosts)
DATABASE_URL=postgresql://<user>:<password>@<host>:5432/<db>
DATABASE_SSL=true
```

> Do **not** run schema migrations until DB schema review is approved by the project owner.  
> When enabling OIDC in production, also wire `Authorization: Bearer <token>` on frontend `src/services/appBuilderApi.ts` requests.

## 4. M4.9 Android Build & Signing Prerequisites (Deferred Until M4.9)
Only needed on the Android build worker when unlocking M4.9:
- JDK 17+ (`java`, `javac`, `keytool`, `jarsigner`)
- Gradle 8+ (`gradle`)
- Android SDK Command-Line Tools (`sdkmanager`), `platform-tools` (`adb`), `build-tools` (`apksigner`, `zipalign`)
- Env vars: `JAVA_HOME`, `ANDROID_HOME` (or `ANDROID_SDK_ROOT`)
- Release keystore stored strictly in secret manager (never committed to repo or workspace)

## 5. Post-Provisioning Verification Sequence
Run as the non-root `zyrquen` service user after provisioning:

```bash
npm run check:env
npx tsx server/workerIsolationProbe.ts
npx tsx server/resourceLimitsProbe.ts
npx tsx server/workerExecutionProbe.ts
npm test
npm run lint
npm run build
```

Only set `executionProofReady = true` when **every** mandatory check in M4.6.1 passes on the target host, then activate sequentially: **M4.7 → M4.8 → M4.9 → M5.0 → M5.1**.
