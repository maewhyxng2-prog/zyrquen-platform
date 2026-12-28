from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import re
import sqlite3
import stat
import tarfile
import time
import uuid
from pathlib import Path
from typing import Literal

import docker
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

APP = FastAPI(title="ZYRQUEN Isolated Worker", docs_url=None, redoc_url=None)

@APP.middleware("http")
async def limit_request_size(request, call_next):
    if request.method == "POST":
        length = request.headers.get("content-length")
        if not length:
            return JSONResponse(status_code=411, content={"detail": "CONTENT_LENGTH_REQUIRED"})
        try:
            if int(length) > 8192:
                return JSONResponse(status_code=413, content={"detail": "REQUEST_TOO_LARGE"})
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "INVALID_CONTENT_LENGTH"})
    return await call_next(request)
PROFILES = {
    "node-test": ["npm", "test"],
    "node-build": ["npm", "run", "build"],
    "python-test": ["python3", "-m", "pytest", "-q"],
}
PROJECT_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
IMAGE = os.getenv("WORKER_EXECUTOR_IMAGE", "")
RUNTIME = os.getenv("WORKER_CONTAINER_RUNTIME", "runsc")
WORKSPACE_ROOT = Path(os.getenv("WORKER_WORKSPACE_ROOT", "/srv/zyrquen-workspaces")).resolve()
DB_PATH = os.getenv("WORKER_REPLAY_DB", "/var/lib/zyrquen-worker/replay.sqlite3")
TOKEN = os.getenv("WORKER_SHARED_TOKEN", "")
GRANT_SECRET = os.getenv("WORKER_GRANT_SECRET", "")
MEMORY_BYTES = 512 * 1024 * 1024
CPU_NANOS = 1_000_000_000
PIDS_LIMIT = 128
WORKSPACE_BYTES = 256 * 1024 * 1024
TIMEOUT_SECONDS = 600
MAX_FILES = 20000
MAX_SOURCE_BYTES = WORKSPACE_BYTES
SECRET_NAMES = {".env", ".env.local", ".env.production", ".npmrc", ".pypirc", ".netrc", "credentials", "service-account.json", "id_rsa", "id_ed25519", "known_hosts"}
SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".crt", ".cer", ".jks", ".keystore")

class ExecuteRequest(BaseModel):
    executionId: str = Field(min_length=36, max_length=36)
    workspaceProjectId: str = Field(min_length=1, max_length=80)
    profile: Literal["node-test", "node-build", "python-test"]
    grant: str = Field(min_length=20, max_length=4096)
    model_config = {"extra": "forbid"}

def require_worker_token(authorization: str | None = Header(default=None)):
    if len(TOKEN) < 32:
        raise HTTPException(status_code=503, detail="WORKER_AUTH_NOT_CONFIGURED")
    supplied = authorization.removeprefix("Bearer ").strip() if authorization and authorization.startswith("Bearer ") else ""
    import hmac
    if not hmac.compare_digest(supplied, TOKEN):
        raise HTTPException(status_code=401, detail="WORKER_AUTH_FAILED")

def replay_db() -> sqlite3.Connection:
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=FULL")
    max_pages = int(os.getenv("WORKER_REPLAY_DB_MAX_PAGES", "262144"))
    if max_pages < 4096 or max_pages > 1048576:
        raise RuntimeError("INVALID_REPLAY_DB_PAGE_LIMIT")
    connection.execute(f"PRAGMA max_page_count={max_pages}")
    connection.execute("PRAGMA journal_size_limit=16777216")
    connection.execute("CREATE TABLE IF NOT EXISTS executions (execution_id TEXT PRIMARY KEY, state TEXT NOT NULL, started_at INTEGER NOT NULL, finished_at INTEGER, exit_code INTEGER)")
    connection.execute("CREATE TABLE IF NOT EXISTS used_grants (jti TEXT PRIMARY KEY, execution_id TEXT NOT NULL UNIQUE, consumed_at INTEGER NOT NULL)")
    connection.commit()
    return connection

def worker_health() -> dict:
    blockers = []
    runtime_ok = False
    docker_ok = False
    docker_client = None
    try:
        docker_client = docker.from_env(timeout=4)
        info = docker_client.info()
        docker_ok = True
        runtime_ok = RUNTIME in (info.get("Runtimes") or {})
    except Exception:
        blockers.append("DOCKER_ENGINE_UNAVAILABLE")
    if not runtime_ok:
        blockers.append("HARDENED_RUNTIME_UNAVAILABLE")
    image_ok = "@sha256:" in IMAGE
    if not image_ok:
        blockers.append("EXECUTOR_IMAGE_NOT_DIGEST_PINNED")
    image_available = False
    if docker_ok and image_ok:
        try:
            docker_client.images.get(IMAGE)
            image_available = True
        except Exception:
            blockers.append("EXECUTOR_IMAGE_NOT_PRESENT")
    disk_ok = os.getenv("WORKER_DISK_QUOTA_VERIFIED") == "true"
    if not disk_ok:
        blockers.append("HOST_DISK_QUOTA_NOT_VERIFIED")
    if len(TOKEN) < 32:
        blockers.append("WORKER_AUTH_NOT_CONFIGURED")
    grant_secret_ok = len(GRANT_SECRET) >= 32
    if not grant_secret_ok:
        blockers.append("WORKER_GRANT_SECRET_NOT_CONFIGURED")
    resource_limits = {
        "cpu": docker_ok,
        "memory": docker_ok,
        "pids": docker_ok,
        "disk": disk_ok,
        "network": True,
        "readOnlyRootFs": True,
    }
    ready = docker_ok and runtime_ok and image_ok and image_available and disk_ok and len(TOKEN) >= 32 and grant_secret_ok
    return {
        "state": "READY" if ready else "BLOCKED",
        "runtime": RUNTIME if runtime_ok else None,
        "executorImagePinned": image_ok,
        "executorImageAvailable": image_available,
        "resourceLimits": resource_limits,
        "blockers": blockers,
        "executionEnabled": ready,
    }

def verify_grant(token: str, request: ExecuteRequest, workspace_snapshot_sha256: str) -> dict:
    if len(GRANT_SECRET) < 32 or "." not in token:
        raise HTTPException(status_code=503, detail="WORKER_GRANT_VERIFICATION_NOT_CONFIGURED")
    encoded, supplied_signature = token.split(".", 1)
    expected = hmac.new(GRANT_SECRET.encode(), encoded.encode(), hashlib.sha256).digest()
    try:
        signature = base64.urlsafe_b64decode(supplied_signature + "=" * (-len(supplied_signature) % 4))
        payload = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        if not isinstance(payload, dict):
            raise ValueError("grant payload must be an object")
    except Exception:
        raise HTTPException(status_code=403, detail="INVALID_APPROVAL_GRANT")
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=403, detail="INVALID_APPROVAL_GRANT")
    now = int(time.time())
    issued = payload.get("issuedAt")
    expires = payload.get("expiresAt")
    if (payload.get("executionId") != str(uuid.UUID(request.executionId)) or
        payload.get("workspaceProjectId") != request.workspaceProjectId or
        payload.get("profile") != request.profile or
        payload.get("workspaceSnapshotSha256") != workspace_snapshot_sha256 or
        payload.get("issuer") != "zyrquen-control-plane" or
        payload.get("audience") != "zyrquen-isolated-worker" or
        payload.get("decision") != "APPROVED" or
        not isinstance(payload.get("approvalId"), str) or not payload.get("approvalId") or
        not isinstance(payload.get("approvedBy"), str) or not payload.get("approvedBy") or
        not isinstance(payload.get("jti"), str) or
        type(issued) is not int or type(expires) is not int or
        issued > now + 30 or expires <= now or expires - issued > 300):
        raise HTTPException(status_code=403, detail="APPROVAL_GRANT_SCOPE_OR_EXPIRY_INVALID")
    try:
        uuid.UUID(payload["jti"])
        uuid.UUID(payload["approvalId"])
    except Exception:
        raise HTTPException(status_code=403, detail="APPROVAL_GRANT_JTI_INVALID")
    return payload

def workspace_archive(project_id: str) -> bytes:
    if not PROJECT_RE.fullmatch(project_id):
        raise HTTPException(status_code=400, detail="INVALID_WORKSPACE_PROJECT_ID")
    root = WORKSPACE_ROOT
    project = (root / project_id).resolve(strict=True)
    if not project.is_dir() or not project.is_relative_to(root):
        raise HTTPException(status_code=404, detail="WORKSPACE_NOT_FOUND")
    stream = io.BytesIO()
    total_bytes = 0
    count = 0
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for current, directories, names in os.walk(project, followlinks=False):
            current_path = Path(current)
            directories[:] = sorted(name for name in directories if name not in {".git", ".venv", "__pycache__", ".ssh", ".aws", ".kube"} and not (current_path / name).is_symlink())
            names.sort()
            for name in names:
                source = current_path / name
                relative = source.relative_to(project)
                if str(relative) == ".zyrquen-command.json" or name.startswith(".env") or name in SECRET_NAMES or name.endswith(SECRET_SUFFIXES):
                    continue
                try:
                    metadata = source.lstat()
                except OSError:
                    continue
                if stat.S_ISLNK(metadata.st_mode):
                    target = os.readlink(source)
                    if os.path.isabs(target) or not (source.parent / target).resolve().is_relative_to(project):
                        continue
                    count += 1
                    if count > MAX_FILES:
                        raise HTTPException(status_code=413, detail="WORKSPACE_FILE_COUNT_LIMIT_EXCEEDED")
                    info = archive.gettarinfo(str(source), arcname=str(relative))
                    info.uid = 10001
                    info.gid = 10001
                    info.mtime = 0
                    info.uname = ""
                    info.gname = ""
                    archive.addfile(info)
                    continue
                if not stat.S_ISREG(metadata.st_mode):
                    continue
                count += 1
                total_bytes += metadata.st_size
                if count > MAX_FILES or total_bytes > MAX_SOURCE_BYTES:
                    raise HTTPException(status_code=413, detail="WORKSPACE_SOURCE_LIMIT_EXCEEDED")
                info = archive.gettarinfo(str(source), arcname=str(relative))
                info.uid = 10001
                info.gid = 10001
                info.mtime = 0
                info.uname = ""
                info.gname = ""
                info.mode &= 0o755
                with source.open("rb") as handle:
                    archive.addfile(info, handle)
    return stream.getvalue()

def command_archive(profile: str) -> bytes:
    payload = json.dumps({"profile": profile}, separators=(",", ":")).encode()
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        info = tarfile.TarInfo(".zyrquen-command.json")
        info.size = len(payload)
        info.uid = 10001
        info.gid = 10001
        info.mode = 0o600
        archive.addfile(info, io.BytesIO(payload))
    return stream.getvalue()

@APP.get("/v1/workspaces/{project_id}/snapshot")
def workspace_snapshot(project_id: str, _: None = Depends(require_worker_token)):
    if len(GRANT_SECRET) < 32:
        raise HTTPException(status_code=503, detail="WORKER_GRANT_SECRET_NOT_CONFIGURED")
    try:
        archive = workspace_archive(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="WORKSPACE_NOT_FOUND")
    snapshot_sha256 = hashlib.sha256(archive).hexdigest()
    issued_at = int(time.time())
    message = f"zyrquen-worker-snapshot-v1|{project_id}|{snapshot_sha256}|{issued_at}"
    signature = hmac.new(GRANT_SECRET.encode(), message.encode(), hashlib.sha256).hexdigest()
    return {"workspaceProjectId": project_id, "snapshotSha256": snapshot_sha256, "issuedAt": issued_at, "signature": signature}

@APP.get("/health")
def health(_: None = Depends(require_worker_token)):
    return worker_health()

@APP.post("/v1/execute")
def execute(request: ExecuteRequest, _: None = Depends(require_worker_token)):
    try:
        execution_id = str(uuid.UUID(request.executionId))
    except ValueError:
        raise HTTPException(status_code=400, detail="INVALID_EXECUTION_ID")
    health_state = worker_health()
    if health_state["state"] != "READY":
        raise HTTPException(status_code=503, detail={"code": "WORKER_LIMITS_NOT_VERIFIED", "blockers": health_state["blockers"]})
    try:
        source_archive = workspace_archive(request.workspaceProjectId)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="WORKSPACE_NOT_FOUND")
    snapshot_sha256 = hashlib.sha256(source_archive).hexdigest()
    grant = verify_grant(request.grant, request, snapshot_sha256)

    connection = replay_db()
    try:
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("INSERT INTO used_grants(jti,execution_id,consumed_at) VALUES(?,?,?)", (grant["jti"], execution_id, int(time.time())))
            connection.execute("INSERT INTO executions(execution_id,state,started_at) VALUES(?,?,?)", (execution_id, "RUNNING", int(time.time())))
            connection.commit()
        except sqlite3.IntegrityError:
            connection.rollback()
            raise HTTPException(status_code=409, detail="EXECUTION_REPLAY_REJECTED")

        client = docker.from_env(timeout=15)
        container = None
        exit_code = 125
        output = b""
        try:
            container = client.containers.create(
                image=IMAGE,
                command=[],
                entrypoint=["python3", "/opt/zyrquen/runner.py"],
                detach=True,
                runtime=RUNTIME,
                network_mode="none",
                read_only=True,
                user="10001:10001",
                working_dir="/workspace",
                mem_limit=MEMORY_BYTES,
                memswap_limit=MEMORY_BYTES,
                nano_cpus=CPU_NANOS,
                pids_limit=PIDS_LIMIT,
                cap_drop=["ALL"],
                security_opt=["no-new-privileges:true"],
                tmpfs={
                    "/workspace": "rw,nosuid,nodev,size=256m,uid=10001,gid=10001,mode=0755",
                    "/tmp": "rw,nosuid,nodev,size=64m,uid=10001,gid=10001,mode=0700",
                },
                storage_opt={"size": "512m"},
                environment={"HOME": "/tmp", "PYTHONDONTWRITEBYTECODE": "1", "npm_config_cache": "/tmp/npm"},
                labels={"zyrquen.execution_id": execution_id, "zyrquen.managed": "true"},
            )
            container.start()
            if not container.put_archive("/workspace", source_archive):
                raise RuntimeError("WORKSPACE_ARCHIVE_FAILED")
            if not container.put_archive("/workspace", command_archive(request.profile)):
                raise RuntimeError("COMMAND_ARCHIVE_FAILED")
            result = container.wait(timeout=TIMEOUT_SECONDS + 30)
            exit_code = int(result.get("StatusCode", 125))
            output = container.logs(stdout=True, stderr=True, tail=1000)[:65536]
        except Exception:
            if container is not None:
                try:
                    container.kill()
                except Exception:
                    pass
            raise
        finally:
            if container is not None:
                try:
                    container.remove(force=True)
                except Exception:
                    pass
        connection.execute("UPDATE executions SET state=?,finished_at=?,exit_code=? WHERE execution_id=?", ("COMPLETED" if exit_code == 0 else "FAILED", int(time.time()), exit_code, execution_id))
        connection.commit()
        return {
            "executionId": execution_id,
            "state": "COMPLETED" if exit_code == 0 else "FAILED",
            "exitCode": exit_code,
            "outputBytes": len(output),
            "outputSha256": hashlib.sha256(output).hexdigest(),
            "outputIncluded": False,
        }
    except HTTPException:
        raise
    except Exception:
        connection.execute("UPDATE executions SET state='FAILED',finished_at=?,exit_code=125 WHERE execution_id=?", (int(time.time()), execution_id))
        connection.commit()
        raise HTTPException(status_code=503, detail="ISOLATED_EXECUTION_FAILED")
    finally:
        connection.close()
