"""Persistent Tier-2 approval secret loader.

Preferred local-Colab backend: a private, owner-controlled file in mounted
Google Drive. Google Secret Manager remains a supported fallback. The loader
never generates, prints, or overwrites secrets.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

SECRET_NAME = "zyrquen-approval-secret"
RESOURCE_ENV = "ZYRQUEN_APPROVAL_SECRET_RESOURCE"
SECRET_FILE_ENV = "ZYRQUEN_APPROVAL_SECRET_FILE"
DEFAULT_DRIVE_SECRET = Path("/content/drive/MyDrive/.zyrquen/approval_secret")
PROJECT_ENV_NAMES = ("GOOGLE_CLOUD_PROJECT", "GCLOUD_PROJECT")


class ApprovalSecretUnavailable(RuntimeError):
    """Raised when the persistent approval secret cannot be retrieved."""


def _secret_resource() -> str:
    explicit = os.environ.get(RESOURCE_ENV, "").strip()
    if explicit:
        if not explicit.startswith("projects/") or "/secrets/" not in explicit:
            raise ApprovalSecretUnavailable(
                f"BLOCKED: {RESOURCE_ENV} must be a Secret Manager resource name."
            )
        return explicit if "/versions/" in explicit else explicit.rstrip("/") + "/versions/latest"

    project = next((os.environ.get(k, "").strip() for k in PROJECT_ENV_NAMES
                    if os.environ.get(k, "").strip()), "")
    if not project:
        raise ApprovalSecretUnavailable(
            "BLOCKED: no Drive secret file found and Google Cloud project is not configured."
        )
    return f"projects/{project}/secrets/{SECRET_NAME}/versions/latest"


@lru_cache(maxsize=1)
def load_approval_secret() -> str:
    """Load an existing persistent secret; never create or rotate it."""
    secret_file = Path(os.environ.get(SECRET_FILE_ENV, str(DEFAULT_DRIVE_SECRET))).expanduser()
    if secret_file.is_file():
        try:
            secret = secret_file.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise ApprovalSecretUnavailable("BLOCKED: cannot read the configured Drive approval secret file.") from exc
        if len(secret) < 32:
            raise ApprovalSecretUnavailable("BLOCKED: Drive approval secret is invalid (minimum 32 characters).")
        return secret

    # Secret Manager is retained as a fallback for users who already provisioned it.
    resource = _secret_resource()
    try:
        from google.cloud import secretmanager
    except ImportError as exc:
        raise ApprovalSecretUnavailable(
            "BLOCKED: no Drive secret file and google-cloud-secret-manager is not installed."
        ) from exc
    try:
        client = secretmanager.SecretManagerServiceClient()
        response = client.access_secret_version(request={"name": resource})
        secret = response.payload.data.decode("utf-8").strip()
    except Exception as exc:
        raise ApprovalSecretUnavailable(
            "BLOCKED: unable to access the persistent ZYRQUEN approval secret. "
            "Check the Drive file or Secret Manager configuration."
        ) from exc
    if len(secret) < 32:
        raise ApprovalSecretUnavailable("BLOCKED: stored approval secret is invalid (minimum 32 characters).")
    return secret
