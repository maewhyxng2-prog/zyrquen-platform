#!/usr/bin/env python3
"""Create the persistent Colab/Drive Tier-2 approval secret exactly once.

The secret is stored only in the owner's mounted Google Drive, outside the Git
repository. It is never printed. Existing secrets are never overwritten.
Drive access is controlled by the Google account sharing permissions; this is
not equivalent to a managed cloud secret vault.
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

DEFAULT_PATH = Path("/content/drive/MyDrive/.zyrquen/approval_secret")


def main() -> int:
    path = Path(os.environ.get("ZYRQUEN_APPROVAL_SECRET_FILE", str(DEFAULT_PATH))).expanduser()
    if not Path("/content/drive/MyDrive").is_dir() and str(path).startswith("/content/drive/"):
        print("BLOCKED: mount Google Drive first in Colab.")
        return 2
    path.parent.mkdir(parents=True, exist_ok=True)
    value = secrets.token_urlsafe(48)
    try:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print("BLOCKED: approval secret already exists; it was NOT overwritten.")
        print("Use the existing secret. Do not delete or recreate it.")
        return 3
    except OSError as exc:
        print(f"BLOCKED: cannot create approval secret file ({type(exc).__name__}).")
        return 2
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(value + "\\n")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except Exception:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        print("BLOCKED: secret write failed; no secret value was displayed.")
        return 2
    print("PASS: persistent Drive approval secret created.")
    print("PATH:", path)
    print("SECRET_VALUE: NOT DISPLAYED")
    print("Keep this Drive file private. Do not share it, download it, or commit it to Git.")
    print("This file is used by both the approval issuer and the training gate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
