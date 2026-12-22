# Miner V2 Patch Validation

The `validate-pairs` command performs a bounded patch-integrity check for extracted repair pairs.

## Usage

```bash
python -m zyrquen_autonomous_miner.cli validate-pairs \
  --input /path/to/repair_pairs.jsonl \
  --output /path/to/patch_validation.jsonl \
  --timeout-seconds 10
```

For each pair, the validator:

1. Checks the recorded before/after SHA-256 values.
2. Rejects absolute paths and parent-directory traversal.
3. Writes the before-image into a fresh temporary directory.
4. Runs `git apply --check`, then applies the recorded patch in that temporary directory.
5. Compares the resulting file byte-for-byte and by SHA-256 with the recorded after-image.
6. Removes the temporary directory automatically.

No source code, project tests, setup scripts, or package hooks are executed. The source repository is not checked out or modified.

## Status semantics

- `PATCH_APPLY_VERIFIED`: the patch applies to the recorded before-image and reconstructs the recorded after-image exactly.
- `FAILED`: a hash, path, patch application, timeout, or reconstruction check failed.

This is **not** proof that the change fixes a defect. It does not run tests and never emits `VERIFIED_REPAIR`. Fail-before/pass-after test validation is a separate future stage requiring a deliberately isolated execution environment and trusted test commands.
