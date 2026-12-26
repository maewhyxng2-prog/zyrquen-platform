"""Secret-safe GitHub & Google Drive connectors reusing existing project contracts.

Security invariants:
- Never logs, stores, prints, or returns raw tokens or secrets.
- Reuses existing read-only GitHub REST API pattern (`src/server/server_git_status.ts`)
  and Google Drive v3 API pattern (`src/lib/driveApi.ts`).
- When credentials or network are unavailable, reports `BLOCKED` honestly.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
DRIVE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{10,128}$")
SECRET_PATTERNS = (
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bya29\.[A-Za-z0-9._-]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"(?i)((?:token|secret|password|api_?key)\s*[:=]\s*['\"]?)[^\s'\",;}]{8,}"),
)


def redact_secrets(text: str) -> str:
    """Scrub tokens, API keys, and Authorization headers from logs/errors."""
    if not text:
        return ""
    out = text
    for pat in SECRET_PATTERNS:
        if pat.groups >= 1:
            out = pat.sub(r"\1[REDACTED]", out)
        else:
            out = pat.sub("[REDACTED]", out)
    return out


def get_connector_status() -> Dict[str, Any]:
    """Report read-only availability of GitHub and Google Drive without exposing secrets."""
    gh_repo = (os.environ.get("ZYRQUEN_GITHUB_REPO") or "maewhyxng2-prog/zyrquen-platform").strip()
    gh_token_present = bool((os.environ.get("GITHUB_TOKEN") or "").strip())
    drive_token_present = bool((os.environ.get("GOOGLE_DRIVE_ACCESS_TOKEN") or "").strip())
    drive_folder = (os.environ.get("ZYRQUEN_DRIVE_FOLDER_ID") or "").strip()
    return {
        "github": {
            "repo": gh_repo if REPO_SLUG_RE.match(gh_repo) else None,
            "auth_token_configured": gh_token_present,
            "mode": "read_only_metadata_only",
            "push_allowed": False,
        },
        "google_drive": {
            "access_token_configured": drive_token_present,
            "folder_id_valid": bool(DRIVE_ID_RE.match(drive_folder)) if drive_folder else False,
            "mode": "manifest_upload_opt_in",
            "status": "READY" if drive_token_present else "BLOCKED",
            "reason": None if drive_token_present else "missing_google_drive_access_token",
        },
    }


def fetch_github_repo_metadata(
    repo_slug: str,
    *,
    branch: str = "main",
    timeout: int = 8,
) -> Dict[str, Any]:
    """Read-only GitHub REST metadata check (mirrors src/server/server_git_status.ts)."""
    slug = repo_slug.strip()
    if not REPO_SLUG_RE.match(slug):
        return {"ok": False, "status": "BLOCKED", "reason": "invalid_repo_slug"}
    url = f"https://api.github.com/repos/{slug}/commits/{branch}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Zyrquen-Autonomous-Miner-v8",
    }
    token = (os.environ.get("GITHUB_TOKEN") or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        return {
            "ok": True,
            "status": "READY",
            "repo": slug,
            "branch": branch,
            "head_sha": data.get("sha"),
            "subject": ((data.get("commit") or {}).get("message") or "").split("\n")[0][:180],
        }
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": "BLOCKED", "reason": f"github_http_{exc.code}"}
    except Exception as exc:
        return {"ok": False, "status": "BLOCKED", "reason": redact_secrets(f"github_error:{type(exc).__name__}")}


def upload_manifest_to_drive(
    manifest_path: Path,
    *,
    folder_id: Optional[str] = None,
    access_token: Optional[str] = None,
    timeout: int = 15,
) -> Dict[str, Any]:
    """Upload manifest JSON to Google Drive v3 API using an existing OAuth Bearer token.

    Never writes tokens to disk, never logs token values, and fails closed to BLOCKED
    when no token is supplied.
    """
    token = (access_token or os.environ.get("GOOGLE_DRIVE_ACCESS_TOKEN") or "").strip()
    if not token:
        return {"ok": False, "status": "BLOCKED", "reason": "missing_google_drive_access_token"}
    target_folder = (folder_id or os.environ.get("ZYRQUEN_DRIVE_FOLDER_ID") or "").strip()
    if target_folder and not DRIVE_ID_RE.match(target_folder):
        return {"ok": False, "status": "BLOCKED", "reason": "invalid_drive_folder_id"}
    path = Path(manifest_path)
    if not path.is_file():
        return {"ok": False, "status": "BLOCKED", "reason": "manifest_file_missing"}

    metadata: Dict[str, Any] = {"name": path.name, "mimeType": "application/json"}
    if target_folder:
        metadata["parents"] = [target_folder]

    boundary = "zyrquen_manifest_boundary_v8"
    meta_json = json.dumps(metadata).encode("utf-8")
    file_bytes = path.read_bytes()
    body = (
        f"--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
    ).encode("utf-8") + meta_json + (
        f"\r\n--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    url = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,sha256Checksum"
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/related; boundary={boundary}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            uploaded = json.loads(resp.read().decode("utf-8", errors="replace"))
        return {
            "ok": True,
            "status": "UPLOADED",
            "file_id": uploaded.get("id"),
            "name": uploaded.get("name"),
            "sha256Checksum": uploaded.get("sha256Checksum"),
        }
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": "BLOCKED", "reason": f"drive_http_{exc.code}"}
    except Exception as exc:
        return {"ok": False, "status": "BLOCKED", "reason": redact_secrets(f"drive_error:{type(exc).__name__}")}
