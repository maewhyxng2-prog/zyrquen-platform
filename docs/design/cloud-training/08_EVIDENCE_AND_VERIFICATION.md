# 08 — Evidence Collection, Coding Verification & Anti-False-PASS Gate

- **Document ID:** `ZYRQUEN-CT-08`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Extends:** `apps/core/native/evaluation/engine.py`, `apps/core/native/evaluation/coding.py`, `apps/core/native/registry.py`, `python_core/v4/core/ast_validator.py`, `python_core/tool_center/sandbox.py`
- **Depends On:** `01_SYSTEM_REQUIREMENTS.md`, `02_TRAINING_PLAN_SCHEMA.md`, `06_CHECKPOINT_AND_RECOVERY.md`

---

## 1. Anti-False-PASS Governance Principle

No job, evaluation, or model version may ever be certified `PASS` based on mocked metrics, missing artifacts, CPU fallback placeholders, or unexecuted steps. If any required proof field below is missing, unverified, or fails integrity checks, the verdict **MUST** be `FAIL`, `BLOCKED`, or `NOT_RUN`.

---

## 2. Mandatory Unified `EvidenceReport` Schema (`zyrquen.cloud-evidence.v1`)

Every completed run generates an immutable JSON artifact hashed via SHA-256 (`report_sha256`) containing all 5 required evidence pillars:

### Pillar 1 — Provenance & Cryptographic SHAs
- `job_id`, `model_version`, `parent_version`
- `plan_sha256`
- `dataset_version`, `dataset_sha256`, `split_isolation_verified` (`true` across `train`, `validation`, `test`/`unseen`)
- `tokenizer_sha256`, `config_sha256`
- `checkpoint_sha256`, `checkpoint_step`

### Pillar 2 — Training & GPU Resource Telemetry (Authentic Only)
- `steps_completed` (`<= 500`), `train_loss`, `val_loss`, `perplexity`, `all_steps_finite` (`bool`)
- `training_logs_uri`, `training_logs_sha256`
- `gpu_telemetry_summary`: `gpu_model`, `avg_utilization_pct`, `peak_vram_used_mb`, `vram_total_mb`, `peak_temp_c`, `source` (`"nvml_or_nvidia_smi"`)
- `host_resources`: `peak_ram_rss_mb <= 3584`, `min_disk_free_mb >= 2048`, `cpu_threads <= 2`

### Pillar 3 — Coding Capability Evaluation Breakdown (Explicit Separation)
Resolving the gap in `apps/core/native/evaluation/coding.py` (which previously merged AST with test code and forced `device="cpu"`):
- **`exact_match`**: Exact normalized token/string match rate against held-out targets (`0.0..1.0`).
- **`syntax_accuracy`**: Percentage of generated code predictions passing `ast.parse()` without `SyntaxError` (`0.0..1.0`).
- **`ast_accuracy`**: Percentage of predictions passing full `ASTValidator.inspect()` (`valid == true AND compilable == true`, plus structural function/signature match when specified) (`0.0..1.0`).
- **`functional_accuracy`**: Percentage of predictions passing isolated execution tests inside `python_core/tool_center/sandbox.py::run_python_sandbox` (`python -I`, stripped env, zero external AI SDKs/network/shell) (`0.0..1.0`).

### Pillar 4 — Unseen & Regression Results
- **`unseen_results`**: Metrics (`exact_match`, `syntax_accuracy`, `ast_accuracy`, `functional_accuracy`, `val_loss`) measured strictly on isolated `unseen` split (`0` overlap with `train`).
- **`regression_results`**: Output of `ModelRegistry.compare_versions(base_version, candidate_version)` showing per-metric deltas vs active production / `best_6g.pt` baseline and `zero_regression: bool`.

### Pillar 5 — Reliability & Authorization Audit
- `recovery_evidence`: Array of all `RecoveryEvent` records (`0` if clean run, complete chain if cross-worker recovered).
- `tier2_approval_audit`: `approval_id`, `approved_by_user_id`, `signature_verified: true`, `consumed_at_utc`.

---

## 3. Acceptance & Promotion Eligibility Gate

A candidate model version transitions from `evaluated` to `verified` (eligible for Mobile **Approve/Reject Promotion**) **ONLY IF ALL** conditions hold simultaneously:
1. `ModelRegistry.verify(version)` passes (all artifact `.sha256` sidecars intact).
2. `ModelRegistry.check_compatibility(version)` passes (tokenizer & `ZyrquenConfig` match).
3. `split_isolation_verified == true` and `leakage_audit_status == "PASS"`.
4. `all_steps_finite == true` and `val_loss` is finite.
5. Coding metrics (`syntax_accuracy`, `ast_accuracy`, `functional_accuracy`, `exact_match`) are measured on real native CUDA/verified inference (zero external LLM calls).
6. `unseen_results` meet configured minimum thresholds and `regression_results.zero_regression == true`.
7. Complete `EvidenceReport` is sealed with `report_sha256` and attached via `ModelRegistry.attach_evaluation_evidence()`.
