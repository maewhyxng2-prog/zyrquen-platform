"""Fail-closed hardened Docker sandbox verifier for real Python repair tasks.

Security invariants:
- No network access (`--network=none`)
- Read-only root filesystem (`--read-only`) + read-only workspace mount (`:ro`)
- Drops all Linux capabilities (`--cap-drop=ALL`)
- Prevents privilege escalation (`--security-opt=no-new-privileges:true`)
- Unprivileged UID/GID (`--user=65534:65534`)
- Hard CPU, memory, and PIDs caps
- Zero shell interpolation (`shell=False`)
- Never falls back to unsandboxed host execution or mock pass results.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

DIGEST_IMAGE_RE = re.compile(
    r"^[a-z0-9]+(?:[._-][a-z0-9]+)*(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*"
    r"(?::[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?@sha256:[0-9a-f]{64}$",
    re.IGNORECASE,
)
TAG_IMAGE_RE = re.compile(
    r"^[a-z0-9]+(?:[.:_-][a-z0-9]+)*(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*"
    r"(?::[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?$",
    re.IGNORECASE,
)


def validate_image_ref(image: str, *, require_digest: bool = True) -> Tuple[bool, str]:
    ref = (image or "").strip()
    if not ref:
        return False, "image_ref_empty"
    if any(ch in ref for ch in (" ", "\t", "\n", "\r", ";", "&", "|", "$", "`")):
        return False, "image_ref_invalid_chars"
    if require_digest:
        if not DIGEST_IMAGE_RE.match(ref):
            return False, "image_digest_required"
        return True, "ok"
    if DIGEST_IMAGE_RE.match(ref) or TAG_IMAGE_RE.match(ref):
        return True, "ok"
    return False, "image_ref_invalid_format"


def check_docker_sandbox(
    image: Optional[str] = None,
    *,
    require_digest: bool = True,
    timeout: int = 10,
) -> Dict[str, Any]:
    """Probe real Docker availability. Returns BLOCKED honestly when unavailable."""
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "docker_cli_not_found",
            "docker_bin": None,
            "image": image,
            "network": "none",
            "sandbox_type": "docker",
        }

    try:
        info_proc = subprocess.run(
            [docker_bin, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "docker_daemon_timeout",
            "docker_bin": docker_bin,
            "image": image,
            "network": "none",
            "sandbox_type": "docker",
        }
    except OSError as exc:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": f"docker_exec_error:{exc.errno}",
            "docker_bin": docker_bin,
            "image": image,
            "network": "none",
            "sandbox_type": "docker",
        }

    if info_proc.returncode != 0 or not info_proc.stdout.strip():
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "docker_daemon_unavailable",
            "docker_bin": docker_bin,
            "image": image,
            "network": "none",
            "sandbox_type": "docker",
            "detail": (info_proc.stderr or info_proc.stdout).strip()[:300],
        }

    server_version = info_proc.stdout.strip().splitlines()[0]

    if image is not None:
        img_ok, img_reason = validate_image_ref(image, require_digest=require_digest)
        if not img_ok:
            return {
                "ok": False,
                "status": "BLOCKED",
                "reason": img_reason,
                "docker_bin": docker_bin,
                "docker_version": server_version,
                "image": image,
                "network": "none",
                "sandbox_type": "docker",
            }
        # Confirm image exists locally (never auto-pulls over network inside strict check)
        try:
            insp = subprocess.run(
                [docker_bin, "image", "inspect", image, "--format", "{{.Id}}"],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "status": "BLOCKED",
                "reason": "docker_image_inspect_timeout",
                "docker_bin": docker_bin,
                "docker_version": server_version,
                "image": image,
                "network": "none",
                "sandbox_type": "docker",
            }
        if insp.returncode != 0:
            return {
                "ok": False,
                "status": "BLOCKED",
                "reason": "docker_image_not_present_locally",
                "docker_bin": docker_bin,
                "docker_version": server_version,
                "image": image,
                "network": "none",
                "sandbox_type": "docker",
            }

    return {
        "ok": True,
        "status": "READY",
        "reason": "docker_sandbox_ready",
        "docker_bin": docker_bin,
        "docker_version": server_version,
        "image": image,
        "network": "none",
        "sandbox_type": "docker",
    }


def build_hardened_docker_argv(
    *,
    docker_bin: str,
    image: str,
    workspace: Path,
    test_files: Sequence[str],
    memory: str = "512m",
    cpus: str = "1.0",
    pids_limit: int = 128,
    require_digest: bool = True,
) -> List[str]:
    """Build hardened `docker run` argv with network=none and least privilege."""
    img_ok, img_reason = validate_image_ref(image, require_digest=require_digest)
    if not img_ok:
        raise ValueError(f"Unsafe or unpinned Docker image ({img_reason}): {image!r}")
    if not test_files:
        raise ValueError("test_files must be non-empty")
    ws_resolved = workspace.resolve()
    if not ws_resolved.is_dir():
        raise ValueError(f"Workspace directory does not exist: {ws_resolved}")

    # Validate relative test paths (no absolute paths or traversal)
    safe_tests: List[str] = []
    for rel in test_files:
        norm = rel.replace("\\", "/").strip()
        if not norm or norm.startswith("/") or ".." in norm.split("/"):
            raise ValueError(f"Refusing unsafe test path: {rel!r}")
        safe_tests.append(norm)

    extra_pp = ["/workspace/src", "/workspace"]
    extra_pp.extend(sorted({f"/workspace/{Path(t).parent.as_posix()}" for t in safe_tests}))
    pythonpath = os.pathsep.join(extra_pp)

    # Emit JUnit XML to stdout delimited by markers so /workspace stays strictly read-only.
    pytest_driver = (
        "import os, pathlib, subprocess, sys\n"
        "xml = pathlib.Path('/tmp/zyrq_junit.xml')\n"
        "if xml.exists(): xml.unlink()\n"
        "cmd = [sys.executable, '-B', '-m', 'pytest', '-q', '-p', 'no:cacheprovider', "
        "f'--junitxml={xml}'] + sys.argv[1:]\n"
        "proc = subprocess.run(cmd)\n"
        "if xml.exists():\n"
        "    print('__ZYRQUEN_JUNIT_START__')\n"
        "    print(xml.read_text(encoding='utf-8', errors='replace'))\n"
        "    print('__ZYRQUEN_JUNIT_END__')\n"
        "sys.exit(proc.returncode)\n"
    )

    return [
        docker_bin,
        "run",
        "--rm",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--user=65534:65534",
        f"--pids-limit={int(pids_limit)}",
        f"--memory={memory}",
        f"--cpus={cpus}",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
        "-e", "HOME=/tmp",
        "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-e", "PYTHONNOUSERSITE=1",
        "-e", f"PYTHONPATH={pythonpath}",
        "-v", f"{ws_resolved}:/workspace:ro",
        "-w", "/workspace",
        image,
        "python",
        "-B",
        "-c",
        pytest_driver,
        *safe_tests,
    ]


def _extract_embedded_junit(stdout: str) -> Tuple[str, Dict[str, str], Dict[str, str], Dict[str, str]]:
    start_marker = "__ZYRQUEN_JUNIT_START__"
    end_marker = "__ZYRQUEN_JUNIT_END__"
    statuses: Dict[str, str] = {}
    msgs: Dict[str, str] = {}
    etypes: Dict[str, str] = {}
    clean_out = stdout
    if start_marker in stdout and end_marker in stdout:
        before, rest = stdout.split(start_marker, 1)
        xml_raw, after = rest.split(end_marker, 1)
        clean_out = (before + after).strip()
        try:
            root = ET.fromstring(xml_raw.strip())
            for tc in root.iter("testcase"):
                cls = tc.get("classname") or ""
                name = tc.get("name") or ""
                tid = f"{cls}::{name}" if cls else name
                failure = tc.find("failure")
                error = tc.find("error")
                skipped = tc.find("skipped")
                node = failure if failure is not None else error
                if node is not None:
                    statuses[tid] = "FAIL"
                    etypes[tid] = node.get("type") or ("failure" if failure is not None else "error")
                    msgs[tid] = ((node.get("message") or "") + "\n" + (node.text or "")).strip()
                elif skipped is not None:
                    statuses[tid] = "SKIP"
                else:
                    statuses[tid] = "PASS"
        except ET.ParseError:
            pass
    return clean_out, statuses, msgs, etypes


def run_pytest_in_docker_sandbox(
    *,
    docker_bin: str,
    image: str,
    workspace: Path,
    test_files: Sequence[str],
    timeout: int = 180,
    memory: str = "512m",
    cpus: str = "1.0",
    pids_limit: int = 128,
    require_digest: bool = True,
) -> Dict[str, Any]:
    """Execute pytest strictly inside hardened Docker sandbox (never host fallback)."""
    argv = build_hardened_docker_argv(
        docker_bin=docker_bin,
        image=image,
        workspace=workspace,
        test_files=test_files,
        memory=memory,
        cpus=cpus,
        pids_limit=pids_limit,
        require_digest=require_digest,
    )
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
        elapsed = round(time.monotonic() - t0, 3)
    except subprocess.TimeoutExpired:
        return {
            "timeout": True,
            "rc": -1,
            "elapsed_sec": timeout,
            "results": {},
            "msgs": {},
            "error_types": {},
            "log": "TIMEOUT",
            "sandbox_mode": "docker_sandbox",
            "network": "none",
            "image": image,
        }

    clean_out, statuses, msgs, etypes = _extract_embedded_junit(proc.stdout)
    return {
        "timeout": False,
        "rc": proc.returncode,
        "elapsed_sec": elapsed,
        "results": statuses,
        "msgs": msgs,
        "error_types": etypes,
        "log": (clean_out + "\n" + proc.stderr)[-4000:],
        "sandbox_mode": "docker_sandbox",
        "network": "none",
        "image": image,
    }
