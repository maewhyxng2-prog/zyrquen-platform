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

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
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
    if "<" in ref or ">" in ref:
        return False, "image_ref_placeholder_detected"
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


def check_bubblewrap_sandbox(
    python_bin: Optional[str] = None,
    *,
    timeout: int = 10,
) -> Dict[str, Any]:
    """Verify opt-in Linux Bubblewrap OS-namespace fallback with a real --unshare-net probe."""
    if not sys.platform.startswith("linux"):
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "bwrap_requires_linux",
            "sandbox_type": "bubblewrap",
            "network": "none",
        }

    bwrap_bin = shutil.which("bwrap")
    if not bwrap_bin:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "bwrap_not_found",
            "sandbox_type": "bubblewrap",
            "network": "none",
        }

    py_target = (python_bin or sys.executable).strip()
    try:
        from python_core.tool_center.bubblewrap import BubblewrapUnavailable, build_bubblewrap_argv
    except Exception as exc:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": f"bwrap_helper_import_failed:{type(exc).__name__}",
            "sandbox_type": "bubblewrap",
            "network": "none",
        }

    probe_code = (
        "import json, sys\n"
        "try:\n"
        "    import pytest\n"
        "    pv = getattr(pytest, '__version__', 'installed')\n"
        "except Exception:\n"
        "    pv = None\n"
        "print(json.dumps({'python_version': sys.version.split()[0], 'pytest_version': pv}))\n"
    )
    with tempfile.TemporaryDirectory(prefix="zyrq_bwrap_probe_") as td:
        try:
            argv = build_bubblewrap_argv([py_target, "-B", "-c", probe_code], Path(td))
        except BubblewrapUnavailable as exc:
            return {
                "ok": False,
                "status": "BLOCKED",
                "reason": f"bwrap_unavailable:{exc}",
                "sandbox_type": "bubblewrap",
                "network": "none",
            }
        try:
            proc = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "status": "BLOCKED",
                "reason": "bwrap_probe_timeout",
                "sandbox_type": "bubblewrap",
                "network": "none",
            }
        except OSError as exc:
            return {
                "ok": False,
                "status": "BLOCKED",
                "reason": f"bwrap_exec_error:{exc.errno}",
                "sandbox_type": "bubblewrap",
                "network": "none",
            }

    if proc.returncode != 0:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "bwrap_namespace_probe_failed",
            "sandbox_type": "bubblewrap",
            "network": "none",
            "detail": (proc.stderr or proc.stdout).strip()[:300],
        }

    try:
        info = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else {}
    except Exception:
        info = {}
    if not info.get("pytest_version"):
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "bwrap_pytest_missing",
            "sandbox_type": "bubblewrap",
            "network": "none",
            "python_version": info.get("python_version"),
        }

    return {
        "ok": True,
        "status": "READY_FALLBACK",
        "reason": "bwrap_sandbox_ready",
        "bwrap_bin": bwrap_bin,
        "python_version": info.get("python_version"),
        "pytest_version": info.get("pytest_version"),
        "sandbox_type": "bubblewrap",
        "network": "none",
    }


def _build_remediation(
    docker_reason: str,
    bwrap_reason: str,
    allow_bwrap_fallback: bool,
    image: Optional[str] = None,
    require_digest: bool = True,
) -> List[str]:
    tips: List[str] = []
    img_reason: Optional[str] = None
    if image is not None:
        img_ok, reason = validate_image_ref(image, require_digest=require_digest)
        if not img_ok:
            img_reason = reason
    if docker_reason == "image_ref_placeholder_detected" or img_reason == "image_ref_placeholder_detected":
        tips.append("Replace placeholder <repo>/<image>@sha256:<digest> with a real immutable image digest.")
    elif docker_reason == "image_digest_required" or img_reason == "image_digest_required":
        tips.append("Pin the Docker image with @sha256:<64-hex-digest> (or pass --allow-tag-image for non-strict checks).")
    if docker_reason == "docker_cli_not_found":
        tips.append("Install Docker (or run mining on a host/CI runner with Docker, e.g. .github/workflows/miner-v2-repair-engine.yml).")
    elif docker_reason == "docker_daemon_unavailable":
        tips.append("Start the Docker daemon and ensure the current user can access it.")
    elif docker_reason == "docker_image_not_present_locally":
        tips.append("Pull the pinned image locally before running network-isolated verification.")
    if not allow_bwrap_fallback:
        tips.append("On Linux hosts without Docker, you may explicitly opt into OS-namespace fallback check with --allow-bwrap-fallback.")
    elif bwrap_reason == "bwrap_not_found":
        tips.append("Install bubblewrap (bwrap) and pytest if using --allow-bwrap-fallback.")
    elif bwrap_reason == "bwrap_pytest_missing":
        tips.append("Install pytest in the target --python environment before using --allow-bwrap-fallback.")
    elif bwrap_reason == "bwrap_namespace_probe_failed":
        tips.append("Host kernel blocked unprivileged user/network namespaces for bwrap; use Docker or a compatible Linux host.")
    tips.append("Unsandboxed host fallback is disabled by policy; never treat unisolated runs as Docker-verified.")
    return tips


def check_sandbox_with_fallback(
    image: Optional[str] = None,
    *,
    require_digest: bool = True,
    allow_bwrap_fallback: bool = False,
    python_bin: Optional[str] = None,
    timeout: int = 10,
) -> Dict[str, Any]:
    """Fail-closed sandbox preflight: Docker first, explicit opt-in bwrap second, never host."""
    attempts: List[Dict[str, Any]] = []
    image_ref_warning: Optional[str] = None
    if image is not None:
        img_ok, img_reason = validate_image_ref(image, require_digest=require_digest)
        if not img_ok:
            image_ref_warning = img_reason

    docker_res = check_docker_sandbox(image=image, require_digest=require_digest, timeout=timeout)
    attempts.append({
        "tier": "docker_sandbox",
        "status": docker_res["status"],
        "reason": docker_res["reason"],
    })
    if docker_res["ok"]:
        return {
            **docker_res,
            "isolation_tier": "docker_sandbox",
            "fallback_used": False,
            "fallback_allowed": bool(allow_bwrap_fallback),
            "unsandboxed_host_fallback_allowed": False,
            "attempts": attempts,
            "remediation": [],
        }

    if not allow_bwrap_fallback:
        attempts.append({
            "tier": "bubblewrap_namespace",
            "status": "SKIPPED",
            "reason": "bwrap_fallback_not_enabled",
        })
        result = {
            **docker_res,
            "isolation_tier": None,
            "fallback_used": False,
            "fallback_allowed": False,
            "unsandboxed_host_fallback_allowed": False,
            "attempts": attempts,
            "remediation": _build_remediation(
                docker_res["reason"],
                "bwrap_fallback_not_enabled",
                False,
                image=image,
                require_digest=require_digest,
            ),
        }
        if image_ref_warning:
            result["image_ref_warning"] = image_ref_warning
        return result

    bwrap_res = check_bubblewrap_sandbox(python_bin=python_bin, timeout=timeout)
    attempts.append({
        "tier": "bubblewrap_namespace",
        "status": bwrap_res["status"],
        "reason": bwrap_res["reason"],
    })
    if bwrap_res["ok"]:
        return {
            **bwrap_res,
            "isolation_tier": "bubblewrap_namespace",
            "fallback_used": True,
            "fallback_allowed": True,
            "docker_block_reason": docker_res["reason"],
            "unsandboxed_host_fallback_allowed": False,
            "attempts": attempts,
            "remediation": [
                "Docker was unavailable; verified Linux Bubblewrap fallback (--unshare-net) is ready.",
                "Strict Docker-only mine-repairs still requires Docker.",
            ],
        }

    result = {
        "ok": False,
        "status": "BLOCKED",
        "reason": f"no_sandbox_available(docker={docker_res['reason']},bwrap={bwrap_res['reason']})",
        "sandbox_type": "none",
        "isolation_tier": None,
        "network": "none",
        "image": image,
        "fallback_used": False,
        "fallback_allowed": True,
        "unsandboxed_host_fallback_allowed": False,
        "attempts": attempts,
        "docker_status": docker_res,
        "bwrap_status": bwrap_res,
        "remediation": _build_remediation(
            docker_res["reason"],
            bwrap_res["reason"],
            True,
            image=image,
            require_digest=require_digest,
        ),
    }
    if image_ref_warning:
        result["image_ref_warning"] = image_ref_warning
    return result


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
