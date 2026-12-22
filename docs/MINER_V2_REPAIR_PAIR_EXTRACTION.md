# Miner V2 — Real Repair Pair Extraction

## Purpose

The `extract-pairs` command extracts source text from real Git parent/commit
revisions. Each output row contains the before version, after version, a
unified diff, source hashes, commit metadata, and an explicit
`UNVERIFIED` status.

This is extraction evidence, not proof that a patch fixes a defect.

## Usage

```bash
python -m zyrquen_autonomous_miner.cli extract-pairs \
  --repo /path/to/source-repository \
  --output /path/to/repair_pairs.jsonl \
  --max-commits 100 \
  --max-file-bytes 262144
```

The command prints extraction counts and writes JSONL atomically.

## Safety and scope

- Reads committed Git objects; does not modify the source repository.
- Does not check out commits, apply patches, or execute repository code.
- Skips files that are missing on either side, too large, binary, or not UTF-8.
- Each record has `status: UNVERIFIED` and `tests_executed: false`.
- A generated diff is not a verified repair and must not be used as a
  VERIFIED training label.
- Test execution and patch correctness validation are separate future stages.
