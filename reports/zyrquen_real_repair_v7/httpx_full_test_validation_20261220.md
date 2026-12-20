# HTTPX Full Test Validation — 2026-12-20

- Repository: /content/zyrquen_real_repair_sources/httpx
- Commit: e347fb5e93b91f7cf63a575f595f33db8d90fe20
- Command: pytest -c /dev/null -q tests --ignore=tests/test_utils.py --disable-warnings
- Result: 1368 passed, 9 failed, 1 skipped, 3 warnings
- Duration: 14.00 seconds
- Exit code: 1

## Failure classification
- 1 failure: test_socks_proxy — optional dependency socksio is not installed.
- 8 failures: tests/test_main.py — expected Transfer-Encoding casing differs from actual transfer-encoding casing; HTTP header names are case-insensitive.

## Evidence decision
- This run does not establish an HTTPX regression.
- Do not mark these failures as VERIFIED repair pairs.
- Require isolated before/after tests against the actual candidate commit.
- Preserve the existing validation artifacts in .zyrquen_validation/.

## Training gate
- Training dataset currently has 1 train example and 1 validation example.
- 800M training has NOT started.
- Original checkpoint must remain unchanged.
