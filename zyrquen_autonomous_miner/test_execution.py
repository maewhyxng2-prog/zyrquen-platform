"""Fail-closed test execution in an isolated, network-disabled Docker container."""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

FORMAT = "zyrquen.miner.test_execution.v1"
MAX_TIMEOUT_SECONDS = 1800
MAX_LOG_BYTES = 2 * 1024 * 1024


class SandboxBlocked(RuntimeError):
    pass


def _validate_image(image):
    if not isinstance(image, str) or "@sha256:" not in image:
        raise SandboxBlocked("Container image must be pinned by sha256 digest")
    digest = image.rsplit("@sha256:", 1)[1]
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise SandboxBlocked("Invalid immutable image digest")
    return image


def _validate_command(command):
    if not isinstance(command, list) or not command:
        raise SandboxBlocked("Test command must be a non-empty argv list")
    if any(not isinstance(arg, str) or not arg or "\x00" in arg for arg in command):
        raise SandboxBlocked("Test command contains an invalid argument")
    return command


def _copy_workspace(source, destination):
    source = Path(source).resolve()
    if not source.is_dir():
        raise SandboxBlocked("Workspace directory does not exist")
    for item in source.rglob("*"):
        if item.is_symlink():
            raise SandboxBlocked("Workspace symlinks are not allowed")
    shutil.copytree(source, destination, symlinks=False)


def execute_tests(workspace, image, command, timeout_seconds=600):
    """Run a caller-selected argv command in Docker; fail closed otherwise."""
    image = _validate_image(image)
    command = _validate_command(command)
    if not 1 <= timeout_seconds <= MAX_TIMEOUT_SECONDS:
        raise ValueError(f"timeout_seconds must be 1..{MAX_TIMEOUT_SECONDS}")
    docker = shutil.which("docker")
    if not docker:
        raise SandboxBlocked("Docker CLI unavailable; no fallback execution permitted")
    info = subprocess.run(
        [docker, "info", "--format", "{{.ServerVersion}}"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        timeout=20, check=False,
    )
    if info.returncode or not info.stdout.strip():
        raise SandboxBlocked("Docker daemon unavailable")
    with tempfile.TemporaryDirectory(prefix="zyrquen-test-", ignore_cleanup_errors=True) as temp:
        root = Path(temp)
        mounted = root / "workspace"
        _copy_workspace(workspace, mounted)
        # Run as the workspace owner so no world-writable modes are needed and
        # files created by the tests can be cleaned up by this process.
        uid, gid = os.getuid(), os.getgid()
        if uid == 0:
            uid = gid = 65532  # never run the container as root
            for item in [mounted, *mounted.rglob("*")]:
                os.chown(item, uid, gid)
        args = [
            docker, "run", "--rm", "--network=none", "--read-only",
            "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
            "--pids-limit=128", "--memory=2g", "--memory-swap=2g",
            "--cpus=2", f"--user={uid}:{gid}", "--workdir=/workspace",
            "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=256m",
            "--mount", f"type=bind,src={mounted},dst=/workspace",
            image, *command,
        ]
        try:
            run = subprocess.run(
                args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                timeout=timeout_seconds, check=False,
            )
            raw_log = run.stdout or b""
            timed_out = False
            exit_code = run.returncode
        except subprocess.TimeoutExpired as exc:
            raw_log = exc.stdout or b""
            if isinstance(raw_log, str):
                raw_log = raw_log.encode("utf-8", errors="replace")
            timed_out = True
            exit_code = None
    truncated = len(raw_log) > MAX_LOG_BYTES
    log = raw_log[:MAX_LOG_BYTES]
    docker_start_failed = exit_code == 125
    command_not_invoked = exit_code in (126, 127)
    if timed_out:
        status = "TESTS_FAILED"
    elif docker_start_failed:
        status = "SANDBOX_START_FAILED"
    elif command_not_invoked:
        status = "TEST_COMMAND_NOT_INVOKED"
    else:
        status = "TESTS_PASSED" if exit_code == 0 else "TESTS_FAILED"

    return {
        "format": FORMAT,
        "status": status,
        "execution_allowed": True,
        "container_started": not docker_start_failed,
        "tests_executed": not (docker_start_failed or command_not_invoked) and not timed_out,
        "command_started": not (docker_start_failed or command_not_invoked) and not timed_out,
        "repair_correctness_verified": False,
        "sandbox": {
            "runtime": "docker", "network": "disabled", "read_only_root": True,
            "capabilities_dropped": "ALL", "no_new_privileges": True,
            "pids_limit": 128, "memory_limit": "2g", "cpu_limit": 2,
            "workspace_ephemeral_copy": True, "secrets_mounted": False,
            "image": image,
        },
        "command": command, "timeout_seconds": timeout_seconds,
        "timed_out": timed_out, "exit_code": exit_code,
        "log": log.decode("utf-8", errors="replace"),
        "log_truncated": truncated,
        "log_sha256": hashlib.sha256(log).hexdigest(),
        "workspace_isolated": True,
    }


def write_result(result, output):
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    data = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    with temp.open("w", encoding="utf-8") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)
    return path
