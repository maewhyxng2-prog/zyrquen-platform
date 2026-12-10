# R7 closure report (2026-12-11)
Status: R7 = PASS on checkpoints v2_exp205_b4 step12456 (sha256 c06ddf002ccd740eeda7c413abbbf2ee33bcf4b9cdefa73c07f1ed22306dcb9c) and step12556 (sha256 66fc663412d923310933f15df05c48a509a08066caf32dbae89e30706de3eb84).
NOT Champion 110056 / Candidate 130056: those files were not available (BLOCKED, files not found); the runner's champion/candidate step labels are fixed text.
Result: repairable resolved 4/4, regression_break_rate 0.0, negative abstention 1.0, leak_count 0.
Baseline 2026-12-08: 3/4 resolved, r7_worker_kwarg_mismatch failed, regression_break_rate 0.1667.
Not run: R6, hidden tests, neural patch synthesis.
Training dataset for leakage audit: nagi_v11 train.jsonl regenerated with tools/gen_nagi_v11.py, sha256 18c63f4f83a0aa0bfb9502807fdea48f7706eb9b0f77f2d5d57ad38aee1623fc (matches recorded value).
Actions: no training, no checkpoint modified, no code changed in this commit.
Evidence bundle sha256: bf9b7e44b92585ea3a0671604454335ce9261d6ddedba27fd3dc2d2e98c33571
