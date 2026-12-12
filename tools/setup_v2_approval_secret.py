#!/usr/bin/env python3
"""Provision the durable ZYRQUEN Tier-2 HMAC secret exactly once.

Requires Google Application Default Credentials with permission to create a
Secret Manager secret and add a secret version. Existing secrets are never
overwritten. The generated value is sent directly to Secret Manager and is
never printed, written to Drive, or committed to Git.
"""
from __future__ import annotations

import os
import secrets
import sys

SECRET_NAME = "zyrquen-approval-secret"


def main() -> int:
    project = (os.environ.get("GOOGLE_CLOUD_PROJECT") or
               os.environ.get("GCLOUD_PROJECT") or "").strip()
    if not project:
        print("BLOCKED: set GOOGLE_CLOUD_PROJECT to the intended Google Cloud project.")
        return 2

    try:
        from google.api_core.exceptions import AlreadyExists
        from google.cloud import secretmanager
    except ImportError:
        print("BLOCKED: install dependencies: pip install google-cloud-secret-manager")
        return 2

    client = secretmanager.SecretManagerServiceClient()
    parent = f"projects/{project}"
    secret_id = SECRET_NAME

    try:
        secret = client.create_secret(
            request={
                "parent": parent,
                "secret_id": secret_id,
                "secret": {
                    "replication": {"automatic": {}},
                    "labels": {"application": "zyrquen", "purpose": "tier2-approval"},
                },
            }
        )
    except AlreadyExists:
        print(
            "BLOCKED: the persistent secret already exists. It was NOT overwritten. "
            "Use its existing version and grant the runtime Secret Accessor permission."
        )
        return 3
    except Exception:
        print(
            "BLOCKED: unable to create Secret Manager secret. Check project, "
            "Secret Manager API, ADC authentication, and Secret Manager Admin permission."
        )
        return 2

    value = secrets.token_urlsafe(48).encode("utf-8")
    try:
        version = client.add_secret_version(
            request={"parent": secret.name, "payload": {"data": value}}
        )
    except Exception:
        # The secret container may exist without a version. Never print or persist
        # the generated value; an operator can safely rerun after inspecting state.
        print(
            "BLOCKED: secret container was created but adding its first version failed. "
            "No secret value was displayed or saved elsewhere. Inspect Secret Manager "
            "before retrying; do not create a replacement automatically."
        )
        return 2

    print("PASS: durable ZYRQUEN approval secret provisioned in Google Secret Manager.")
    print(f"RESOURCE: {version.name}")
    print("SECRET_VALUE: NOT DISPLAYED")
    print("NEXT: grant the Colab runtime identity roles/secretmanager.secretAccessor.")
    print("NEXT: set GOOGLE_CLOUD_PROJECT to the same project in each runtime.")
    print("The secret is persistent; runtime startup only retrieves it and never regenerates it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
