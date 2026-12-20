# HTTPX recovery and dependency-aligned test report — 2026-12-20

## Recovery integrity

- Source archive: `httpx_working_copy_20261220_114813.tar.gz`
- Archive SHA-256: `44b37836f58a69b47efa95395d89e6259f13023321bf1858776e4bea24d0ad51`
- Archive size: 11,589,656 bytes
- Archive members: 188
- Restored repository: `httpx_restore_verified_20261220/httpx` in the user's Google Drive recovery directory
- Restored upstream HEAD: `e347fb5e93b91f7cf63a575f595f33db8d90fe20`
- Upstream: `https://github.com/encode/httpx.git`
- Initial restored working tree: clean except for untracked `test`, a 54-byte OpenSSL/Python TLS secrets log. It was preserved and not committed.
- Original archive and restored source were preserved; no HTTPX source files were modified in this recovery/test sequence.

## Test run 1 — restored environment

- Environment: HTTPX 0.29.0, httpcore 1.0.9, uvicorn 0.58.0, socksio absent
- Result: 1,406 passed, 11 failed, 1 skipped, 3 warnings
- Failures: missing optional SOCKS dependency; eight CLI assertions involving `Transfer-Encoding` vs `transfer-encoding`; two logging assertions affected by Uvicorn access-log records.

## Test run 2 — dependency adjustment

The repository's `requirements.txt` specifies `uvicorn==0.38.0`; the environment was changed from uvicorn 0.58.0 to 0.38.0 and `socksio==1.0.0` was installed.

- Versions: HTTPX 0.29.0, httpcore 1.0.9, uvicorn 0.38.0, httptools 0.9.0, socksio 1.0.0
- Result: 1,407 passed, 10 failed, 1 skipped, 3 warnings
- Remaining failures:
  - Eight CLI tests: response header capitalization assertion (`transfer-encoding: chunked` observed, `Transfer-Encoding: chunked` expected).
  - Two logging tests: Uvicorn access-log records are included in captured logs alongside HTTPX records.
- The SOCKS test now passes after installing the declared optional dependency.
- Dependency alignment did not resolve the ten remaining failures. Their precise root cause has not yet been established.

## Artifacts

- Detailed first-run report: `httpx_restore_test_report_20261220.json` in Google Drive recovery directory.
- Detailed dependency-aligned report: `httpx_dependency_aligned_test_20261220.json` in Google Drive recovery directory.

## Status and next action

- Recovery archive integrity: VERIFIED.
- Source restoration: VERIFIED.
- Full test suite: NOT PASSING (1,407 passed; 10 failed; 1 skipped).
- HTTPX source patch: NOT MADE.
- No test was weakened or edited to manufacture a pass.
- Next: investigate the CLI header formatting and logging capture behavior against the exact upstream test environment; make a source change only if a reproducible HTTPX defect is demonstrated, then rerun the full suite.


## Test run 3 — backend isolation and full-suite confirmation

The fixture's Uvicorn HTTP protocol backend was changed temporarily for controlled A/B testing, then restored byte-for-byte. The test assertions and HTTPX source were not modified.

- Test environment: HTTPX 0.29.0, httpcore 1.0.9, Uvicorn 0.38.0, pytest 8.4.1, socksio 1.0.0.
- With Uvicorn `h11`: `tests/test_main.py` passed 11/11.
- With Uvicorn `httptools`: `tests/test_main.py` had 8 failures and 3 passes. All eight failures were exact-string comparisons expecting `Transfer-Encoding: chunked` while the response exposed `transfer-encoding: chunked`.
- Full suite with Uvicorn `h11`: **1,417 passed, 1 skipped, 0 failed, 3 warnings in 17.69s**.
- The three warnings are `PytestUnknownMarkWarning` for `pytest.mark.network`, because this run used `-c /dev/null` and therefore did not load the project's pytest configuration.
- Uvicorn 0.38.0 httptools implementation was inspected; it explicitly emits the lowercase byte sequence `transfer-encoding: chunked` when it selects chunked encoding.
- Fixture integrity: original and restored `tests/conftest.py` SHA-256 both `9001cddd7b9166bfc2584b09fc3b838d7e004b012d094042584717640d42bc60`.
- Final working tree remains untracked `?? test` only; this 54-byte TLS secrets log was preserved and not committed.

## Updated conclusion

- Recovery archive integrity and source restoration remain VERIFIED.
- Full HTTPX test suite is **PASS under the explicitly selected Uvicorn h11 backend**: 1,417 passed, 1 skipped, 0 failed.
- The eight CLI failures are reproducible with Uvicorn's httptools backend and are avoided with h11. This isolates the observed discrepancy to backend-dependent response header formatting in the test server environment; it does not establish an HTTPX source defect.
- No HTTPX source patch was made, no assertions were weakened, and the temporary fixture change was fully reverted.
- The passing result is conditional on the h11 backend. It must not be represented as proof that the httptools backend passes.
