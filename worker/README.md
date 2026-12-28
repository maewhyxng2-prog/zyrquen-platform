# ZYRQUEN Isolated Worker

This is a separate, dedicated-host worker service. It must not run in the Express web container.

## Trust and deployment boundary

- Deploy on a dedicated disposable VM with Docker Engine and the gVisor `runsc` runtime installed.
- The worker controller needs access to the Docker socket. Membership in the Docker socket group is effectively host-root access; do not share this VM with secrets, production databases, or unrelated workloads.
- Expose the API only on a private network behind HTTPS. Set a random `WORKER_SHARED_TOKEN` of at least 32 characters and configure the same value as `ZYRQUEN_WORKER_TOKEN` in the control plane.
- Mount project workspaces read-only into the controller at `/srv/zyrquen-workspaces`; each project directory name must match the project ID. Ensure the mounted replay-volume directory is writable by controller UID `10002`, and mount `/var/lib/zyrquen-worker` on a quota-backed persistent volume; the SQLite replay ledger is capped by `WORKER_REPLAY_DB_MAX_PAGES` (default about 1 GiB) and must not share an unbounded root filesystem. The worker copies a bounded (224 MiB source cap), secret-filtered source archive into a 256 MiB ephemeral tmpfs inside the execution container.
- Build the controller with `--build-arg DOCKER_GID=$(stat -c '%g' /var/run/docker.sock)` so its unprivileged service user can access the socket group. Build the executor image from `Dockerfile.executor`, push it to a trusted registry, pull that exact digest onto the worker host, and configure `WORKER_EXECUTOR_IMAGE` using its immutable `@sha256:` digest. Set `WORKER_GRANT_SECRET` (at least 32 random characters) separately from `WORKER_SHARED_TOKEN`; only the control plane may hold both secrets.
- Install and verify host-level disk quota support for the Docker storage driver. Set `WORKER_DISK_QUOTA_VERIFIED=true` only after an operator has verified that per-container `storage_opt.size` is actually enforced on this host. The service refuses execution when this proof flag is absent.
- Configure `WORKER_CONTAINER_RUNTIME=runsc`. The health endpoint reports READY only when Docker, runsc, digest-pinned executor image, shared token, and disk quota proof are present.

## Execution restrictions

- Only registered profiles are accepted: `node-test`, `node-build`, and `python-test`. No user-provided shell string or argv is accepted.
- Each job uses a fresh container, gVisor runtime, no network, read-only root filesystem, non-root UID, dropped Linux capabilities, no-new-privileges, CPU/memory/PID caps, bounded tmpfs workspaces, and a storage-driver quota.
- Every execute request must carry a short-lived HMAC-signed grant from the control plane. The grant is bound to issuer, audience, `APPROVED` decision, Admin subject, approval ID, execution ID, workspace project, registered profile, and the SHA-256 of the exact source archive. Expiry is capped at five minutes.
- The replay database atomically consumes both the grant JTI and execution ID. Reuse is rejected, including after worker restart.
- The source archive excludes `.env*`, private keys, package-manager credentials, symlinks, and special files. Its hash is checked against the signed grant before the container starts.
- Raw stdout/stderr is not returned to the caller. The response includes exit code, byte count, and SHA-256 only.
- The control plane currently does not mint or dispatch execution grants to this service, and does not yet obtain a trusted source snapshot hash for Admin review. The terminal execution endpoint remains BLOCKED until that flow is implemented and verified end-to-end.

## Local policy tests

```sh
python -m unittest worker/test_policy.py
```

A passing policy test does not prove Docker, gVisor, or host disk quotas are installed. The authenticated `/health` endpoint is the runtime readiness check.

## Deployment outline

1. On the dedicated VM, install Docker Engine and gVisor. Confirm `docker info` lists `runsc`.
2. Build and push the executor image, then record its immutable registry digest:
   `docker build -f worker/Dockerfile.executor -t zyrquen-executor:release worker`.
3. Build the controller with the Docker socket's numeric group:
   `docker build --build-arg DOCKER_GID=$(stat -c '%g' /var/run/docker.sock) -f worker/Dockerfile -t zyrquen-worker:release worker`.
4. Run the controller with the socket, workspace root (read-only), and persistent replay DB mounted. Keep the listener private and terminate TLS at a trusted reverse proxy. Do not publish port 8080 directly to the public internet.
5. Set `WORKER_EXECUTOR_IMAGE` to the pushed digest, `WORKER_CONTAINER_RUNTIME=runsc`, `WORKER_SHARED_TOKEN`, `WORKER_GRANT_SECRET`, and `WORKER_DISK_QUOTA_VERIFIED=true` only after verifying the actual host quota behavior.
6. Set the control-plane environment: `ZYRQUEN_WORKER_BASE_URL=https://...`, `ZYRQUEN_WORKER_TOKEN` (same as `WORKER_SHARED_TOKEN`), and `ZYRQUEN_WORKER_GRANT_SECRET` (same as `WORKER_GRANT_SECRET`).

The source code does not deploy this VM, install gVisor, provision PostgreSQL, or verify host quotas on your behalf. Until those runtime steps are completed, the health endpoint stays BLOCKED and the control plane will not dispatch.

Example controller launch on the dedicated VM (replace placeholders; keep the port bound to loopback behind the TLS proxy):

```sh
docker run -d --name zyrquen-worker --restart unless-stopped \
  --read-only --cap-drop=ALL --security-opt no-new-privileges \
  --pids-limit 128 --memory 512m --cpus 1 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m \
  --group-add "$(stat -c '%g' /var/run/docker.sock)" \
  -p 127.0.0.1:8080:8080 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v /srv/zyrquen-workspaces:/srv/zyrquen-workspaces:ro \
  -v /var/lib/zyrquen-worker:/var/lib/zyrquen-worker \
  -e WORKER_SHARED_TOKEN='<random-48-plus-character-token>' \
  -e WORKER_GRANT_SECRET='<separate-random-48-plus-character-secret>' \
  -e WORKER_EXECUTOR_IMAGE='registry.example/zyrquen-executor@sha256:<digest>' \
  -e WORKER_CONTAINER_RUNTIME=runsc \
  -e WORKER_DISK_QUOTA_VERIFIED=false \
  zyrquen-worker:release
```

Keep `WORKER_DISK_QUOTA_VERIFIED=false` until the host's per-container storage quota and the replay-volume quota have both been tested. Change it to `true` only after that verification. The placeholders above are not usable credentials.

## Replay ledger recovery

The SQLite ledger is part of the security boundary, not disposable cache. Back it up consistently with SQLite's online backup mechanism or while the worker is stopped; do not copy only the main DB file while WAL writes are active. Never restore an older ledger and immediately reopen execution. After a restore, host rebuild, or suspected rollback, keep the worker blocked and rotate both `WORKER_GRANT_SECRET` and `WORKER_SHARED_TOKEN` on the Worker and control plane before re-enabling it. This invalidates any previously signed grants and service credentials.
