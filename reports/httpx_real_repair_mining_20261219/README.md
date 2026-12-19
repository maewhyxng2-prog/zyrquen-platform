# ZYRQUEN HTTPX Real Repair Mining

Date: 2026-12-19

## Recorded dataset status

- Total candidates: 49
- VERIFIED: 9
- UNVERIFIED: 38
- FAILED: 2
- Verified training dataset records: 9

The 9-record dataset contains only candidates marked VERIFIED
in the recorded mining output.

## Integrity

The dataset and all-candidates JSONL SHA256 values were checked
against the supplied manifest before copying.

The original miner was checked against original_miner_sha256
and copied under source/.

## Trial miner limitation

The Drive trial miner currently has SHA256:

d4f33307a302c6e6f44e3893c4490e679cdf4f74e11bc76ccb1ff1b379e5bce7

The manifest records a different trial miner SHA256:

19b1ac454337a6711595587e3bfb616bf20a6132718dfcb50dd5ee4047ee3ba8

The trial miner is therefore excluded from this evidence package.
The mismatch has not been resolved.

## Verification limitation

The status records are preserved as recorded evidence.
This import does not independently rerun HTTPX tests.
UNVERIFIED and FAILED candidates must not be treated as verified.

No model training or checkpoint modification is performed here.
