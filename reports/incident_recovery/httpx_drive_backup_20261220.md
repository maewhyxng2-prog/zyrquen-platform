# HTTPX Recovery Backup Record

Date: 2026-12-20

## Preserved working copy

- Source directory: `/content/zyrquen_public_sources/httpx`
- Git metadata: present (`.git` directory confirmed)
- Project config: `pyproject.toml` present
- Drive archive: `MyDrive/ZYRQUEN_BACKUP/recovery/httpx_working_copy_20261220_114813.tar.gz`
- Archive size: 11,589,656 bytes
- Archive SHA-256: `44b37836f58a69b47efa95395d89e6259f13023321bf1858776e4bea24d0ad51`
- TAR integrity check: `tarfile.is_tarfile == True`

## Scope and limitations

This record documents the Drive backup of the HTTPX working copy. The archive itself remains in Google Drive; it has **not** been uploaded to this GitHub repository in this commit. The archive hash is recorded here to make the Drive artifact independently identifiable.

The separate path `/content/zyrquen_real_repair_sources/httpx` was absent in the inspected runtime. No test result from that missing path is claimed here. No model checkpoint or ZYRQUEN 800M weights are included in this HTTPX backup.

## Next verification

When the Drive archive is restored to a runtime, verify its SHA-256 against the value above, extract to a new directory, confirm `.git` and inspect `git log` before running tests or editing files.
