# ZYRQUEN Autonomous Miner V2 — Core

Discovery and evidence foundation for mining real repository history.

## Current capabilities

- Discovers real Git commits and source-file changes.
- Extracts parent/commit source pairs and unified patches.
- Validates patch application and exact after-image reconstruction.
- Provides fail-closed Docker test execution with no network, dropped
  capabilities, read-only container root, resource limits, and an ephemeral
  workspace copy.
- Requires immutable SHA-256-pinned container images and argv-style commands.
- Writes JSONL evidence and SHA-256 manifests.

## Verification levels

1. DISCOVERY — identifies repository history; no repair claim.
2. EXTRACTION — records real before/after source pairs; unverified.
3. PATCH_APPLICATION_ONLY — patch reproduces the recorded after-image.
4. TEST_EXECUTION — a selected command ran in the isolated container.
5. REPAIR_CORRECTNESS — requires audited fail-before/pass-after evidence tied
   to the same defect, patch, repository revision, and test environment.

A passing test command alone does not establish repair correctness. The runner
does not infer test commands, install repository dependencies, mount secrets,
or execute source code on the host. Docker absence, daemon failure, mutable
image references, and unsafe workspace symlinks fail closed.

## Test execution contract

Use a digest-pinned image such as python:3.12-slim@sha256 followed by a
64-character lowercase hexadecimal digest, and an explicit argv list. The
command runs with network disabled. Choose an image that already contains the
exact test tooling and dependencies; image construction and dependency
provenance must be audited separately.

This core does not modify source repositories, train models,
or generate synthetic repair examples through the discovery commands.

## Sandbox preflight

The `sandbox-preflight` command checks for candidate isolation runtimes.
It never executes project code or tests. Detecting Docker, Podman, or
Bubblewrap alone does not establish a hardened execution policy.

`proot` is not accepted as a secure isolation runtime for this purpose.
A BLOCKED result is not a test failure; it means isolated execution is
not available or has not been configured.
