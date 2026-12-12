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
        is_new = True
    except AlreadyExists:
        secret = client.get_secret(request={"name": f"{parent}/secrets/{secret_id}"})
        is_new = False
    except Exception as exc:
        # Safe diagnostics: exception metadata only; never print credentials or secret data.
        code = getattr(exc, "code", None)
        try:
            code = code() if callable(code) else code
        except Exception:
            code = None
        print("BLOCKED: unable to create or inspect Secret Manager secret.")
        print(f"ERROR_TYPE: {type(exc).__name__}")
        if code is not None:
            print(f"GOOGLE_API_CODE: {code}")
        print(f"ERROR_DETAIL: {str(exc)[:600]}")
        print("CHECK: project ID, ADC login, Secret Manager API, and roles/secretmanager.admin.")
        return 2

    if not is_new:
        try:
            versions = client.list_secret_versions(request={"parent": secret.name})
            if any(v.state == secretmanager.SecretVersion.State.ENABLED for v in versions):
                print(
                    "BLOCKED: the persistent secret already has an enabled version. "
                    "It was NOT overwritten. Reuse the existing secret and grant the "
                    "runtime Secret Accessor permission."
                )
                return 3
        except Exception:
            print("BLOCKED: unable to inspect existing secret versions; no changes made.")
            return 2

    value = secrets.token_urlsafe(48).encode("utf-8")
    try:
        version = client.add_secret_version(
            request={"parent": secret.name, "payload": {"data": value}}
        )
    except Exception:
        # Never print or persist the generated value. If no version was committed,
        # rerunning can safely retry because the container remains versionless.
        print(
            "BLOCKED: unable to add the secret version. The secret value was not "
            "displayed or saved elsewhere. Inspect Secret Manager state before retrying."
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
