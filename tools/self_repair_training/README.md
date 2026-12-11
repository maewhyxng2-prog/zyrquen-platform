# ZYRQUEN Ω∞ Self-Repair Training Pack

This pack is a fail-closed implementation for mining and verifying real repair pairs. It does not turn language-model training into self-repair training by naming convention, and it never fabricates pairs, tickets, metrics, or checkpoints.

## Run locally

```bash
PYTHONPATH="$PWD:$PWD/python_core" python tools/self_repair_training/omega_pack.py readiness --context 256 --cpu
```

To mine a real repository, provide an explicit test command:

```bash
PYTHONPATH="$PWD:$PWD/python_core" python tools/self_repair_training/omega_pack.py mine /path/to/repo --test-command 'python -m pytest -q' --output artifacts/omega_verified_repair_dataset
```

A pair is included only when the parent commit fails the supplied test command and the child commit passes. Dataset splits are deterministic and duplicate leakage keys are removed. Every JSONL file and manifest has SHA-256 evidence.

## Authorization

Training requires all of the following environment variables and checks:

```text
ZYRQUEN_PR_MERGED=true
ZYRQUEN_TRAINING_TICKET=<existing approved training.execute ticket>
ZYRQUEN_ADMIN_APPROVED=true
```

The requested context must be <= 256. GPU mode requires CUDA to be available. The gate does not create tickets and does not infer approval from a branch name, a local commit, or a PR that is merely open.

The current pack deliberately returns `BLOCKED` when no dedicated repair-training backend is configured. It does not generate a fake checkpoint or fake metrics.
