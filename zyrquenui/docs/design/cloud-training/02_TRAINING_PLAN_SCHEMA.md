# 02 — Immutable TrainingPlan Schema & Integrity Validation

- **Document ID:** `ZYRQUEN-CT-02`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Depends On:** `01_SYSTEM_REQUIREMENTS.md`
- **Used By:** `03_JOB_STATE_MACHINE.md`, `04_WORKER_PROTOCOL.md`, `08_EVIDENCE_AND_VERIFICATION.md`, `09_SECURITY_AND_AUTHORIZATION.md`

---

## 1. Purpose

The existing `PreparedTraining` object in `apps/core/training/orchestrator.py` lacks cryptographic sealing, job identity, GPU target specification, Tier-2 HMAC linkage, and expiration bounds. In the Cloud GPU architecture, **no worker may execute training without a sealed, immutable `TrainingPlan`** whose `plan_sha256` is verified by both the Control Plane and the GPU Worker.

---

## 2. Canonical `TrainingPlan` Schema (`zyrquen.training-plan.v1`)

Once validated and hashed, a `TrainingPlan` **MUST NEVER BE MUTATED**. Any parameter change requires creating a new plan with a new `job_id`, new `plan_sha256`, and a fresh Tier-2 HMAC approval.

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "ZyrquenTrainingPlanV1",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema",
    "job_id",
    "created_at_utc",
    "expires_at_utc",
    "created_by_user_id",
    "execution_target",
    "training_mode",
    "model_spec",
    "training_spec",
    "resource_limits",
    "dataset_spec",
    "tokenizer_spec",
    "checkpoint_lineage",
    "gpu_spec",
    "governance_lock",
    "plan_sha256"
  ],
  "properties": {
    "schema": { "const": "zyrquen.training-plan.v1" },
    "job_id": { "type": "string", "format": "uuid" },
    "created_at_utc": { "type": "string", "format": "date-time" },
    "expires_at_utc": { "type": "string", "format": "date-time" },
    "created_by_user_id": { "type": "string", "format": "uuid" },
    "execution_target": { "const": "cloud_gpu" },
    "training_mode": {
      "type": "string",
      "enum": ["native_pretrain", "native_sft", "coding_sft", "coding_continual_v5"]
    },
    "model_spec": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "model_type", "target_version", "vocab_size", "d_model",
        "n_layers", "n_heads", "d_ff", "max_seq_len", "tie_embeddings",
        "estimated_parameters", "config_sha256"
      ],
      "properties": {
        "model_type": { "const": "zyrquen-decoder" },
        "target_version": { "type": "string", "pattern": "^ZYRQUEN-Native-[0-9]+\\.[0-9]+\\.[0-9]+$" },
        "vocab_size": { "type": "integer", "minimum": 256, "maximum": 8192 },
        "d_model": { "type": "integer", "minimum": 16, "maximum": 1024 },
        "n_layers": { "type": "integer", "minimum": 1, "maximum": 24 },
        "n_heads": { "type": "integer", "minimum": 1, "maximum": 32 },
        "d_ff": { "type": "integer", "minimum": 32, "maximum": 4096 },
        "max_seq_len": { "type": "integer", "minimum": 16, "maximum": 256 },
        "tie_embeddings": { "type": "boolean" },
        "estimated_parameters": { "type": "integer", "minimum": 1, "maximum": 5000000 },
        "config_sha256": { "type": "string", "pattern": "^[a-f0-9]{64}$" }
      }
    },
    "training_spec": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "block_size", "batch_size", "grad_accum_steps", "max_steps",
        "warmup_steps", "lr", "min_lr", "weight_decay", "grad_clip",
        "eval_interval", "eval_batches", "checkpoint_interval", "log_interval", "seed"
      ],
      "properties": {
        "block_size": { "type": "integer", "minimum": 16, "maximum": 256 },
        "batch_size": { "type": "integer", "minimum": 1, "maximum": 4 },
        "grad_accum_steps": { "type": "integer", "minimum": 1, "maximum": 8 },
        "max_steps": { "type": "integer", "minimum": 1, "maximum": 500 },
        "warmup_steps": { "type": "integer", "minimum": 0, "maximum": 499 },
        "lr": { "type": "number", "exclusiveMinimum": 0, "maximum": 0.1 },
        "min_lr": { "type": "number", "minimum": 0, "maximum": 0.1 },
        "weight_decay": { "type": "number", "minimum": 0, "maximum": 1.0 },
        "grad_clip": { "type": "number", "exclusiveMinimum": 0, "maximum": 10.0 },
        "eval_interval": { "type": "integer", "minimum": 1, "maximum": 500 },
        "eval_batches": { "type": "integer", "minimum": 1, "maximum": 20 },
        "checkpoint_interval": { "type": "integer", "minimum": 1, "maximum": 500 },
        "log_interval": { "type": "integer", "minimum": 1, "maximum": 500 },
        "seed": { "type": "integer", "minimum": 0 }
      }
    },
    "resource_limits": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "max_cpu_threads", "ram_soft_limit_mb", "ram_hard_limit_mb",
        "disk_reserve_mb", "max_new_disk_mb", "max_checkpoints",
        "experiment_timeout_s", "loop_timeout_s"
      ],
      "properties": {
        "max_cpu_threads": { "type": "integer", "minimum": 1, "maximum": 2 },
        "ram_soft_limit_mb": { "type": "integer", "const": 3072 },
        "ram_hard_limit_mb": { "type": "integer", "const": 3584 },
        "disk_reserve_mb": { "type": "integer", "minimum": 2048 },
        "max_new_disk_mb": { "type": "integer", "maximum": 1024 },
        "max_checkpoints": { "type": "integer", "minimum": 1, "maximum": 10 },
        "experiment_timeout_s": { "type": "integer", "minimum": 60, "maximum": 1200 },
        "loop_timeout_s": { "type": "integer", "minimum": 60, "maximum": 3600 }
      }
    },
    "dataset_spec": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "dataset_version", "dataset_dir_logical", "manifest_schema",
        "content_sha256", "splits_required", "leakage_audit_passed"
      ],
      "properties": {
        "dataset_version": { "type": "string", "minLength": 1, "maxLength": 64 },
        "dataset_dir_logical": { "type": "string", "minLength": 1 },
        "manifest_schema": { "type": "string" },
        "content_sha256": { "type": "string", "pattern": "^[a-f0-9]{64}$" },
        "splits_required": {
          "type": "array",
          "items": { "type": "string", "enum": ["train", "validation", "unseen", "test", "ood"] }
        },
        "leakage_audit_passed": { "const": true }
      }
    },
    "tokenizer_spec": {
      "type": "object",
      "additionalProperties": false,
      "required": ["schema", "tokenizer_sha256"],
      "properties": {
        "schema": { "type": "string", "enum": ["zyrquen.tokenizer.v2", "byte_tokenizer.v1"] },
        "tokenizer_sha256": { "type": "string", "pattern": "^[a-f0-9]{64}$" }
      }
    },
    "checkpoint_lineage": {
      "type": "object",
      "additionalProperties": false,
      "required": ["init_mode", "parent_version", "source_checkpoint_sha256", "read_only_source"],
      "properties": {
        "init_mode": { "type": "string", "enum": ["random_init", "inherit_readonly_checkpoint", "resume_job_checkpoint"] },
        "parent_version": { "type": ["string", "null"] },
        "source_checkpoint_sha256": { "type": ["string", "null"], "pattern": "^[a-f0-9]{64}$" },
        "read_only_source": { "const": true }
      }
    },
    "gpu_spec": {
      "type": "object",
      "additionalProperties": false,
      "required": ["provider_preference", "min_vram_mb", "max_budget_usd", "allow_cpu_fallback"],
      "properties": {
        "provider_preference": { "type": "array", "items": { "type": "string" }, "minItems": 1 },
        "min_vram_mb": { "type": "integer", "minimum": 4096 },
        "max_budget_usd": { "type": "number", "exclusiveMinimum": 0, "maximum": 50.0 },
        "allow_cpu_fallback": { "const": false }
      }
    },
    "governance_lock": {
      "type": "object",
      "additionalProperties": false,
      "required": ["tier2_approval_required", "external_weights_allowed", "external_ai_api_allowed"],
      "properties": {
        "tier2_approval_required": { "const": true },
        "external_weights_allowed": { "const": false },
        "external_ai_api_allowed": { "const": false }
      }
    },
    "plan_sha256": { "type": "string", "pattern": "^[a-f0-9]{64}$" }
  }
}
```

---

## 3. Canonical `plan_sha256` Calculation

1. Construct the plan payload **without** `plan_sha256`.
2. Serialize using deterministic canonical JSON: `json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.
3. Compute `plan_sha256 = hashlib.sha256(canonical_bytes).hexdigest()`.
4. Store `plan_sha256` inside the plan, in the `cloud_training_jobs` table, and inside the `workflow_approvals.scope` string (`"cloud_train:{job_id}:{plan_sha256}:budget={max_budget_usd}"`).

---

## 4. Pre-Approval & Pre-Dispatch Validation Rules

Before a plan transitions from `CREATED` to `VALIDATED`, the Control Plane executes all checks fail-closed:
1. **Structural & Parameter Cap**: `estimated_parameters <= 5_000_000`, `d_model % n_heads == 0`, `(d_model // n_heads) % 2 == 0`, `block_size <= max_seq_len <= 256`, `batch_size <= 4`, `max_steps <= 500`, `warmup_steps < max_steps`, `min_lr <= lr`.
2. **Dataset Integrity & Split Isolation**: Runs `verify_dataset_manifest()` (`apps/core/native/dataset.py`) or `data/learn_v2/manifest.json` verification and confirms `leakage_audit_passed == true`. Symlinks and `..` path traversals fail with `BLOCKED_INTEGRITY_FAILED`.
3. **Lineage & Baseline Safety**: If `init_mode == "inherit_readonly_checkpoint"` (e.g., inheriting `/checkpoints/phase6e_loop/best_6g.pt`), `source_checkpoint_sha256` must match the read-only source file SHA-256, and target output path must be a brand-new isolated job directory (`jobs/{job_id}/checkpoints/`)—never touching `best_6g.pt` or `FROZEN_BASELINE_NAMES`.
4. **No CPU Fallback Flag**: `allow_cpu_fallback` MUST equal `false`. Any payload attempting `true` is rejected at schema validation (`422 Unprocessable Entity`).
5. **Worker Verification**: Upon claiming the job, the GPU Worker independently recomputes `plan_sha256` and refuses execution (`ABORT` + `BLOCKED_INTEGRITY_FAILED`) on any mismatch.
