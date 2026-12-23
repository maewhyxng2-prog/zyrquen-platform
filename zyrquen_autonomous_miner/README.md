# ZYRQUEN Autonomous Miner V2 — Core

Initial implementation of the V2 discovery and evidence foundation.

## Current capabilities

- Discovers real Git commits and source-file changes.
- Uses first-parent commit relationships.
- Generates deterministic candidate IDs.
- Keeps every discovered candidate UNVERIFIED by default.
- Writes JSONL evidence with fsync.
- Computes SHA-256 file manifests.
- Provides a bounded parallel worker utility.
- Uses Python standard library only.

## Important limitations

Discovery is not proof of a repair.
A candidate must not become VERIFIED without an audited
fail-before/pass-after test linked to the exact patch and environment.

This core does not modify source repositories, train models,
or generate synthetic repair examples.

## Test execution sandbox status

The `sandbox-preflight` command checks for candidate isolation runtimes.
It never executes project code or tests.

The command deliberately fails closed: detecting Docker, Podman, or
Bubblewrap alone does not establish a hardened execution policy. A real
execution backend, resource limits, filesystem policy, and network policy
must be implemented and verified before test execution is enabled.

`proot` is not accepted as a secure isolation runtime for this purpose.
A BLOCKED result is not a test failure; it means isolated execution is
not available or has not been configured.
