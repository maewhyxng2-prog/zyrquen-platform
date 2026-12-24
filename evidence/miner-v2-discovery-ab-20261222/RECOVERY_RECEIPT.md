# ZYRQUEN Miner V2 — Discovery A/B evidence

- Status: VERIFIED (isolated experimental implementation only)
- Source branch context: `feature/zyrquen-miner-v2`
- Source commit tested: `4b25eee65ec1da325da0740989f35f6302b8d1bc`
- Experimental patch SHA-256: `fb4787188af57ef1ec6d305864fddecbd998a1ecb4685d8ebdd5f626bd65c5f2`
- A/B report SHA-256 (local file): `703353de109119bfbf615bb1ee4e4cd2c616cdaa291956062aa081aa07010735`
- Local evidence manifest SHA-256: `7f297cd82ec8366f408a9d6060e2855d69c021f672ede0bbff89f5ee019d28f7`
- Local recovery archive: `ZYRQUEN_MINER_V2_RECOVERY_20261222_213546.tar.gz`
- Archive size: 17,382 bytes
- Archive SHA-256: `086c5a531320c2075da49d180bc79cb0216836e333f4a0dd1eece5f709ac0101`

## Measured results

| Limit | Candidates | Original median | Batch median | Speedup | Exact parity |
|---:|---:|---:|---:|---:|---|
| 100 | 67 | 3.598745923 s | 0.077060307 s | 46.7004x | PASS |
| 200 | 112 | 7.757379308 s | 0.089816231 s | 86.3695x | PASS |

Seven repetitions per limit. Regression suite: 5 passed in 0.60 s.

## Scope and safeguards

- Tests were run in an isolated copy, not in the production source tree.
- Original source was checked clean after testing; no source modification was made.
- No training-speed or model-quality improvement is claimed.
- No production integration or merge is performed by this evidence commit.
- The local compressed recovery archive is retained at the path above; this GitHub commit stores the textual report and receipt, not the binary archive or full patch contents.
