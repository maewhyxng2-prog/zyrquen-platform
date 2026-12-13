"""Persistent Tier-2 approval secret loader backed by Google Secret Manager.

The secret is provisioned once by tools/setup_v2_approval_secret.py and then
retrieved by both the approval issuer and training gate. No ephemeral fallback
or automatic key generation is permitted at runtime.
"""
from __future__ import annotations

import os
from functools import lru_cache

SECRET_NAME = "zyrquen-approval-secret"
RESOURCE_ENV = "ZYRQUEN_APPROVAL_SECRET_RESOURCE"
PROJECT_ENV_NAMES = ("GOOGLE_CLOUD_PROJECT", "GCLOUD_PROJECT")


class ApprovalSecretUnavailable(RuntimeError):
    """Raised when the persistent approval secret cannot be retrieved."""


def _secret_resource() -> str:
    explicit = os.environ.get(RESOURCE_ENV, "").strip()
    if explicit:
        if not explicit.startswith("projects/") or "/secrets/" not in explicit:
            raise ApprovalSecretUnavailable(
                f"BLOCKED: {RESOURCE_ENV} must be a Secret Manager resource name "
                "like projects/PROJECT_ID/secrets/zyrquen-approval-secret/versions/latest."
            )
        return explicit if "/versions/" in explicit else explicit.rstrip("/") + "/versions/latest"

    project = next((os.environ.get(k, "").strip() for k in PROJECT_ENV_NAMES
                    if os.environ.get(k, "").strip()), "")
    if not project:
        raise ApprovalSecretUnavailable(
            "BLOCKED: Google Cloud project is not configured. Set GOOGLE_CLOUD_PROJECT "
            "and grant this runtime Secret Manager Secret Accessor permission. "
            "No temporary secret will be generated."
        )
    return f"projects/{project}/secrets/{SECRET_NAME}/versions/latest"


@lru_cache(maxsize=1)
def load_approval_secret() -> str:
    """Load the same durable secret on every runtime; never create or rotate it."""
    env_secret = os.environ.get("ZYRQUEN_APPROVAL_SECRET", "").strip()
    if env_secret:
        return env_secret
    resource = _secret_resource()
    try:
        from google.cloud import secretmanager
    except ImportError as exc:
        raise ApprovalSecretUnavailable(
            "BLOCKED: google-cloud-secret-manager is not installed. "
            "Install it with: pip install google-cloud-secret-manager"
        ) from exc

    try:
        client = secretmanager.SecretManagerServiceClient()
        response = client.access_secret_version(request={"name": resource})
        secret = response.payload.data.decode("utf-8").strip()
    except Exception as exc:
        # Do not expose provider response payloads or secret material.
        raise ApprovalSecretUnavailable(
            "BLOCKED: unable to access the persistent ZYRQUEN approval secret "
            "in Google Secret Manager. Check ADC authentication, project, API, "
            "resource name, and Secret Manager Secret Accessor permission."
        ) from exc

    if len(secret) < 32:
        raise ApprovalSecretUnavailable(
            "BLOCKED: stored approval secret is invalid (minimum 32 characters)."
        )
    return secret
