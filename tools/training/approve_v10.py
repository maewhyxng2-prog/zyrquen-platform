#!/usr/bin/env python3
"""Legacy V10 approval helper — intentionally disabled.

This historical script embedded a development HMAC secret and attempted to
approve Tier-2 workflow records directly. It is not an authorized approval
surface. Use the authenticated platform approval flow and its configured
secret provider; never approve tickets from a local helper script.
"""

from __future__ import annotations

import sys


def main() -> int:
    message = (
        "BLOCKED: LEGACY_V10_APPROVAL_HELPER_DISABLED. "
        "No approval was created, signed, or consumed. "
        "Use the authenticated Tier-2 approval workflow."
    )
    print(message, file=sys.stderr)
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
