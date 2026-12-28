from __future__ import annotations

import hashlib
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
from docker.errors import DockerException
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

APP = FastAPI(title="ZYRQUEN Isolated Worker", docs_url=None, redoc_url=None)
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
MEMORY_BYTES = 512 * 1024 * 1024
CPU_NANOS = 1_000_000_000
PIDS_LIMIT = 128
WORKSPACE_BYTES = 256 * 1024 * 1024
TIMEOUT_SECONDS = 600
MAX_FILES = 20000
MAX_SOURCE_BYTES = WORKSPACE_BYTES
SECRET_NAMES = {".env", ".env.local", ".env.production", ".npmrc", ".pypirc", "id_rsa", "id_ed25519"}
SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx")

class ExecuteRequest(BaseModel):
    executionId: str = Field(min_length=36, max_length=36)
    workspaceProjectId: str = Field(min_length=1, max_length=80)
    profile: Literal["node-test", "node-build", "python-test"]

def require_worker_token(authorization: str | None = Header(default=None)):
    if len(TOKEN) < 32:
        raise HTTPException(status_code=503, detail="WORKER_AUTH_NOT_CONFIGURED")
    supplied = authorization.removeprefix("Bearer ").strip() if authorization else ""
    import hmac
    if not hmac.compare_digest(supplied, TOKEN):
        raise HTTPException(status_code=401, detail="WORKER_AUTH_FAILED")

def replay_db() -> sqlite3.Connection:
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=FULL")
    connection.execute("CREATE TABLE IF NOT EXISTS executions (execution_id TEXT PRIMARY KEY, state TEXT NOT NULL, started_at INTEGER NOT NULL, finished_at INTEGER, exit_code INTEGER)")
    connection.commit()
    return connection

def worker_health() -> dict:
    blockers = []
    runtime_ok = False
    docker_ok = False
    try:
        info = docker.from_env(timeout=4).info()
        docker_ok = True
        runtime_ok = RUNTIME in (info.get("Runtimes") or {})
    except DockerException:
        blockers.append("DOCKER_ENGINE_UNAVAILABLE")
    if not runtime_ok:
        blockers.append("HARDENED_RUNTIME_UNAVAILABLE")
    image_ok = "@sha256:" in IMAGE
    if not image_ok:
        blockers.append("EXECUTOR_IMAGE_NOT_DIGEST_PINNED")
    disk_ok = os.getenv("WORKER_DISK_QUOTA_VERIFIED") == "true"
    if not disk_ok:
        blockers.append("HOST_DISK_QUOTA_NOT_VERIFIED")
    if len(TOKEN) < 32:
        blockers.append("WORKER_AUTH_NOT_CONFIGURED")
    resource_limits = {
        "cpu": docker_ok,
        "memory": docker_ok,
        "pids": docker_ok,
        "disk": disk_ok,
        "network": True,
        "readOnlyRootFs": True,
    }
    ready = docker_ok and runtime_ok and image_ok and disk_ok and len(TOKEN) >= 32
    return {
        "state": "READY" if ready else "BLOCKED",
        "runtime": RUNTIME if runtime_ok else None,
        "executorImagePinned": image_ok,
        "resourceLimits": resource_limits,
        "blockers": blockers,
        "executionEnabled": ready,
    }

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
            directories[:] = [name for name in directories if name not in {".git", "node_modules", ".venv", "__pycache__"} and not (current_path / name).is_symlink()]
            for name in names:
                source = current_path / name
                relative = source.relative_to(project)
                if str(relative) == ".zyrquen-command.json" or name in SECRET_NAMES or name.endswith(SECRET_SUFFIXES):
                    continue
                try:
                    metadata = source.lstat()
                except OSError:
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

    connection = replay_db()
    try:
        try:
            connection.execute("INSERT INTO executions(execution_id,state,started_at) VALUES(?,?,?)", (execution_id, "RUNNING", int(time.time())))
            connection.commit()
        except sqlite3.IntegrityError:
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
            "executionAllowed": True,
        }
    except HTTPException:
        raise
    except Exception:
        connection.execute("UPDATE executions SET state='FAILED',finished_at=?,exit_code=125 WHERE execution_id=?", (int(time.time()), execution_id))
        connection.commit()
        raise HTTPException(status_code=503, detail="ISOLATED_EXECUTION_FAILED")
    finally:
        connection.close()
