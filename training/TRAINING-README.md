# ZYRQUEN Native Model Training Toolkit (Background-Only)

This directory contains the isolated, reproducible Python 3 standard-library training toolkit for background Native Model development (`85M` current config, `1B` future incompatible target config).

**Boundary**: This toolkit is strictly background-only. Do not expose model names, training controls, or status indicators in the ZYRQUEN user-facing UI or production server runtime.

## Structure

- `configs/`
  - `native_85m.json` — `zyrquen-native-v1` (85M target, `background_only: true`)
  - `native_1b_target.json` — `zyrquen-native-v2` (1B future target, explicitly incompatible with 85M checkpoints)
- `datasets/manifests/`
  - `dataset-schema.json` — strict schema for verified task examples
  - `initial-manifest.json` — honest dataset readiness (`BLOCKED`: 0 real verified examples)
- `scripts/`
  - `evidence_manager.py` — SHA-256 hashing, runtime probe, atomic JSON write/read-back verification, manifest verification
  - `dataset_builder.py` — builds verified JSONL datasets; rejects unverified examples and forbidden sources
  - `dataset_validator.py` — validates schema, content hash, secrets, and Python AST syntax (no `exec()`)
  - `dataset_deduplicator.py` — exact, structural, and semantic Jaccard deduplication
  - `dataset_splitter.py` — deterministic grouped split into `train`, `replay`, `validation`, `unseen_test` with leakage checks
  - `replay_builder.py` — stratified replay selection with held-out leakage enforcement
  - `checkpoint_manager.py` — safe JSON + raw bytes checkpoints (no `pickle`), 85M ↔ 1B compatibility guard, immutable `last_known_good`, interrupted-run recovery
  - `training_runner.py` — hardware-gated runner with config SHA-256, cosine LR, precision gating, resume contract, and honest `BLOCKED` gate when `torch`/CUDA/dataset are absent
  - `evaluation_runner.py` — 9-metric task-based evaluator with baseline regression checks and rejection of loss-only improvement claims
  - `benchmark.py` — real CPU pipeline throughput/memory benchmark (`gpu_benchmark_status: BLOCKED` on CPU-only hosts)
- `tests/test_toolkit.py` — `unittest` suite covering all 10 scripts on CPU
- `evidence/` — runtime probe, CPU test log, CPU benchmark output, and verified `SHA256SUMS.txt`

## Running CPU Checks

```sh
python3 training/scripts/evidence_manager.py probe-runtime --out training/evidence/runtime-probe.json
python3 -m unittest discover -s training/tests -v
python3 training/scripts/benchmark.py --out training/evidence/cpu-benchmark.json
python3 training/scripts/training_runner.py --config training/configs/native_85m.json
```

## Safety Guarantees

- No `pickle` deserialization anywhere in checkpoints or datasets.
- No `exec()` / `eval()` of untrusted generated code; Python checks use `ast.parse` only.
- Existing `last_known_good` checkpoints are never overwritten.
- Incompatible architecture checkpoints (`zyrquen-native-v1` vs `zyrquen-native-v2`) are rejected on load/resume.
- GPU training never fakes execution or fabricates loss curves; it exits `BLOCKED` until `torch`, CUDA, and a validated real dataset are present.
- Model improvement claims cannot be accepted from training loss alone; they require task evaluation showing `IMPROVED` against a baseline.
