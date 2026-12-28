# ZYRQUEN Isolated Worker

This is a separate, dedicated-host worker service. It must not run in the Express web container.

## Trust and deployment boundary

- Deploy on a dedicated disposable VM with Docker Engine and the gVisor `runsc` runtime installed.
- The worker controller needs access to the Docker socket. Membership in the Docker socket group is effectively host-root access; do not share this VM with secrets, production databases, or unrelated workloads.
- Expose the API only on a private network behind HTTPS. Set a random `WORKER_SHARED_TOKEN` of at least 32 characters and configure the same value as `ZYRQUEN_WORKER_TOKEN` in the control plane.
- Mount project workspaces read-only into the controller at `/srv/zyrquen-workspaces`; each project directory name must match the project ID. The worker copies a bounded, secret-filtered source archive into an ephemeral tmpfs inside the execution container.
- Build the executor image from `Dockerfile.executor`, push it to a trusted registry, and configure `WORKER_EXECUTOR_IMAGE` using its immutable `@sha256:` digest.
- Install and verify host-level disk quota support for the Docker storage driver. Set `WORKER_DISK_QUOTA_VERIFIED=true` only after an operator has verified that per-container `storage_opt.size` is actually enforced on this host. The service refuses execution when this proof flag is absent.
- Configure `WORKER_CONTAINER_RUNTIME=runsc`. The health endpoint reports READY only when Docker, runsc, digest-pinned executor image, shared token, and disk quota proof are present.

## Execution restrictions

- Only registered profiles are accepted: `node-test`, `node-build`, and `python-test`. No user-provided shell string or argv is accepted.
- Each job uses a fresh container, gVisor runtime, no network, read-only root filesystem, non-root UID, dropped Linux capabilities, no-new-privileges, CPU/memory/PID caps, bounded tmpfs workspaces, and a storage-driver quota.
- The replay database persists unique execution IDs. Reuse is rejected.
- Raw stdout/stderr is not returned to the caller. The response includes exit code, byte count, and SHA-256 only.
- The control plane currently does not dispatch execution grants to this service. The terminal execution endpoint remains BLOCKED until the control plane implements and verifies a durable, single-use Admin grant flow.

## Local policy tests

```sh
python -m unittest worker/test_policy.py
```

A passing policy test does not prove Docker, gVisor, or host disk quotas are installed. The authenticated `/health` endpoint is the runtime readiness check.
