"""Resource limit clamping, process-limit helpers, and output redaction."""

from __future__ import annotations

import os
import re
import resource
from dataclasses import dataclass

DEFAULT_MAX_OUTPUT_CHARS = 8000
DEFAULT_TIMEOUT_SECONDS = 5.0
MIN_TIMEOUT_SECONDS = 0.1
MAX_TIMEOUT_SECONDS = 30.0

# Best-effort CPU & file-size limits; RLIMIT_AS is intentionally avoided by default
# because virtual address space reservations can fail unpredictably on Python/native libs.
DEFAULT_CPU_SECONDS = 5
DEFAULT_FSIZE_BYTES = 16 * 1024 * 1024  # 16 MiB max written file size

_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\b(?:sk|rk|ghp|github_pat|xox[baprs]|AIza)[A-Za-z0-9_\-]{12,}\b"),
        "[REDACTED_TOKEN]",
    ),
    (
        re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*"),
        "Bearer [REDACTED_TOKEN]",
    ),
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (
        re.compile(r"(?i)\b(?:DATABASE_URL|REDIS_URL|MONGO_URL)\s*=\s*\S+"),
        "[REDACTED_CONNECTION_STRING]",
    ),
    (
        re.compile(
            r"(?i)\b(?:password|passwd|secret|api_key|apikey|token)\s*[:=]\s*['\"]?[^\s'\";]+"
        ),
        "[REDACTED_CREDENTIAL]",
    ),
    (
        re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^:@/\s]+):([^@/\s]+)@"),
        r"\1[REDACTED_USER]:[REDACTED_PASS]@",
    ),
)


@dataclass(frozen=True)
class ResourceLimits:
    """Best-effort resource bounds for a restricted subprocess run."""

    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS
    cpu_seconds: int = DEFAULT_CPU_SECONDS
    fsize_bytes: int = DEFAULT_FSIZE_BYTES
    # Opt-in best-effort virtual memory ceiling only; never advertised as hard isolation.
    enable_best_effort_rlimit_as: bool = False
    best_effort_as_bytes: int | None = None


def clamp_timeout(timeout_seconds: float | int | None) -> float:
    """Clamp timeout into a safe positive bounded range."""
    if timeout_seconds is None:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        value = float(timeout_seconds)
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT_SECONDS
    if value != value:  # NaN guard
        return DEFAULT_TIMEOUT_SECONDS
    return max(MIN_TIMEOUT_SECONDS, min(MAX_TIMEOUT_SECONDS, value))


def build_sanitized_env(
    extra_env: dict[str, str] | None = None,
    *,
    python_path: str | None = None,
) -> dict[str, str]:
    """Build a minimal environment stripped of host secrets."""
    env: dict[str, str] = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
    }
    if python_path:
        env["PYTHONPATH"] = python_path
    if extra_env:
        for key, val in extra_env.items():
            upper = key.upper()
            if any(
                token in upper
                for token in ("SECRET", "TOKEN", "PASSWORD", "PASSWD", "KEY", "CREDENTIAL")
            ):
                continue
            env[key] = val
    return env


def apply_child_resource_limits(limits: ResourceLimits) -> None:
    """Apply best-effort process limits inside child preexec/start_new_session setup.

    Note: RLIMIT_CPU is approximate and may not stop syscalls; RLIMIT_AS is avoided
    unless explicitly opted in as a non-guaranteed best-effort hardening layer.
    """
    if hasattr(os, "setsid"):
        try:
            os.setsid()
        except OSError:
            pass

    cpu_sec = max(1, int(limits.cpu_seconds))
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_sec, cpu_sec))
    except (ValueError, OSError):
        pass

    if limits.fsize_bytes > 0:
        fsize = int(limits.fsize_bytes)
        try:
            resource.setrlimit(resource.RLIMIT_FSIZE, (fsize, fsize))
        except (ValueError, OSError):
            pass

    if limits.enable_best_effort_rlimit_as and limits.best_effort_as_bytes:
        as_limit = int(limits.best_effort_as_bytes)
        try:
            resource.setrlimit(resource.RLIMIT_AS, (as_limit, as_limit))
        except (ValueError, OSError):
            pass


def decode_and_sanitize_output(
    raw_output: bytes | str | None,
    *,
    max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS,
    redact_secrets: bool = True,
) -> str:
    """Decode bytes with replacement, redact credential-like patterns, and bound length."""
    if raw_output is None:
        text = ""
    elif isinstance(raw_output, bytes):
        text = raw_output.decode("utf-8", errors="replace")
    else:
        text = str(raw_output)

    if redact_secrets and text:
        for pattern, replacement in _REDACTION_PATTERNS:
            text = pattern.sub(replacement, text)

    limit = max(1, int(max_output_chars))
    return text[:limit].strip()
