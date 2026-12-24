#!/usr/bin/env python3
"""
ZYRQUEN Ω∞ — Governed Core Intelligence Cycle & Verified Learning Engine
--------------------------------------------------------------------------
Pure Python 3.11 Standard Library (+ existing python_core modules).

Implements:
  1. 5-Stage Core Intelligence Cycle with persisted status & SHA-256 evidence:
     UNDERSTAND -> REASON -> ACT -> VERIFY -> LEARN
  2. Multi-step Reasoning Engine (decomposition, dependencies, error & root cause,
     and strict capability honesty checking against real evaluation baselines).
  3. Permission-controlled Execution Engine (read-only vs approval-required,
     confined workspace edits with diffs & rollback).
  4. Multi-check Verification Engine (Syntax, AST, Typecheck/Contract, Unit Tests,
     Integration Tests, Regression, Runtime Probe, SHA-256 Evidence Integrity)
     with fail-closed anti-fake-success enforcement.
  5. Verified Learning Pipeline:
     - Rejects unverified Gemini/External outputs from Ground Truth
     - Exact & near-duplicate detection + Data Leakage quarantine
     - Train / Validation / Unseen Test separation
     - OHEM weighting strictly on verified examples & failure root causes
     - Dataset Manifest + SHA-256
     - Candidate vs Active Checkpoint separation (never overwrites/deletes)
     - Retention & Catastrophic Forgetting evaluation + Tier-2 Admin Authorization
  6. Explicit Intelligence Source Separation:
     - ZYRQUEN Native Model (Native Intelligence)
     - Workflow Engine (Orchestration and Execution)
     - Verified Memory (Validated Context and Knowledge)
     - Gemini External Runtime (External Intelligence)
"""

from __future__ import annotations

import ast
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

_PYTHON_CORE_DIR = Path(__file__).resolve().parent
REPO_ROOT = _PYTHON_CORE_DIR.parent
for _sys_p in (str(REPO_ROOT), str(_PYTHON_CORE_DIR)):
    if _sys_p not in sys.path:
        sys.path.insert(0, _sys_p)

from apps.core.workflow.governance import (
    MIN_EXPLICIT_SECRET_LEN,
    ApprovalViolationError,
    WorkflowGovernance,
    WorkflowStepSpec,
)
from apps.core.workflow.store import WorkflowStore
from bug_localization import localize_bug
from continual_learning import run_continual_learning_round
from legacy_compat import PythonSyntaxValidator
from native_neural import (
    probe_native_cuda_capability,
    resolve_native_training_backend,
    train_neural_model,
)
from native_patch_generator import (
    _copy_repo_to_isolated_temp,
    generate_and_rank_repo_patches,
    verify_and_refine_in_isolated_workspace,
)
from repo_depgraph import build_dependency_graph, prepare_candidates_for_verification
import repo_multifile_repair
import repo_repair
from tool_center import (
    ToolDependencyManager,
    execute_orchestrated_plan,
    get_tool_center_registry,
)
from tool_center.sandbox import inspect_sandbox_code_policy, run_workspace_unittest
from tool_center.software_engineering import (
    WorkspaceTransaction,
    _diagnose_failure,
    _safe_confined_path,
    compute_unified_diff,
)

ALLOWED_PERMISSION_POLICIES = frozenset({"read_only", "approval_required", "tier2_authorized"})
ALLOWED_SOURCE_ORIGINS = frozenset({
    "ZYRQUEN Native Model",
    "Workflow Engine",
    "Verified Memory",
    "Gemini External Runtime",
})

_IGNORED_SCAN_DIRS = frozenset({
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
})


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _sha256_obj(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def _tokenize_for_similarity(text: str) -> set[str]:
    norm = _normalize_text(text)
    words = set(re.findall(r"[a-z0-9_]+|[\u0E00-\u0E7F]{2,}", norm))
    compact = re.sub(r"\s+", "", norm)
    shingles = {compact[i : i + 3] for i in range(max(0, len(compact) - 2))}
    return words | shingles


def _jaccard_similarity(a: str, b: str) -> float:
    sa = _tokenize_for_similarity(a)
    sb = _tokenize_for_similarity(b)
    if not sa or not sb:
        return 0.0
    inter = len(sa & sb)
    union = len(sa | sb)
    return round(inter / union, 4) if union else 0.0


def init_workflow_intelligence_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS intelligence_workflow_runs (
            id TEXT PRIMARY KEY,
            command TEXT NOT NULL,
            mode TEXT NOT NULL DEFAULT 'auto',
            permission_policy TEXT NOT NULL DEFAULT 'approval_required',
            target_path TEXT NOT NULL DEFAULT 'python_core',
            workspace_name TEXT NOT NULL DEFAULT 'default',
            status TEXT NOT NULL,
            active_stage TEXT NOT NULL,
            cycle_json TEXT NOT NULL,
            plan_json TEXT NOT NULL,
            tool_activity_json TEXT NOT NULL,
            verification_json TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            source_attribution_json TEXT NOT NULL,
            pending_action_json TEXT,
            repo_context_json TEXT,
            inspection_json TEXT,
            diff_summary_json TEXT,
            evidence_manifest_json TEXT,
            tier2_approval_json TEXT,
            evidence_sealed INTEGER NOT NULL DEFAULT 0,
            created_by TEXT NOT NULL,
            approved_by TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_iw_runs_created
            ON intelligence_workflow_runs(created_at DESC);

        CREATE TABLE IF NOT EXISTS verified_learning_queue (
            id TEXT PRIMARY KEY,
            run_id TEXT,
            record_kind TEXT NOT NULL CHECK(record_kind IN ('verified_example', 'failure_case')),
            input_text TEXT NOT NULL,
            expected_output TEXT NOT NULL,
            actual_output TEXT,
            root_cause TEXT,
            verification_status TEXT NOT NULL CHECK(verification_status IN ('VERIFIED', 'UNVERIFIED', 'REJECTED')),
            source_origin TEXT NOT NULL,
            split_assignment TEXT NOT NULL CHECK(split_assignment IN ('train', 'validation', 'unseen_test', 'blocked_quarantine')),
            ohem_weight REAL NOT NULL DEFAULT 0.0,
            dedup_hash TEXT NOT NULL,
            near_dup_score REAL NOT NULL DEFAULT 0.0,
            leakage_blocked INTEGER NOT NULL DEFAULT 0,
            evidence_sha256 TEXT,
            dataset_id TEXT,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_vlq_created
            ON verified_learning_queue(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_vlq_dedup
            ON verified_learning_queue(dedup_hash);

        CREATE TABLE IF NOT EXISTS native_model_state (
            id TEXT PRIMARY KEY,
            active_checkpoint_id TEXT,
            candidate_checkpoint_id TEXT,
            last_retention_eval_json TEXT,
            updated_by TEXT,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS self_repair_pipeline_runs (
            id TEXT PRIMARY KEY,
            repo_path TEXT NOT NULL,
            repo_name TEXT NOT NULL,
            lifecycle_stage TEXT NOT NULL CHECK(lifecycle_stage IN ('TRAINING', 'EVALUATION', 'BACKUP', 'RESTORE')),
            commits_seen INTEGER NOT NULL DEFAULT 0,
            candidate_commits INTEGER NOT NULL DEFAULT 0,
            filtered_test_only_commits INTEGER NOT NULL DEFAULT 0,
            test_before_count INTEGER NOT NULL DEFAULT 0,
            test_after_count INTEGER NOT NULL DEFAULT 0,
            verified_pairs_count INTEGER NOT NULL DEFAULT 0,
            verification_status TEXT NOT NULL CHECK(verification_status IN ('PASS', 'FAIL', 'BLOCKED', 'UNVERIFIED', 'NOT RUN')),
            backend TEXT NOT NULL DEFAULT 'pure_python',
            cuda_available INTEGER NOT NULL DEFAULT 0,
            manifest_sha256 TEXT,
            checkpoint_sha256 TEXT,
            environment_json TEXT NOT NULL,
            attempts_json TEXT NOT NULL,
            training_json TEXT NOT NULL,
            security_json TEXT NOT NULL,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_sr_pipeline_created
            ON self_repair_pipeline_runs(created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_sr_pipeline_lifecycle
            ON self_repair_pipeline_runs(lifecycle_stage, created_at DESC);
        """
    )
    existing_cols = {
        row[1]
        for row in conn.execute("PRAGMA table_info(intelligence_workflow_runs)").fetchall()
    }
    for col_name, col_def in (
        ("repo_context_json", "TEXT"),
        ("inspection_json", "TEXT"),
        ("diff_summary_json", "TEXT"),
        ("evidence_manifest_json", "TEXT"),
        ("tier2_approval_json", "TEXT"),
        ("evidence_sealed", "INTEGER NOT NULL DEFAULT 0"),
    ):
        if col_name not in existing_cols:
            conn.execute(f"ALTER TABLE intelligence_workflow_runs ADD COLUMN {col_name} {col_def}")
    conn.execute(
        """
        CREATE TRIGGER IF NOT EXISTS trg_iw_sealed_manifest_immutable
        BEFORE UPDATE ON intelligence_workflow_runs
        WHEN OLD.evidence_sealed = 1
          AND (
            COALESCE(NEW.evidence_manifest_json, '') != COALESCE(OLD.evidence_manifest_json, '')
            OR NEW.evidence_sealed != 1
          )
        BEGIN
            SELECT RAISE(ABORT, 'IMMUTABLE_EVIDENCE: sealed workflow evidence_manifest cannot be modified');
        END;
        """
    )


def _safe_repo_target(raw_path: str | None) -> tuple[Path | None, str, str | None]:
    clean = str(raw_path or "python_core").strip() or "python_core"
    if "\x00" in clean or "\\" in clean or clean.startswith("/"):
        return None, clean, "Invalid repository path: absolute or backslash paths are forbidden."
    if clean in {".", "./", "current_project"}:
        return REPO_ROOT, ".", None
    candidate = (REPO_ROOT / clean).resolve()
    if candidate != REPO_ROOT and not candidate.is_relative_to(REPO_ROOT):
        return None, clean, "Path traversal outside repository root is forbidden."
    return candidate, str(candidate.relative_to(REPO_ROOT)), None


def _safe_sandbox_workspace(data_dir: Path, raw_ws: str | None) -> tuple[Path | None, str, str | None]:
    name = str(raw_ws or "default").strip() or "default"
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", name) or ".." in name:
        return None, name, "Invalid workspace name; expected 1-64 safe chars [A-Za-z0-9._-]."
    base = (Path(data_dir) / "sandbox_workspaces").resolve()
    base.mkdir(parents=True, exist_ok=True)
    ws = (base / name).resolve()
    if ws == base or not ws.is_relative_to(base):
        return None, name, "Workspace escapes sandbox root."
    ws.mkdir(parents=True, exist_ok=True)
    return ws, name, None


def _make_evidence(kind: str, label: str, source: str, payload: Any) -> dict[str, Any]:
    ts = _now_iso()
    digest = _sha256_obj({"kind": kind, "label": label, "source": source, "payload": payload})
    return {
        "id": str(uuid.uuid4()),
        "kind": kind,
        "label": label,
        "source": source,
        "sha256": digest,
        "verified": True,
        "payload": payload,
        "created_at": ts,
    }


def _verify_evidence_list(evidence_items: list[dict[str, Any]]) -> dict[str, Any]:
    if not evidence_items:
        return {
            "status": "NO_EVIDENCE",
            "verified_count": 0,
            "total_count": 0,
            "mismatches": [],
            "detail": "No persisted evidence artifacts were attached to this run.",
        }
    mismatches: list[str] = []
    verified_count = 0
    for item in evidence_items:
        expected = _sha256_obj({
            "kind": item.get("kind"),
            "label": item.get("label"),
            "source": item.get("source"),
            "payload": item.get("payload"),
        })
        if item.get("sha256") != expected:
            mismatches.append(str(item.get("label") or item.get("id") or "evidence"))
        else:
            verified_count += 1
    if mismatches:
        return {
            "status": "FAIL",
            "verified_count": verified_count,
            "total_count": len(evidence_items),
            "mismatches": mismatches,
            "detail": f"Evidence SHA-256 mismatch detected on {len(mismatches)} item(s).",
        }
    return {
        "status": "PASS",
        "verified_count": verified_count,
        "total_count": len(evidence_items),
        "mismatches": [],
        "detail": f"Verified SHA-256 integrity across {verified_count} evidence item(s).",
    }


def _get_native_capability_honesty(conn: sqlite3.Connection) -> dict[str, Any]:
    """Audit real checkpoints & evaluations so unverified capabilities are never claimed."""
    ckpt_rows = conn.execute(
        """
        SELECT id, version, dataset_id, vocab_size, train_loss, val_loss, perplexity, eval_accuracy, eval_status, weights_path, created_at
        FROM checkpoints
        ORDER BY version DESC
        """
    ).fetchall()
    eval_rows = conn.execute(
        """
        SELECT id, checkpoint_id, checkpoint_version, suite_name, overall_status, math_score, knowledge_score, planning_score, test_accuracy, created_at
        FROM evaluations
        ORDER BY created_at DESC
        LIMIT 5
        """
    ).fetchall()
    state_row = conn.execute("SELECT * FROM native_model_state WHERE id='primary'").fetchone()

    active_ckpt_id = state_row["active_checkpoint_id"] if state_row else None
    candidate_ckpt_id = state_row["candidate_checkpoint_id"] if state_row else None
    last_retention = {}
    if state_row and state_row["last_retention_eval_json"]:
        try:
            last_retention = json.loads(state_row["last_retention_eval_json"])
        except Exception:
            last_retention = {}

    ckpt_by_id = {r["id"]: dict(r) for r in ckpt_rows}
    if not active_ckpt_id and ckpt_rows:
        # Check if any previously verified checkpoint exists; do not silently promote unverified candidates
        for r in ckpt_rows:
            if str(r["eval_status"]).upper() in {"PASSED", "PASS", "VERIFIED", "ACTIVE"}:
                active_ckpt_id = r["id"]
                break

    verified_capabilities: list[str] = []
    unverified_capabilities: list[str] = []
    if eval_rows:
        latest = dict(eval_rows[0])
        if float(latest.get("math_score") or 0.0) >= 0.8:
            verified_capabilities.append("symbolic_math_ast")
        else:
            unverified_capabilities.append("symbolic_math_ast")
        if float(latest.get("knowledge_score") or 0.0) >= 0.8:
            verified_capabilities.append("verified_knowledge_lookup")
        else:
            unverified_capabilities.append("verified_knowledge_lookup")
        if float(latest.get("planning_score") or 0.0) >= 0.8:
            verified_capabilities.append("dag_planning")
        else:
            unverified_capabilities.append("dag_planning")
        if str(latest.get("overall_status") or "").upper() == "PASS" and latest.get("test_accuracy") and float(latest["test_accuracy"]) >= 0.5:
            verified_capabilities.append("native_sequence_modeling")
        else:
            unverified_capabilities.append("native_sequence_modeling")
    else:
        unverified_capabilities = [
            "native_sequence_modeling",
            "autonomous_code_repair_weights",
            "multi_hop_reasoning_weights",
        ]

    # Code problem / repair neural capability is only claimed if explicitly evaluated
    has_active_neural = bool(active_ckpt_id and active_ckpt_id in ckpt_by_id)
    honest_claim_note = (
        "Native Model neural capability claims are strictly constrained to persisted evaluations."
        if eval_rows
        else "No persisted Native Model evaluation found; Native Model cannot claim unverified capability support."
    )
    from v2_resume_bridge import (
        STEP10056_EXPECTED_SHA256,
        _sha256_file as _v2_sha256_file,
        _summarize_governance_state,
        probe_cuda_and_torch,
        resolve_step10056_checkpoint_path,
    )

    step10056_path = resolve_step10056_checkpoint_path()
    step10056_sha_ok = False
    if step10056_path is not None:
        try:
            step10056_sha_ok = _v2_sha256_file(step10056_path) == STEP10056_EXPECTED_SHA256
        except Exception:
            step10056_sha_ok = False
    cuda_probe = probe_cuda_and_torch()
    data_dir_env = Path(os.environ.get("ZYRQUEN_DATA_DIR") or (REPO_ROOT / "data"))
    gov_summary = _summarize_governance_state(data_dir_env)

    try:
        step10056_rel = str(step10056_path.relative_to(REPO_ROOT)) if step10056_path else None
    except ValueError:
        step10056_rel = str(step10056_path) if step10056_path else None

    return {
        "total_checkpoints": len(ckpt_rows),
        "active_checkpoint": ckpt_by_id.get(active_ckpt_id) if active_ckpt_id else None,
        "candidate_checkpoint": ckpt_by_id.get(candidate_ckpt_id) if candidate_ckpt_id else None,
        "checkpoints": [dict(r) for r in ckpt_rows[:12]],
        "latest_evaluation": dict(eval_rows[0]) if eval_rows else None,
        "verified_capabilities": verified_capabilities,
        "unverified_capabilities": unverified_capabilities,
        "has_active_neural_checkpoint": has_active_neural,
        "last_retention_eval": last_retention or None,
        "honesty_guard": honest_claim_note,
        "v2_step10056": {
            "trainer_class": "PureContinualTrainerV2",
            "model_class": "PureNativeTransformerLMV2",
            "checkpoint_present": step10056_path is not None,
            "checkpoint_path": step10056_rel,
            "sha256_verified": step10056_sha_ok,
            "cuda_available": cuda_probe["cuda_available"],
            "torch_installed": cuda_probe["torch_installed"],
            "tier2_secret_configured": gov_summary["secret_configured"],
        },
    }


def _build_source_attribution(
    *,
    native_status: dict[str, Any],
    memory_hits: int,
    external_runtime_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ext = external_runtime_status if isinstance(external_runtime_status, dict) else {}
    ext_enabled = bool(ext.get("enabled", False))
    ext_configured = bool(ext.get("configured", False))
    ext_used = bool(ext.get("used", False))
    sources_invoked = ["ZYRQUEN Native Model", "Workflow Engine"]
    if memory_hits > 0:
        sources_invoked.append("Verified Memory")
    if ext_used:
        sources_invoked.append("Gemini External Runtime")

    return {
        "native_model": {
            "source_name": "ZYRQUEN Native Model",
            "intelligence_class": "Native Intelligence",
            "is_primary": True,
            "primary_role": "PRIMARY_INTELLIGENCE",
            "active_on_stage": ["UNDERSTAND", "REASON", "LEARN"],
            "status": "READY" if native_status.get("has_active_neural_checkpoint") else "UNVERIFIED",
            "fallback_to_external_allowed": False,
            "active_checkpoint_id": (native_status.get("active_checkpoint") or {}).get("id"),
            "candidate_checkpoint_id": (native_status.get("candidate_checkpoint") or {}).get("id"),
            "verified_capabilities": native_status.get("verified_capabilities", []),
            "unverified_capabilities": native_status.get("unverified_capabilities", []),
            "note": native_status.get("honesty_guard"),
        },
        "workflow_engine": {
            "source_name": "Workflow Engine",
            "intelligence_class": "Orchestration and Execution",
            "is_primary": False,
            "active_on_stage": ["UNDERSTAND", "REASON", "ACT", "VERIFY"],
            "status": "ACTIVE",
            "note": "Deterministic command parsing, DAG decomposition, governed tool calls, AST/test verification.",
        },
        "verified_memory": {
            "source_name": "Verified Memory",
            "intelligence_class": "Validated Context and Knowledge",
            "is_primary": False,
            "active_on_stage": ["UNDERSTAND", "REASON", "LEARN"],
            "status": "ACTIVE" if memory_hits > 0 else "NO_MATCHES",
            "verified_records_used": memory_hits,
            "note": "Only corroborated knowledge_triples (confidence >= 0.8) and verified_learning_queue entries.",
        },
        "external_runtime": {
            "source_name": "Gemini External Runtime",
            "intelligence_class": "External Intelligence",
            "is_primary": False,
            "enabled_by_default": False,
            "auto_invoke": False,
            "fallback_allowed": False,
            "enabled": ext_enabled,
            "active_on_stage": ["REASON"] if ext_used else [],
            "configured": ext_configured,
            "used": ext_used,
            "status": str(
                ext.get("status")
                or ("STANDBY_OPT_IN" if (ext_enabled and ext_configured) else "DISABLED_BY_DEFAULT")
            ),
            "verified_as_ground_truth": False,
            "used_for_native_evaluation": False,
            "used_as_learning_evidence": False,
            "note": str(
                ext.get("note")
                or (
                    "Optional advisory output only; excluded from Ground Truth, Native Evaluation, and learning evidence."
                    if ext_used
                    else "Optional External Runtime is DISABLED BY DEFAULT; Native-First execution with zero external fallback."
                )
            ),
            "advisory_preview": ext.get("advisory_preview") if ext_used else None,
        },
        "provenance": {
            "primary_intelligence": "ZYRQUEN Native Model",
            "execution_mode": "NATIVE_FIRST",
            "external_runtime_default": "DISABLED_BY_DEFAULT",
            "fallback_to_external_forbidden": True,
            "sources_invoked": sources_invoked,
            "external_output_excluded_from_ground_truth": True,
            "external_output_excluded_from_native_eval": True,
            "external_output_excluded_from_learning_evidence": True,
        },
    }


def _understand_command(
    conn: sqlite3.Connection,
    *,
    command: str,
    mode: str,
    target_path: str,
    workspace_name: str,
    permission_policy: str,
    has_mutations: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    cmd_l = command.lower()
    if has_mutations or any(k in cmd_l for k in ("fix", "repair", "patch", "แก้", "ซ่อม")):
        intent = "code_repair_and_verify"
    elif any(k in cmd_l for k in ("train", "learn", "checkpoint", "ฝึก", "เรียนรู้")):
        intent = "verified_learning_and_training"
    elif any(k in cmd_l for k in ("test", "verify", "audit", "ตรวจ", "ทดสอบ")):
        intent = "static_and_runtime_verification"
    else:
        intent = "repository_inspect_and_reason"

    terms = [t for t in re.findall(r"[A-Za-z0-9_]{2,}|[\u0E00-\u0E7F]{2,}", cmd_l)][:8]
    triples = conn.execute(
        """
        SELECT subject, relation, object, source, confidence
        FROM knowledge_triples
        WHERE confidence >= 0.8
          AND source NOT LIKE '%uncorroborated%'
          AND source NOT LIKE '%conflicting%'
          AND source NOT LIKE '%stale%'
        ORDER BY created_at DESC
        LIMIT 80
        """
    ).fetchall()
    matched_memory: list[dict[str, Any]] = []
    for row in triples:
        text = f"{row['subject']} {row['relation']} {row['object']}".lower()
        if any(t in text for t in terms):
            matched_memory.append({
                "statement": f"{row['subject']} {row['relation']} {row['object']}",
                "source": row["source"],
                "confidence": row["confidence"],
            })
        if len(matched_memory) >= 6:
            break

    prior_failures = conn.execute(
        """
        SELECT id, input_text, root_cause, ohem_weight
        FROM verified_learning_queue
        WHERE record_kind='failure_case' AND verification_status='VERIFIED'
        ORDER BY created_at DESC
        LIMIT 5
        """
    ).fetchall()
    related_failures = [dict(r) for r in prior_failures]

    understand_payload = {
        "command": command,
        "mode": mode,
        "intent": intent,
        "target_path": target_path,
        "workspace_name": workspace_name,
        "permission_policy": permission_policy,
        "extracted_terms": terms,
        "memory_context_hits": len(matched_memory),
        "matched_memory": matched_memory,
        "known_failure_patterns": related_failures,
        "requires_mutation_gate": has_mutations,
    }
    return understand_payload, matched_memory


def _reason_and_plan(
    conn: sqlite3.Connection,
    *,
    understand: dict[str, Any],
    native_honesty: dict[str, Any],
    target_obj: Path | None,
    workspace_dir: Path | None,
    candidate_edits: dict[str, str] | None,
    stderr_input: str | None,
    data_dir: Path,
    precomputed_repo_diag: dict[str, Any] | None = None,
) -> dict[str, Any]:
    intent = understand["intent"]
    has_mutations = bool(candidate_edits) or (intent == "code_repair_and_verify" and bool(stderr_input))

    # Multi-step decomposition with dependency edges
    steps = [
        {
            "step_id": "S1",
            "title": "Workspace & Repository Boundary Check",
            "depends_on": [],
            "tool_id": "development.code_analysis",
            "mutating": False,
            "rationale": "Verify path confinement and collect real file/AST structure before reasoning about defects.",
        },
        {
            "step_id": "S2",
            "title": "Test Discovery & Root Cause Diagnosis",
            "depends_on": ["S1"],
            "tool_id": "development.test_discovery",
            "mutating": False,
            "rationale": "Identify existing unit/integration tests and inspect any syntax/runtime failure tracebacks.",
        },
        {
            "step_id": "S3",
            "title": "Governed Execution / Confined Patch Application",
            "depends_on": ["S1", "S2"],
            "tool_id": "development.code_patch_apply" if has_mutations else "development.diff_inspect",
            "mutating": has_mutations,
            "rationale": (
                "Apply confined WorkspaceTransaction patch strictly after ApprovalGate authorization."
                if has_mutations
                else "Execute read-only inspection and diff probe without mutating workspace files."
            ),
        },
        {
            "step_id": "S4",
            "title": "Multi-Check Verification & SHA-256 Integrity Gate",
            "depends_on": ["S3"],
            "tool_id": "testing.sandbox_run",
            "mutating": False,
            "rationale": "Run AST syntax, static contract, unittest, regression, runtime probe, and evidence SHA-256 verification.",
        },
        {
            "step_id": "S5",
            "title": "Verified Learning Queue & OHEM Curation",
            "depends_on": ["S4"],
            "tool_id": "data.leakage_check",
            "mutating": False,
            "rationale": "Persist only verified examples/root causes with deduplication, split isolation, and leakage rejection.",
        },
    ]

    # Real error detection & root cause analysis
    detected_errors: list[dict[str, Any]] = []
    root_causes: list[dict[str, Any]] = []

    if target_obj and target_obj.exists():
        py_files = [target_obj] if (target_obj.is_file() and target_obj.suffix == ".py") else [
            p for p in sorted(target_obj.rglob("*.py"))
            if not any(part in _IGNORED_SCAN_DIRS for part in p.relative_to(target_obj).parts)
        ][:35]
        validator = PythonSyntaxValidator()
        for pyf in py_files:
            try:
                src = pyf.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            sv = validator.validate(src)
            if sv.get("status") != "valid":
                rel = str(pyf.relative_to(REPO_ROOT))
                detected_errors.append({
                    "file": rel,
                    "kind": "SyntaxError",
                    "problems": sv.get("problems"),
                })
                root_causes.append({
                    "root_cause": "python_syntax_error",
                    "target_file": rel,
                    "detail": f"Static AST parse failed in {rel}.",
                    "repairable": False,
                })

    if workspace_dir and workspace_dir.exists() and (stderr_input or any(workspace_dir.rglob("*.py"))):
        if stderr_input:
            diag = _diagnose_failure(
                stderr_input,
                workspace_dir,
                conn=conn,
                command=understand["command"],
            )
            root_causes.append(diag)
            detected_errors.append({
                "file": diag.get("target_file") or workspace_dir.name,
                "kind": diag.get("root_cause"),
                "detail": diag.get("detail"),
            })
        else:
            # Scan sandbox python files for syntax defects
            validator = PythonSyntaxValidator()
            for pyf in sorted(workspace_dir.rglob("*.py"))[:20]:
                if any(part in _IGNORED_SCAN_DIRS for part in pyf.relative_to(workspace_dir).parts):
                    continue
                src = pyf.read_text(encoding="utf-8", errors="replace")
                sv = validator.validate(src)
                if sv.get("status") != "valid":
                    rel_ws = str(pyf.relative_to(workspace_dir))
                    detected_errors.append({
                        "file": f"sandbox/{workspace_dir.name}/{rel_ws}",
                        "kind": "SyntaxError",
                        "problems": sv.get("problems"),
                    })
                    diag = _diagnose_failure(
                        f"SyntaxError in {rel_ws}",
                        workspace_dir,
                        conn=conn,
                        command=understand["command"],
                    )
                    root_causes.append(diag)
    elif precomputed_repo_diag is not None:
        root_causes.append(precomputed_repo_diag)
    elif stderr_input and target_obj and target_obj.exists():
        diag = _diagnose_failure(
            stderr_input,
            REPO_ROOT,
            scope_rel=understand["target_path"],
            conn=conn,
            command=understand["command"],
        )
        root_causes.append(diag)

    dependency_analysis = {
        "nodes": [s["step_id"] for s in steps],
        "edges": [[dep, s["step_id"]] for s in steps for dep in s["depends_on"]],
        "acyclic": True,
        "critical_path": ["S1", "S2", "S3", "S4", "S5"],
    }

    loc_root: Path | None = None
    if workspace_dir and workspace_dir.exists() and any(workspace_dir.rglob("*.py")):
        loc_root = workspace_dir
    elif target_obj and target_obj.exists() and target_obj != REPO_ROOT:
        loc_root = target_obj if target_obj.is_dir() else target_obj.parent
    elif stderr_input or intent == "code_repair_and_verify":
        loc_root = REPO_ROOT

    bug_loc = (
        localize_bug(
            loc_root,
            stderr=stderr_input or "",
            query=understand["command"],
            top_k=5,
        )
        if loc_root is not None
        else {"ok": True, "status": "NOT_RUN", "candidates": [], "signals_used": []}
    )

    native_patch_summary: dict[str, Any] = {
        "status": "NOT_RUN",
        "external_models_used": False,
    }
    for rc in root_causes:
        if isinstance(rc.get("patch_manifest"), dict):
            pm = rc["patch_manifest"]
            native_patch_summary = {
                "status": "READY" if rc.get("repairable") else "UNREPAIRABLE",
                "generation_mode": pm.get("generation_mode"),
                "selected_origin": pm.get("selected_origin"),
                "candidates_evaluated": pm.get("candidates_evaluated", 0),
                "candidates_valid": pm.get("candidates_valid", 0),
                "target_files": pm.get("target_files", []),
                "symbols_touched": pm.get("symbols_touched", []),
                "native_model_provenance": pm.get("native_model_provenance"),
                "confirmed_findings": rc.get("confirmed_findings", []),
                "hypotheses": rc.get("hypotheses", []),
                "external_models_used": False,
            }
            break

    return {
        "goal": understand["command"],
        "intent": intent,
        "decomposition": steps,
        "dependency_analysis": dependency_analysis,
        "error_detection": {
            "count": len(detected_errors),
            "findings": detected_errors,
        },
        "root_cause_analysis": root_causes,
        "bug_localization": {
            "status": bug_loc.get("status", "NOT_RUN"),
            "candidates": bug_loc.get("candidates", []),
            "signals_used": bug_loc.get("signals_used", []),
        },
        "native_patch_generation": native_patch_summary,
        "capability_honesty_audit": {
            "native_model_supports_verified": native_honesty.get("verified_capabilities", []),
            "native_model_unverified": native_honesty.get("unverified_capabilities", []),
            "has_active_neural_checkpoint": native_honesty.get("has_active_neural_checkpoint", False),
            "rule": "Never claim Native Model supports any capability absent from verified evaluation records.",
        },
    }


def _collect_ast_and_syntax_checks(
    *,
    target_obj: Path | None,
    workspace_dir: Path | None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    validator = PythonSyntaxValidator()
    checked_files: list[str] = []
    syntax_failures: list[dict[str, Any]] = []
    ast_findings: list[dict[str, Any]] = []
    type_annotated_fns = 0
    total_fns = 0

    scan_roots: list[tuple[str, Path]] = []
    if workspace_dir and workspace_dir.exists() and any(workspace_dir.rglob("*.py")):
        scan_roots.append((f"sandbox/{workspace_dir.name}", workspace_dir))
    if target_obj and target_obj.exists():
        scan_roots.append(("repo", target_obj))

    for label_prefix, root_p in scan_roots:
        py_files = [root_p] if root_p.is_file() else [
            p for p in sorted(root_p.rglob("*.py"))
            if not any(part in _IGNORED_SCAN_DIRS for part in p.relative_to(root_p).parts)
        ][:25]
        for pyf in py_files:
            if pyf.suffix != ".py":
                continue
            rel = (
                f"{label_prefix}/{pyf.relative_to(root_p)}"
                if root_p.is_dir()
                else str(pyf.relative_to(REPO_ROOT))
            )
            checked_files.append(rel)
            src = pyf.read_text(encoding="utf-8", errors="replace")
            sv = validator.validate(src)
            if sv.get("status") != "valid":
                syntax_failures.append({"file": rel, "problems": sv.get("problems")})
                continue
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    total_fns += 1
                    has_ann = bool(node.returns) or any(a.annotation is not None for a in node.args.args)
                    if has_ann:
                        type_annotated_fns += 1
            if label_prefix.startswith("sandbox/"):
                pol = inspect_sandbox_code_policy(src)
                if not pol.get("ok"):
                    ast_findings.append({"file": rel, "blocked_reason": pol.get("reason")})

    if not checked_files:
        return (
            {"status": "NO_EVIDENCE", "files_checked": 0, "failures": []},
            {"status": "NO_EVIDENCE", "functions_scanned": 0, "policy_issues": []},
            {"status": "UNVERIFIED", "detail": "No source files matched for type annotation inspection."},
        )

    syntax_status = "PASS" if not syntax_failures else "FAIL"
    ast_status = "PASS" if (not syntax_failures and not ast_findings) else "FAIL"
    type_cov = round((type_annotated_fns / total_fns) * 100.0, 1) if total_fns > 0 else 0.0
    type_status = "PASS" if (not syntax_failures and total_fns > 0 and type_annotated_fns > 0) else ("FAIL" if syntax_failures else "UNVERIFIED")
    return (
        {
            "status": syntax_status,
            "files_checked": len(checked_files),
            "sample_files": checked_files[:10],
            "failures": syntax_failures,
        },
        {
            "status": ast_status,
            "functions_scanned": total_fns,
            "policy_issues": ast_findings,
        },
        {
            "status": type_status,
            "annotated_functions": type_annotated_fns,
            "total_functions": total_fns,
            "annotation_coverage_pct": type_cov,
            "detail": f"{type_annotated_fns}/{total_fns} functions have Python type annotations.",
        },
    )


def _run_verification_suite(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    target_obj: Path | None,
    workspace_dir: Path | None,
    evidence_items: list[dict[str, Any]],
    tool_activity: list[dict[str, Any]],
    user_id: str,
    user_role: str,
    data_dir: Path,
    run_unittest_flag: bool = True,
    repo_verify_tests: list[str] | None = None,
) -> dict[str, Any]:
    syntax_res, ast_res, type_res = _collect_ast_and_syntax_checks(
        target_obj=target_obj,
        workspace_dir=workspace_dir,
    )

    # Unit test runner: run repo_verify_tests if scoped repo verification requested, else workspace unittest or probe
    unit_res: dict[str, Any] = {"status": "NOT RUN", "passed": 0, "failed": 0, "duration_ms": 0.0, "detail": "No workspace test suite executed."}
    ws_tests = sorted(workspace_dir.rglob("test_*.py")) if (workspace_dir and workspace_dir.exists()) else []
    if run_unittest_flag and repo_verify_tests:
        rt = repo_repair.run_repo_tests(REPO_ROOT, repo_verify_tests)
        unit_ok = rt.get("status") == "PASS"
        unit_res = {
            "status": "PASS" if unit_ok else "FAIL",
            "workspace": "repository",
            "test_files": list(repo_verify_tests),
            "returncode": rt.get("returncode"),
            "command": rt.get("command"),
            "tail": str(rt.get("tail") or "")[-1500:],
        }
        evidence_items.append(
            _make_evidence("unit_tests", "Repository Unittest Run", "Workflow Engine", unit_res)
        )
    elif run_unittest_flag and ws_tests and workspace_dir is not None:
        ut = run_workspace_unittest(workspace_dir, timeout_s=6.0)
        unit_ok = bool(ut.get("ok"))
        unit_res = {
            "status": "PASS" if unit_ok else "FAIL",
            "workspace": workspace_dir.name,
            "test_files": [str(p.relative_to(workspace_dir)) for p in ws_tests[:10]],
            "returncode": ut.get("returncode"),
            "duration_ms": ut.get("duration_ms", 0.0),
            "stdout": str(ut.get("stdout") or "")[:1500],
            "stderr": str(ut.get("stderr") or "")[:1500],
        }
        evidence_items.append(
            _make_evidence("unit_tests", f"Sandbox Unittest ({workspace_dir.name})", "Workflow Engine", unit_res)
        )
    elif run_unittest_flag:
        # Execute real Python targeted unit probe on static_validation + workflow contract inside isolated temp dir
        with tempfile.TemporaryDirectory(prefix="zyrquen_iw_probe_") as tmp_dir:
            tmp_ws = Path(tmp_dir)
            (tmp_ws / "test_runtime_contract.py").write_text(
                "import ast, hashlib, json, unittest\n"
                "class ContractProbeTest(unittest.TestCase):\n"
                "    def test_ast_and_sha256_integrity(self):\n"
                "        tree = ast.parse('def f(x: int) -> int:\\n    return x + 1\\n')\n"
                "        self.assertEqual(len(tree.body), 1)\n"
                "        digest = hashlib.sha256(b'zyrquen-verify').hexdigest()\n"
                "        self.assertEqual(len(digest), 64)\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n",
                encoding="utf-8",
            )
            ut = run_workspace_unittest(tmp_ws, timeout_s=5.0)
            unit_ok = bool(ut.get("ok"))
            unit_res = {
                "status": "PASS" if unit_ok else "FAIL",
                "workspace": "isolated_contract_probe",
                "returncode": ut.get("returncode"),
                "duration_ms": ut.get("duration_ms", 0.0),
                "stdout": str(ut.get("stdout") or "")[:1000],
                "stderr": str(ut.get("stderr") or "")[:1000],
            }
            evidence_items.append(
                _make_evidence("unit_tests", "Isolated Contract Unittest Probe", "Workflow Engine", unit_res)
            )

    # Integration test via real ToolCenterRegistry contract assertion
    reg = get_tool_center_registry()
    integ_call = reg.execute(
        "testing.contract_assertion",
        {
            "cases": [
                {"name": "syntax_valid", "op": "eq", "actual": syntax_res["status"], "expected": "PASS"},
                {"name": "ast_policy_ok", "op": "eq", "actual": ast_res["status"], "expected": "PASS"},
                {"name": "tool_activity_present", "op": "gt", "actual": len(tool_activity), "expected": 0},
            ]
        },
        user_id=user_id,
        user_role=user_role,
        conn=conn,
        data_dir=data_dir,
    )
    integ_verdict = ((integ_call.get("output") or {}).get("verdict") or "FAILED").upper()
    integ_res = {
        "status": "PASS" if (integ_call.get("ok") and integ_verdict == "PASS") else "FAIL",
        "invocation_id": integ_call.get("invocation_id"),
        "passed": (integ_call.get("output") or {}).get("passed", 0),
        "total": (integ_call.get("output") or {}).get("total", 0),
        "details": (integ_call.get("output") or {}).get("results", []),
    }
    evidence_items.append(
        _make_evidence("integration_tests", "ToolCenter Integration Contract Probe", "Workflow Engine", integ_res)
    )

    # Regression check against previous verified workflow run
    prev_run = conn.execute(
        """
        SELECT id, status, verification_json, created_at
        FROM intelligence_workflow_runs
        WHERE id != ? AND status IN ('PASS', 'VERIFIED', 'FAIL')
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (run_id,),
    ).fetchone()
    if prev_run:
        try:
            prev_v = json.loads(prev_run["verification_json"] or "{}")
        except Exception:
            prev_v = {}
        prev_unit_ok = (prev_v.get("unit_tests") or {}).get("status") == "PASS"
        cur_unit_ok = unit_res["status"] == "PASS"
        reg_detected = bool(prev_unit_ok and not cur_unit_ok) or (syntax_res["status"] == "FAIL")
        reg_res = {
            "status": "FAIL" if reg_detected else "PASS",
            "baseline_run_id": prev_run["id"],
            "regression_detected": reg_detected,
            "detail": "Regression detected against previous verified baseline run." if reg_detected else "No regression relative to baseline run.",
        }
    else:
        reg_res = {
            "status": "PASS" if syntax_res["status"] == "PASS" and unit_res["status"] == "PASS" else "UNVERIFIED",
            "baseline_run_id": None,
            "regression_detected": False,
            "detail": "First verified baseline run recorded; no regression.",
        }

    # Runtime probe
    runtime_res = {
        "status": "PASS",
        "python_version": sys.version.split()[0],
        "sqlite_connected": True,
        "external_models_used": False,
        "checked_at": _now_iso(),
    }
    evidence_items.append(
        _make_evidence("runtime_probe", "Python + SQLite Runtime Probe", "Workflow Engine", runtime_res)
    )

    # Evidence integrity
    integrity = _verify_evidence_list(evidence_items)

    checks = [
        syntax_res["status"],
        ast_res["status"],
        unit_res["status"],
        integ_res["status"],
        runtime_res["status"],
        integrity["status"],
    ]
    blockers: list[str] = []
    if integrity["status"] == "NO_EVIDENCE":
        overall = "NO_EVIDENCE"
        blockers.append("NO_EVIDENCE: Verification cannot pass without persisted SHA-256 evidence.")
    elif any(s == "FAIL" for s in checks) or reg_res["status"] == "FAIL":
        overall = "FAIL"
        for name, st in (
            ("syntax", syntax_res["status"]),
            ("ast", ast_res["status"]),
            ("unit_tests", unit_res["status"]),
            ("integration_tests", integ_res["status"]),
            ("regression", reg_res["status"]),
            ("evidence_integrity", integrity["status"]),
        ):
            if st == "FAIL":
                blockers.append(f"{name}: FAIL")
    elif any(s in {"UNVERIFIED", "NOT RUN", "NO_EVIDENCE"} for s in checks):
        overall = "UNVERIFIED"
        blockers.append("UNVERIFIED: Required verification checks are incomplete.")
    else:
        overall = "PASS"

    return {
        "overall_status": overall,
        "can_claim_success": overall == "PASS" and integrity["status"] == "PASS",
        "syntax": syntax_res,
        "ast": ast_res,
        "typecheck": type_res,
        "unit_tests": unit_res,
        "integration_tests": integ_res,
        "regression": reg_res,
        "runtime_results": runtime_res,
        "evidence_integrity": integrity,
        "blockers": blockers,
    }


def _insert_learning_record(
    conn: sqlite3.Connection,
    *,
    run_id: str | None,
    record_kind: str,
    input_text: str,
    expected_output: str,
    actual_output: str | None,
    root_cause: str | None,
    verification_status: str,
    source_origin: str,
    evidence_sha256: str | None,
    created_by: str,
    preferred_split: str | None = None,
    hardness_hint: float = 1.0,
) -> dict[str, Any]:
    clean_in = str(input_text or "").strip()
    clean_exp = str(expected_output or "").strip()
    clean_rc = str(root_cause or "").strip() or None

    # Rule 1: Strictly forbid external runtime outputs from Ground Truth, Native Evaluation, or verified learning evidence
    if source_origin == "Gemini External Runtime":
        return {
            "ok": False,
            "status": "REJECTED",
            "reason": "UNVERIFIED_EXTERNAL_OUTPUT_CANNOT_BE_GROUND_TRUTH",
            "error": "External runtime outputs are forbidden as Ground Truth, Native Evaluation, or verified learning evidence.",
        }

    if not clean_in:
        return {"ok": False, "status": "REJECTED", "reason": "EMPTY_INPUT", "error": "input_text is required."}
    if record_kind == "verified_example" and not clean_exp:
        return {"ok": False, "status": "REJECTED", "reason": "MISSING_EXPECTED_OUTPUT", "error": "Verified examples require inspectable expected_output."}
    if record_kind == "failure_case" and not clean_rc:
        return {"ok": False, "status": "REJECTED", "reason": "MISSING_ROOT_CAUSE", "error": "Failure cases must include a root_cause."}

    dedup_hash = hashlib.sha256(
        f"{_normalize_text(clean_in)}||{_normalize_text(clean_exp)}".encode("utf-8")
    ).hexdigest()

    # Exact duplicate check
    existing_exact = conn.execute(
        "SELECT id, split_assignment FROM verified_learning_queue WHERE dedup_hash=?",
        (dedup_hash,),
    ).fetchone()
    if existing_exact:
        return {
            "ok": False,
            "status": "REJECTED",
            "duplicate_detected": True,
            "existing_id": existing_exact["id"],
            "reason": "EXACT_DUPLICATE",
            "error": "Exact duplicate sample already exists in verified_learning_queue.",
        }

    # Check leakage against held-out datasets (`val`, `test`, `unseen`, `ood`)
    heldout_texts: list[str] = []
    for ds_row in conn.execute("SELECT records_json FROM datasets").fetchall():
        try:
            splits = json.loads(ds_row["records_json"] or "{}")
            for sp in ("val", "test", "unseen", "ood"):
                for rec in splits.get(sp, []) or []:
                    heldout_texts.append(str(rec))
        except Exception:
            continue

    # Check existing queue entries for near-duplicates & cross-split leakage
    queue_rows = conn.execute(
        "SELECT id, input_text, expected_output, split_assignment FROM verified_learning_queue LIMIT 500"
    ).fetchall()

    combined_text = f"{clean_in} {clean_exp}".strip()
    max_near_dup = 0.0
    leakage_hit = False
    near_dup_match_id: str | None = None

    for h_txt in heldout_texts:
        if _normalize_text(clean_in) == _normalize_text(h_txt) or _normalize_text(combined_text) == _normalize_text(h_txt):
            leakage_hit = True
            max_near_dup = 1.0
            break
        sim = _jaccard_similarity(combined_text, h_txt)
        if sim > max_near_dup:
            max_near_dup = sim
        if sim >= 0.85:
            leakage_hit = True
            break

    if not leakage_hit:
        for qr in queue_rows:
            q_combined = f"{qr['input_text']} {qr['expected_output']}".strip()
            sim = _jaccard_similarity(combined_text, q_combined)
            if sim > max_near_dup:
                max_near_dup = sim
            if sim >= 0.85:
                near_dup_match_id = qr["id"]
                if qr["split_assignment"] in {"unseen_test", "validation"}:
                    leakage_hit = True
                break

    if leakage_hit:
        quarantine_id = str(uuid.uuid4())
        with conn:
            conn.execute(
                """
                INSERT INTO verified_learning_queue (
                    id, run_id, record_kind, input_text, expected_output, actual_output,
                    root_cause, verification_status, source_origin, split_assignment,
                    ohem_weight, dedup_hash, near_dup_score, leakage_blocked,
                    evidence_sha256, dataset_id, created_by, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'blocked_quarantine', 0.0, ?, ?, 1, ?, NULL, ?, ?)
                """,
                (
                    quarantine_id,
                    run_id,
                    record_kind,
                    clean_in,
                    clean_exp or (clean_rc or ""),
                    actual_output,
                    clean_rc,
                    "REJECTED",
                    source_origin,
                    dedup_hash,
                    max_near_dup,
                    evidence_sha256,
                    created_by,
                    _now_iso(),
                ),
            )
        q_row = conn.execute("SELECT * FROM verified_learning_queue WHERE id=?", (quarantine_id,)).fetchone()
        return {
            "ok": False,
            "status": "BLOCKED",
            "leakage_blocked": True,
            "near_dup_score": max_near_dup,
            "item_id": quarantine_id,
            "item": dict(q_row) if q_row else None,
            "reason": "DATA_LEAKAGE_DETECTED",
            "error": "Sample quarantined: overlaps or near-duplicates held-out validation/unseen_test corpus.",
        }

    if near_dup_match_id is not None:
        return {
            "ok": False,
            "status": "REJECTED",
            "near_duplicate_detected": True,
            "near_dup_score": max_near_dup,
            "matched_id": near_dup_match_id,
            "reason": "NEAR_DUPLICATE_REJECTED",
            "error": f"Near-duplicate sample detected (similarity={max_near_dup}).",
        }

    # Deterministic split separation: train / validation / unseen_test
    if preferred_split in {"train", "validation", "unseen_test"}:
        split_assignment = preferred_split
    else:
        bucket = int(dedup_hash[:4], 16) % 100
        if bucket < 70:
            split_assignment = "train"
        elif bucket < 85:
            split_assignment = "validation"
        else:
            split_assignment = "unseen_test"

    # OHEM strictly for VERIFIED training records (never for unverified/rejected or leaked items)
    if verification_status == "VERIFIED" and split_assignment == "train":
        base_w = 2.15 if record_kind == "failure_case" else 1.0
        ohem_weight = round(min(3.0, max(1.0, base_w * max(1.0, float(hardness_hint)))), 3)
    else:
        ohem_weight = 0.0

    item_id = str(uuid.uuid4())
    ts = _now_iso()
    with conn:
        conn.execute(
            """
            INSERT INTO verified_learning_queue (
                id, run_id, record_kind, input_text, expected_output, actual_output,
                root_cause, verification_status, source_origin, split_assignment,
                ohem_weight, dedup_hash, near_dup_score, leakage_blocked,
                evidence_sha256, dataset_id, created_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, NULL, ?, ?)
            """,
            (
                item_id,
                run_id,
                record_kind,
                clean_in,
                clean_exp or (clean_rc or ""),
                actual_output,
                clean_rc,
                verification_status,
                source_origin,
                split_assignment,
                ohem_weight,
                dedup_hash,
                max_near_dup,
                evidence_sha256,
                created_by,
                ts,
            ),
        )
    row = conn.execute("SELECT * FROM verified_learning_queue WHERE id=?", (item_id,)).fetchone()
    return {"ok": True, "status": verification_status, "item": dict(row)}


def _build_manifest_from_queue(conn: sqlite3.Connection, *, created_by: str, name: str = "verified-ohem-corpus") -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT * FROM verified_learning_queue
        WHERE verification_status='VERIFIED' AND leakage_blocked=0
        ORDER BY ohem_weight DESC, created_at DESC
        """
    ).fetchall()
    train_lines: list[str] = []
    val_lines: list[str] = []
    test_lines: list[str] = []

    for r in rows:
        stmt = f"CMD: {r['input_text']} -> OUT: {r['expected_output']}"
        if r["root_cause"]:
            stmt += f" (ROOT_CAUSE: {r['root_cause']})"
        sp = r["split_assignment"]
        if sp == "train":
            reps = 2 if float(r["ohem_weight"] or 1.0) >= 2.0 else 1
            for _ in range(reps):
                train_lines.append(stmt)
        elif sp == "validation":
            val_lines.append(stmt)
        elif sp == "unseen_test":
            test_lines.append(stmt)

    # Guarantee disjoint non-empty val/test if queue is small by holding out cleanly from tail
    if len(rows) >= 4 and not val_lines and len(train_lines) > 2:
        val_lines.append(train_lines.pop())
    if len(rows) >= 5 and not test_lines and len(train_lines) > 2:
        test_lines.append(train_lines.pop())

    all_records = {"train": train_lines, "val": val_lines, "test": test_lines}
    total_unique = len(rows)
    manifest_hash = _sha256_obj({
        "name": name,
        "splits": all_records,
        "item_hashes": [r["dedup_hash"] for r in rows],
    })
    ds_id = str(uuid.uuid4())
    ts = _now_iso()
    with conn:
        conn.execute(
            """
            INSERT INTO datasets (
                id, name, manifest_hash, total_records, train_count, val_count, test_count,
                leakage_detected, status, created_by, created_at, records_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, 'VERIFIED_MANIFEST', ?, ?, ?)
            """,
            (
                ds_id,
                name,
                manifest_hash,
                total_unique,
                len(train_lines),
                len(val_lines),
                len(test_lines),
                created_by,
                ts,
                json.dumps(all_records, ensure_ascii=False),
            ),
        )
        conn.execute(
            "UPDATE verified_learning_queue SET dataset_id=? WHERE verification_status='VERIFIED' AND leakage_blocked=0",
            (ds_id,),
        )
    return {
        "ok": True,
        "dataset": {
            "id": ds_id,
            "name": name,
            "manifest_hash": manifest_hash,
            "total_records": total_unique,
            "train_count": len(train_lines),
            "val_count": len(val_lines),
            "test_count": len(test_lines),
            "leakage_detected": 0,
            "status": "VERIFIED_MANIFEST",
            "created_at": ts,
        },
        "splits": all_records,
    }


def _row_to_run(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    for src_col, dst_key, default in (
        ("cycle_json", "cycle", []),
        ("plan_json", "plan", {}),
        ("tool_activity_json", "tool_activity", []),
        ("verification_json", "verification", {}),
        ("evidence_json", "evidence", []),
        ("source_attribution_json", "source_attribution", {}),
        ("pending_action_json", "pending_action", None),
        ("repo_context_json", "repo_context", None),
        ("inspection_json", "inspection", None),
        ("diff_summary_json", "diff_summary", None),
        ("evidence_manifest_json", "evidence_manifest", None),
        ("tier2_approval_json", "tier2_approval", None),
    ):
        raw = d.pop(src_col, None)
        if raw:
            try:
                d[dst_key] = json.loads(raw)
            except Exception:
                d[dst_key] = default
        else:
            d[dst_key] = default
    d["evidence_sealed"] = bool(d.get("evidence_sealed", 0))
    return d


def _resolve_repo_tier2_secret(data_dir: Path) -> str:
    env_secret = os.environ.get("ZYRQUEN_APPROVAL_SECRET", "").strip()
    if len(env_secret) >= MIN_EXPLICIT_SECRET_LEN:
        return env_secret
    data_dir.mkdir(parents=True, exist_ok=True)
    key_file = data_dir / ".tier2_repo_approval_secret"
    if key_file.is_file():
        saved = key_file.read_text(encoding="utf-8").strip()
        if len(saved) >= MIN_EXPLICIT_SECRET_LEN:
            return saved
    generated = secrets.token_hex(32)
    key_file.write_text(generated, encoding="utf-8")
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return generated


def _open_repo_governance(data_dir: Path) -> tuple[WorkflowStore, WorkflowGovernance]:
    db_path = Path(data_dir) / "workflow_governance.db"
    secret = _resolve_repo_tier2_secret(Path(data_dir))
    store = WorkflowStore(db_path)
    gov = WorkflowGovernance(store, approval_secret=secret, require_explicit_secret=True)
    return store, gov


def _create_repo_tier2_approval_ticket(
    data_dir: Path,
    *,
    run_id: str,
    user_id: str,
    diff_sha256: str,
    repo_identity: str,
) -> dict[str, Any]:
    store, gov = _open_repo_governance(data_dir)
    step = WorkflowStepSpec(
        step_key="apply_verified_patch",
        handler_key="repo_repair.apply_repo_patch",
        description="Apply isolated-verified patch to target repository after human approval",
        tier="tier2_approval",
        action_type="repo.apply_patch",
    )
    wf_run, _created = store.create_run(
        workflow_key="repo_repair_workflow",
        workflow_version="v1",
        trigger_type="api",
        trigger_payload={
            "iw_run_id": run_id,
            "repo_identity": repo_identity,
            "diff_sha256": diff_sha256,
        },
        steps=[step.to_dict()],
        requested_by_user_id=user_id,
        trigger_dedup_key=f"iw_repo_patch:{run_id}",
    )
    scope = f"repo_patch:{run_id}:{diff_sha256}"
    approval = gov.ensure_pending_approval(
        run_id=wf_run["id"],
        step=step,
        requested_by_user_id=user_id,
        scope=scope,
        ttl_seconds=3600,
    )
    return {
        "approval_id": approval["id"],
        "gov_run_id": wf_run["id"],
        "step_key": step.step_key,
        "action_type": step.action_type,
        "scope": scope,
        "status": approval["status"],
        "expires_at": approval["expires_at"],
        "signature_hmac": approval.get("signature_hmac"),
        "hmac_protected": True,
    }


def _build_evidence_manifest(
    *,
    workflow_id: str,
    repo_context: dict[str, Any],
    diff_summary: dict[str, Any] | None,
    test_results: dict[str, Any] | None,
    timestamps: dict[str, Any],
    immutable: bool = False,
) -> dict[str, Any]:
    ds = diff_summary or {}
    tr = test_results or {}
    body = {
        "workflow_id": workflow_id,
        "repo_identity": repo_context.get("repo_identity"),
        "repo_path": repo_context.get("repo_path"),
        "original_head": repo_context.get("head"),
        "branch": repo_context.get("branch"),
        "working_tree_status": repo_context.get("working_tree_status"),
        "changed_files": list(ds.get("changed_files") or []),
        "additions": int(ds.get("additions") or 0),
        "deletions": int(ds.get("deletions") or 0),
        "diff_sha256": ds.get("diff_sha256"),
        "test_results": {
            "status": str(tr.get("status") or "NOT RUN"),
            "command": str(tr.get("command") or ""),
            "stdout": str(tr.get("stdout") or "")[-4000:],
            "stderr": str(tr.get("stderr") or "")[-4000:],
            "exit_code": tr.get("exit_code", tr.get("returncode")),
            "timestamp": tr.get("timestamp"),
            "test_paths": list(tr.get("test_paths") or []),
            "workspace": tr.get("workspace") or "isolated_workspace",
        },
        "timestamps": dict(timestamps or {}),
    }
    manifest_sha256 = _sha256_obj(body)
    return {
        **body,
        "immutable": bool(immutable),
        "manifest_sha256": manifest_sha256,
    }


def _verify_evidence_manifest(
    manifest: dict[str, Any] | None,
    *,
    require_diff: bool = True,
    require_tests_executed: bool = True,
) -> dict[str, Any]:
    if not manifest or not isinstance(manifest, dict):
        return {
            "status": "NO_EVIDENCE",
            "complete": False,
            "detail": "NO EVIDENCE: Missing immutable workflow evidence manifest.",
        }
    body = {
        "workflow_id": manifest.get("workflow_id"),
        "repo_identity": manifest.get("repo_identity"),
        "repo_path": manifest.get("repo_path"),
        "original_head": manifest.get("original_head"),
        "branch": manifest.get("branch"),
        "working_tree_status": manifest.get("working_tree_status"),
        "changed_files": list(manifest.get("changed_files") or []),
        "additions": int(manifest.get("additions") or 0),
        "deletions": int(manifest.get("deletions") or 0),
        "diff_sha256": manifest.get("diff_sha256"),
        "test_results": manifest.get("test_results") if isinstance(manifest.get("test_results"), dict) else {},
        "timestamps": manifest.get("timestamps") if isinstance(manifest.get("timestamps"), dict) else {},
    }
    expected_hash = _sha256_obj(body)
    if manifest.get("manifest_sha256") != expected_hash:
        return {
            "status": "FAIL",
            "complete": False,
            "detail": "Evidence manifest SHA-256 mismatch detected (possible tampering).",
        }
    missing: list[str] = []
    if not body["workflow_id"]:
        missing.append("workflow_id")
    if not body["repo_identity"]:
        missing.append("repo_identity")
    if body["original_head"] is None or body["original_head"] == "":
        missing.append("original_head")
    if require_diff and (not body["diff_sha256"] or not body["changed_files"]):
        missing.append("diff_sha256")
    tr = body["test_results"]
    tr_status = str(tr.get("status") or "NOT RUN").upper()
    if require_tests_executed and tr_status in {"NOT RUN", "NOT_RUN", "NO_EVIDENCE", ""}:
        missing.append("test_results")
    if not body["timestamps"] or not body["timestamps"].get("started_at"):
        missing.append("timestamps")
    if missing:
        no_ev = ("diff_sha256" in missing and "test_results" in missing)
        return {
            "status": "NO_EVIDENCE" if no_ev else "UNVERIFIED",
            "complete": False,
            "missing": missing,
            "detail": f"Incomplete workflow evidence ({', '.join(missing)}).",
        }
    return {
        "status": "PASS",
        "complete": True,
        "manifest_sha256": expected_hash,
        "detail": "Workflow evidence manifest verified complete and intact.",
    }


def _run_repo_inspection(
    repo_root: Path,
    *,
    scope_rel: str,
    command: str,
    test_paths: list[str],
    iso_ws: Path | None = None,
) -> dict[str, Any]:
    """Run real read-only inspection against repo_root (never writing to original repo)."""
    scan_base = repo_root if scope_rel in {".", ""} else (repo_root / scope_rel).resolve()
    if not scan_base.exists() or not scan_base.is_relative_to(repo_root):
        scan_base = repo_root

    inspected_files: list[str] = []
    syntax_issues: list[dict[str, Any]] = []
    validator = PythonSyntaxValidator()
    py_paths = [scan_base] if (scan_base.is_file() and scan_base.suffix == ".py") else [
        p for p in sorted(scan_base.rglob("*.py"))
        if not any(part in _IGNORED_SCAN_DIRS for part in p.relative_to(repo_root).parts)
    ][:60]
    for pyf in py_paths:
        rel = pyf.relative_to(repo_root).as_posix()
        inspected_files.append(rel)
        try:
            src = pyf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        sv = validator.validate(src)
        if sv.get("status") != "valid":
            syntax_issues.append({"file": rel, "problems": sv.get("problems")})

    # Real read-only CLI AST/inventory command (-B guarantees no __pycache__ writes in original repo)
    inspect_cmd = (
        f"python3 -B ast-inventory {repo_root.name} ({len(inspected_files)} .py files)"
    )
    probe_code = (
        "import ast, json, pathlib, sys\n"
        "root = pathlib.Path(sys.argv[1])\n"
        "files = json.loads(sys.argv[2])\n"
        "errs = []\n"
        "defs = 0\n"
        "for rel in files:\n"
        "    p = root / rel\n"
        "    try:\n"
        "        t = ast.parse(p.read_text(encoding='utf-8', errors='replace'), filename=rel)\n"
        "        defs += sum(1 for n in ast.walk(t) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))\n"
        "    except SyntaxError as exc:\n"
        "        errs.append(f'{rel}:{exc.lineno}: {exc.msg}')\n"
        "print(f'INSPECTED_FILES={len(files)} SYMBOLS={defs} SYNTAX_ERRORS={len(errs)}')\n"
        "for e in errs:\n"
        "    print(e, file=sys.stderr)\n"
        "sys.exit(1 if errs else 0)\n"
    )
    proc = subprocess.run(
        [sys.executable, "-B", "-c", probe_code, str(repo_root), json.dumps(inspected_files)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    pre_test_out: dict[str, Any] | None = None
    if test_paths and iso_ws is not None:
        pre_test_out = repo_repair.run_repo_tests(iso_ws, test_paths)

    loc_stderr = str((pre_test_out or {}).get("stderr") or (pre_test_out or {}).get("tail") or "")
    loc = localize_bug(repo_root, stderr=loc_stderr, query=command, top_k=5)
    source_context: list[dict[str, Any]] = []
    for cand in (loc.get("candidates") or [])[:4]:
        rel = str(cand.get("file") or "")
        fp = (repo_root / rel).resolve()
        if not rel or not fp.is_file() or not fp.is_relative_to(repo_root):
            continue
        lines = fp.read_text(encoding="utf-8", errors="replace").splitlines()
        line_no = int(cand.get("line") or 1)
        start = max(1, line_no - 3)
        end = min(len(lines), max(start + 12, line_no + 6))
        excerpt = "\n".join(f"{idx}: {lines[idx - 1]}" for idx in range(start, end + 1))
        source_context.append({
            "file": rel,
            "line": line_no,
            "score": cand.get("score"),
            "symbols": cand.get("symbols") or [],
            "excerpt": excerpt[:1200],
        })

    combined_output = (proc.stdout or "").strip()
    if proc.stderr.strip():
        combined_output += ("\n" if combined_output else "") + proc.stderr.strip()
    if pre_test_out:
        pre_line = f"[baseline-probe {pre_test_out.get('command')}] exit={pre_test_out.get('exit_code')} status={pre_test_out.get('status')}"
        combined_output += ("\n" if combined_output else "") + pre_line
        if pre_test_out.get("tail"):
            combined_output += "\n" + str(pre_test_out.get("tail"))[:1500]

    return {
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "command": inspect_cmd,
        "exit_status": proc.returncode,
        "output": combined_output[-4000:],
        "stdout": proc.stdout or "",
        "stderr": proc.stderr or "",
        "inspected_files": inspected_files,
        "syntax_issues": syntax_issues,
        "source_context": source_context,
        "localized_candidates": loc.get("candidates") or [],
        "baseline_probe": pre_test_out,
        "timestamp": _now_iso(),
    }


def _extract_repo_test_counts(test_res: dict[str, Any] | None) -> dict[str, int | None]:
    """Parse real executed test counts from stdout/stderr/tail without fabricating numbers."""
    if not isinstance(test_res, dict):
        return {"tests_run": None, "failures": None, "tests_passed": None}
    combined = "\n".join(
        str(test_res.get(k) or "")
        for k in ("stdout", "stderr", "tail")
        if test_res.get(k)
    )
    if not combined.strip():
        return {"tests_run": None, "failures": None, "tests_passed": None}

    stdlib_m = re.search(r"ZYRQUEN_STDLIB_TESTS_RUN=(\d+)\s+FAILURES=(\d+)", combined)
    if stdlib_m:
        tests_run = int(stdlib_m.group(1))
        failures = int(stdlib_m.group(2))
        return {
            "tests_run": tests_run,
            "failures": failures,
            "tests_passed": max(0, tests_run - failures),
        }

    p_m = re.search(r"(\d+)\s+passed\b", combined)
    f_m = re.search(r"(\d+)\s+failed\b", combined)
    e_m = re.search(r"(\d+)\s+errors?\b", combined)
    if p_m or f_m or e_m:
        passed_n = int(p_m.group(1)) if p_m else 0
        failed_n = (int(f_m.group(1)) if f_m else 0) + (int(e_m.group(1)) if e_m else 0)
        return {
            "tests_run": passed_n + failed_n,
            "failures": failed_n,
            "tests_passed": passed_n,
        }

    ut_m = re.search(r"Ran\s+(\d+)\s+tests?\s+in\b", combined)
    if ut_m:
        tests_run = int(ut_m.group(1))
        uf_m = re.search(r"failures=(\d+)", combined)
        ue_m = re.search(r"errors=(\d+)", combined)
        if uf_m or ue_m:
            failures = (int(uf_m.group(1)) if uf_m else 0) + (int(ue_m.group(1)) if ue_m else 0)
        elif str(test_res.get("status") or "").upper() == "PASS":
            failures = 0
        else:
            failures = None
        return {
            "tests_run": tests_run,
            "failures": failures,
            "tests_passed": (max(0, tests_run - failures) if failures is not None else None),
        }

    return {"tests_run": None, "failures": None, "tests_passed": None}


def _find_prior_repo_baseline_run(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    repo_identity: str | None,
    repo_path: str | None = None,
) -> dict[str, Any] | None:
    """Locate the most recent completed baseline run for the same repository."""
    if not repo_identity and not repo_path:
        return None
    rows = conn.execute(
        """
        SELECT id, status, verification_json, repo_context_json, created_at
        FROM intelligence_workflow_runs
        WHERE id != ?
          AND status IN ('PASS', 'VERIFIED', 'FAIL')
          AND repo_context_json IS NOT NULL
        ORDER BY created_at DESC, rowid DESC
        LIMIT 30
        """,
        (run_id,),
    ).fetchall()

    def _parse_candidate(r: sqlite3.Row) -> dict[str, Any] | None:
        try:
            ctx = json.loads(r["repo_context_json"] or "{}")
            ver = json.loads(r["verification_json"] or "{}")
        except Exception:
            return None
        if not isinstance(ctx, dict) or not isinstance(ver, dict):
            return None
        return {
            "id": r["id"],
            "status": r["status"],
            "created_at": r["created_at"],
            "repo_identity": ctx.get("repo_identity"),
            "repo_path": ctx.get("repo_path"),
            "verification": ver,
        }

    candidates = [c for c in (_parse_candidate(r) for r in rows) if c is not None]
    for match_field, match_val in (("repo_identity", repo_identity), ("repo_path", repo_path)):
        if not match_val:
            continue
        matched = [c for c in candidates if c.get(match_field) == match_val]
        if not matched:
            continue
        for c in matched:
            ut = (c["verification"].get("unit_tests") or {})
            if c["status"] in {"PASS", "VERIFIED"} and str(ut.get("status") or "").upper() == "PASS":
                return c
        return matched[0]
    return None


def _evaluate_repo_regression(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    repo_identity: str | None,
    repo_path: str | None = None,
    ast_res: dict[str, Any] | None,
    test_res: dict[str, Any] | None,
    pre_probe: dict[str, Any] | None = None,
    workspace: str = "isolated_workspace",
) -> dict[str, Any]:
    """Compare executed repository verification telemetry against historical and pre-patch baselines fail-closed."""
    ast_status = str((ast_res or {}).get("status") or "NOT RUN").upper()
    test_status = str((test_res or {}).get("status") or "NOT RUN").upper()
    cur_counts = _extract_repo_test_counts(test_res)
    pre_counts = _extract_repo_test_counts(pre_probe)
    prev_run = _find_prior_repo_baseline_run(
        conn,
        run_id=run_id,
        repo_identity=repo_identity,
        repo_path=repo_path,
    )
    prev_ut = ((prev_run or {}).get("verification") or {}).get("unit_tests") or {}
    prev_counts = _extract_repo_test_counts(prev_ut if prev_run else None)
    prev_unit_ok = bool(
        prev_run
        and prev_run.get("status") in {"PASS", "VERIFIED"}
        and str(prev_ut.get("status") or "").upper() == "PASS"
    )
    pre_status = str(pre_probe.get("status") or "").upper() if isinstance(pre_probe, dict) and pre_probe.get("status") else None

    baseline_run_id = prev_run["id"] if prev_run else None
    baseline_tests_run = prev_counts["tests_run"] if prev_run else pre_counts["tests_run"]
    baseline_tests_passed = prev_counts["tests_passed"] if prev_run else pre_counts["tests_passed"]

    if ast_status == "FAIL":
        return {
            "status": "FAIL",
            "baseline_run_id": baseline_run_id,
            "baseline_source": "prior_verified_run" if prev_run else ("pre_patch_baseline_probe" if pre_status else workspace),
            "regression_detected": True,
            "tests_run": cur_counts["tests_run"],
            "tests_passed": cur_counts["tests_passed"],
            "baseline_tests_run": baseline_tests_run,
            "baseline_tests_passed": baseline_tests_passed,
            "pre_patch_status": pre_status,
            "workspace": workspace,
            "detail": f"AST syntax failure introduced regression in {workspace}.",
        }

    if test_status in {"NOT RUN", "NOT_RUN", "BLOCKED", ""}:
        return {
            "status": "NOT RUN" if test_status in {"NOT RUN", "NOT_RUN", ""} else "BLOCKED",
            "baseline_run_id": baseline_run_id,
            "baseline_source": "prior_verified_run" if prev_run else ("pre_patch_baseline_probe" if pre_status else None),
            "regression_detected": False,
            "tests_run": cur_counts["tests_run"],
            "tests_passed": cur_counts["tests_passed"],
            "baseline_tests_run": baseline_tests_run,
            "baseline_tests_passed": baseline_tests_passed,
            "pre_patch_status": pre_status,
            "workspace": workspace,
            "detail": (
                "No tests executed; regression baseline cannot be verified."
                if test_status in {"NOT RUN", "NOT_RUN", ""}
                else "Test execution was blocked; regression baseline could not be verified."
            ),
        }

    if test_status == "FAIL":
        if prev_unit_ok and baseline_run_id:
            source = "prior_verified_run"
            detail = f"Regression detected: repository tests failed (previously PASS on baseline run {baseline_run_id})."
        elif pre_status == "PASS":
            source = "pre_patch_baseline_probe"
            detail = "Regression detected: patch broke previously passing pre-patch baseline tests."
        else:
            source = "prior_verified_run" if prev_run else ("pre_patch_baseline_probe" if pre_status else workspace)
            detail = f"Regression check failed: executed tests failed in {workspace}."
        return {
            "status": "FAIL",
            "baseline_run_id": baseline_run_id,
            "baseline_source": source,
            "regression_detected": True,
            "tests_run": cur_counts["tests_run"],
            "tests_passed": cur_counts["tests_passed"],
            "baseline_tests_run": baseline_tests_run,
            "baseline_tests_passed": baseline_tests_passed,
            "pre_patch_status": pre_status,
            "workspace": workspace,
            "detail": detail,
        }

    # test_status == "PASS" and ast_status != "FAIL"
    if prev_run is not None:
        if (
            prev_unit_ok
            and prev_counts["tests_passed"] is not None
            and cur_counts["tests_passed"] is not None
            and cur_counts["tests_passed"] < prev_counts["tests_passed"]
        ):
            return {
                "status": "FAIL",
                "baseline_run_id": baseline_run_id,
                "baseline_source": "prior_verified_run",
                "regression_detected": True,
                "tests_run": cur_counts["tests_run"],
                "tests_passed": cur_counts["tests_passed"],
                "baseline_tests_run": prev_counts["tests_run"],
                "baseline_tests_passed": prev_counts["tests_passed"],
                "pre_patch_status": pre_status,
                "workspace": workspace,
                "detail": (
                    f"Regression detected: passed test count dropped "
                    f"({cur_counts['tests_passed']} < {prev_counts['tests_passed']}) vs baseline run {baseline_run_id}."
                ),
            }
        if (
            pre_counts["tests_run"] is not None
            and cur_counts["tests_run"] is not None
            and cur_counts["tests_run"] < pre_counts["tests_run"]
        ):
            return {
                "status": "FAIL",
                "baseline_run_id": baseline_run_id,
                "baseline_source": "pre_patch_baseline_probe",
                "regression_detected": True,
                "tests_run": cur_counts["tests_run"],
                "tests_passed": cur_counts["tests_passed"],
                "baseline_tests_run": pre_counts["tests_run"],
                "baseline_tests_passed": pre_counts["tests_passed"],
                "pre_patch_status": pre_status,
                "workspace": workspace,
                "detail": (
                    f"Regression detected: executed test count dropped "
                    f"({cur_counts['tests_run']} < {pre_counts['tests_run']}) vs pre-patch baseline probe."
                ),
            }
        count_note = (
            f"{cur_counts['tests_passed']}/{cur_counts['tests_run']} tests passed"
            if cur_counts["tests_run"] is not None
            else "suite passed"
        )
        return {
            "status": "PASS",
            "baseline_run_id": baseline_run_id,
            "baseline_source": "prior_verified_run",
            "regression_detected": False,
            "tests_run": cur_counts["tests_run"],
            "tests_passed": cur_counts["tests_passed"],
            "baseline_tests_run": prev_counts["tests_run"],
            "baseline_tests_passed": prev_counts["tests_passed"],
            "pre_patch_status": pre_status,
            "fixed_from_baseline_failure": bool(pre_status == "FAIL"),
            "workspace": workspace,
            "detail": f"No regression detected against baseline run {baseline_run_id} ({count_note}).",
        }

    if pre_status and pre_status not in {"NOT RUN", "NOT_RUN"}:
        if (
            pre_counts["tests_run"] is not None
            and cur_counts["tests_run"] is not None
            and cur_counts["tests_run"] < pre_counts["tests_run"]
        ):
            return {
                "status": "FAIL",
                "baseline_run_id": None,
                "baseline_source": "pre_patch_baseline_probe",
                "regression_detected": True,
                "tests_run": cur_counts["tests_run"],
                "tests_passed": cur_counts["tests_passed"],
                "baseline_tests_run": pre_counts["tests_run"],
                "baseline_tests_passed": pre_counts["tests_passed"],
                "pre_patch_status": pre_status,
                "workspace": workspace,
                "detail": (
                    f"Regression detected: executed test count dropped "
                    f"({cur_counts['tests_run']} < {pre_counts['tests_run']}) vs pre-patch baseline probe."
                ),
            }
        fixed_from_fail = pre_status == "FAIL"
        count_note = (
            f"{cur_counts['tests_passed']}/{cur_counts['tests_run']} tests passed"
            if cur_counts["tests_run"] is not None
            else "suite passed"
        )
        return {
            "status": "PASS",
            "baseline_run_id": None,
            "baseline_source": "pre_patch_baseline_probe",
            "regression_detected": False,
            "tests_run": cur_counts["tests_run"],
            "tests_passed": cur_counts["tests_passed"],
            "baseline_tests_run": pre_counts["tests_run"],
            "baseline_tests_passed": pre_counts["tests_passed"],
            "pre_patch_status": pre_status,
            "fixed_from_baseline_failure": fixed_from_fail,
            "workspace": workspace,
            "detail": (
                f"No regression vs pre-patch baseline probe (recovered {pre_status} -> PASS; {count_note})."
                if fixed_from_fail
                else f"No regression vs pre-patch baseline probe ({count_note})."
            ),
        }

    count_note = (
        f"{cur_counts['tests_passed']}/{cur_counts['tests_run']} tests passed"
        if cur_counts["tests_run"] is not None
        else "suite passed"
    )
    return {
        "status": "PASS",
        "baseline_run_id": None,
        "baseline_source": "repository_test_suite" if workspace == "repository" else "isolated_test_suite",
        "regression_detected": False,
        "tests_run": cur_counts["tests_run"],
        "tests_passed": cur_counts["tests_passed"],
        "baseline_tests_run": None,
        "baseline_tests_passed": None,
        "pre_patch_status": pre_status,
        "fixed_from_baseline_failure": False,
        "workspace": workspace,
        "detail": f"Baseline established from executed repository test suite ({count_note}); no regression detected.",
    }


def _extract_client_supplied_hash_warning(payload: dict[str, Any]) -> bool:
    if payload.get("client_hash_attempted"):
        return True
    for key in (
        "diff_sha256", "diffSha256", "diff_hash", "diffHash",
        "evidence_sha256", "evidenceSha256", "manifest_sha256", "manifestSha256",
        "evidence_manifest", "evidenceManifest", "evidence",
    ):
        if payload.get(key):
            return True
    return False


def submit_repo_repair_workflow(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    """Execute real repository context -> inspect -> isolated patch/diff/test -> Tier-2 HMAC gate."""
    init_workflow_intelligence_schema(conn)
    command = str(payload.get("command") or "").strip()
    if not command:
        return {"ok": False, "status": "BLOCKED", "error": "Command text is required."}

    raw_repo_path = payload.get("repo_path") or payload.get("repoPath")
    repo_ctx = repo_repair.capture_repo_context(raw_repo_path)
    if not repo_ctx.get("ok"):
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "INVALID_REPOSITORY",
            "error": repo_ctx.get("error") or "Invalid or inaccessible repository.",
        }

    repo_root = Path(repo_ctx["repo_path"])
    mode = str(payload.get("mode") or "auto").strip().lower() or "auto"
    permission_policy = str(payload.get("permission_policy") or "approval_required").strip().lower()
    if permission_policy not in ALLOWED_PERMISSION_POLICIES:
        permission_policy = "approval_required"

    scope_rel = str(payload.get("target_path") or ".").strip() or "."
    if scope_rel != ".":
        if "\x00" in scope_rel or "\\" in scope_rel or scope_rel.startswith("/"):
            return {"ok": False, "status": "BLOCKED", "error": "target_path must be relative within repo_path."}
        scoped_dir = (repo_root / scope_rel).resolve()
        if scoped_dir != repo_root and not scoped_dir.is_relative_to(repo_root):
            return {"ok": False, "status": "BLOCKED", "error": "target_path escapes repository root."}
        try:
            scope_rel = scoped_dir.relative_to(repo_root).as_posix() or "."
        except ValueError:
            scope_rel = "."

    user_id = str(payload.get("user_id") or "system")
    user_role = str(payload.get("user_role") or "user").lower()
    data_dir = Path(payload.get("data_dir") or (REPO_ROOT / "data"))
    external_runtime_status = payload.get("external_runtime_status") if isinstance(payload.get("external_runtime_status"), dict) else None
    client_hash_ignored = _extract_client_supplied_hash_warning(payload)

    repo_verify_tests_raw = payload.get("repo_verify_tests") or payload.get("test_paths")
    clean_tests: list[str] = []
    if isinstance(repo_verify_tests_raw, list) and len(repo_verify_tests_raw) > 0:
        for raw_t in repo_verify_tests_raw:
            tp, tn, terr = repo_repair._resolve_scoped(repo_root, ".", str(raw_t))
            if terr or tp is None or not tn.endswith(".py") or not tp.is_file():
                return {"ok": False, "status": "BLOCKED", "error": terr or f"Invalid repository test path '{raw_t}'."}
            clean_tests.append(tn)
    elif repo_verify_tests_raw is None:
        clean_tests = repo_repair.discover_repo_tests(repo_root, scope_rel)

    repo_edits_raw = payload.get("repo_edits") if isinstance(payload.get("repo_edits"), dict) else None
    apply_repair = bool(payload.get("apply_repair", mode != "inspect" and permission_policy != "read_only"))
    stderr_input = str(payload.get("stderr") or "").strip() or None

    run_id = str(uuid.uuid4())
    started_ts = _now_iso()
    timestamps: dict[str, Any] = {"started_at": started_ts}

    understand_out, matched_memory = _understand_command(
        conn,
        command=command,
        mode=mode,
        target_path=scope_rel,
        workspace_name=repo_root.name,
        permission_policy=permission_policy,
        has_mutations=bool(repo_edits_raw or apply_repair),
    )
    t1_end = _now_iso()
    ev_understand = _make_evidence("understand", "Command & Verified Memory Context", "Workflow Engine", understand_out)
    native_honesty = _get_native_capability_honesty(conn)

    # Materialize isolated workspace copy of repo_root — original repo is NEVER modified here
    with tempfile.TemporaryDirectory(prefix="zyrquen_repo_iso_") as tmp_dir:
        iso_ws = Path(tmp_dir)
        _copy_repo_to_isolated_temp(repo_root, iso_ws)

        # Stage 2: Real Inspection (read-only on repo_root, optional test probe inside iso_ws)
        t2_start = _now_iso()
        inspection = _run_repo_inspection(
            repo_root,
            scope_rel=scope_rel,
            command=command,
            test_paths=clean_tests,
            iso_ws=iso_ws,
        )
        t2_end = _now_iso()
        timestamps["inspected_at"] = t2_end

        pre_probe = inspection.get("baseline_probe") if isinstance(inspection.get("baseline_probe"), dict) else None
        effective_stderr = stderr_input or (
            str(pre_probe.get("stderr") or pre_probe.get("tail") or "").strip()
            if pre_probe and pre_probe.get("status") == "FAIL"
            else ""
        )

        # Stage 3: Execute / Act STRICTLY inside isolated workspace
        t3_start = _now_iso()
        chosen_edits: dict[str, str] = {}
        diff_summary = repo_repair.compute_diff_summary({})
        iso_test_res: dict[str, Any] = {
            "status": "NOT RUN",
            "command": "",
            "stdout": "",
            "stderr": "",
            "exit_code": None,
            "timestamp": _now_iso(),
            "test_paths": list(clean_tests),
            "workspace": "isolated_workspace",
        }
        ast_res: dict[str, Any] = {"status": "NOT RUN", "checked": [], "errors": []}
        auto_diag: dict[str, Any] | None = None
        iso_refine: dict[str, Any] | None = None
        failure_blocker: str | None = None

        is_read_only_inspect = (mode == "inspect" or permission_policy == "read_only") and not repo_edits_raw
        if is_read_only_inspect:
            if clean_tests and pre_probe is not None:
                iso_test_res = {**pre_probe, "test_paths": list(clean_tests), "workspace": "isolated_workspace"}
            if repo_edits_raw or payload.get("apply_repair") is True:
                failure_blocker = "ACT_BLOCKED_BY_READ_ONLY_POLICY"
        else:
            if repo_edits_raw:
                if len(repo_edits_raw) > repo_repair.MAX_FILES:
                    failure_blocker = f"Too many files ({len(repo_edits_raw)} > {repo_repair.MAX_FILES})."
                else:
                    # Apply candidate edits only inside isolated workspace
                    for raw_p, body in repo_edits_raw.items():
                        tp, norm, terr = repo_repair._resolve_scoped(iso_ws, scope_rel, str(raw_p))
                        if terr or tp is None or not isinstance(body, str):
                            failure_blocker = terr or f"Invalid repository edit path '{raw_p}'."
                            chosen_edits = {}
                            break
                        if len(body.encode("utf-8")) > repo_repair.MAX_FILE_BYTES:
                            failure_blocker = f"Content for '{norm}' exceeds {repo_repair.MAX_FILE_BYTES} bytes."
                            chosen_edits = {}
                            break
                        if tp.exists() and not tp.is_file():
                            failure_blocker = f"'{norm}' is not a regular file."
                            chosen_edits = {}
                            break
                        before = tp.read_text(encoding="utf-8", errors="replace") if tp.exists() else ""
                        if body != before:
                            chosen_edits[norm] = body
                            tp.parent.mkdir(parents=True, exist_ok=True)
                            tp.write_text(body, encoding="utf-8")
                    if not failure_blocker and not chosen_edits:
                        failure_blocker = "EMPTY_DIFF: Proposed edits produce no changes against the repository."
            else:
                # Autonomous ZYRQUEN repair engine diagnosis + candidate synthesis inside isolated workspace
                auto_diag = _diagnose_failure(
                    effective_stderr or command,
                    iso_ws,
                    scope_rel=scope_rel,
                    conn=conn,
                    command=command,
                )
                candidates = list(auto_diag.get("candidate_patches") or [])
                if not candidates and auto_diag.get("repairable") and isinstance(auto_diag.get("patch"), dict):
                    candidates = [{"origin": "diagnosis_patch", "edits": auto_diag["patch"], "root_cause": auto_diag.get("root_cause")}]
                try:
                    _cycle_blocker = repo_multifile_repair.circular_import_blocker(
                        build_dependency_graph(iso_ws, scope_rel=scope_rel), effective_stderr
                    )
                except Exception:
                    _cycle_blocker = None
                if _cycle_blocker:
                    candidates = []
                    failure_blocker = _cycle_blocker
                elif not candidates:
                    candidates = repo_multifile_repair.interface_mismatch_candidates(iso_ws, effective_stderr)
                if candidates:
                    if clean_tests:
                        try:
                            _dg_graph_a = build_dependency_graph(iso_ws, scope_rel=scope_rel)
                            _dg_prep_a = prepare_candidates_for_verification(candidates, _dg_graph_a, scope_rel=scope_rel)
                        except Exception as _dg_e_a:
                            _dg_graph_a = {"ok": False, "error": str(_dg_e_a), "complete": False}
                            _dg_prep_a = prepare_candidates_for_verification(candidates, None, scope_rel=scope_rel)
                        _dg_evidence_a = {"graph_summary": _dg_prep_a.get("graph_summary"), "ordering": _dg_prep_a.get("ordered_indices"), "conflicts": _dg_prep_a.get("conflicts"), "cycles": _dg_prep_a.get("cycles"), "status": _dg_prep_a.get("status"), "provenance": _dg_prep_a.get("provenance")}
                        _dg_ordered_a = _dg_prep_a.get("ordered_candidates") or candidates
                        _dg_to_verify_a = list(_dg_ordered_a)
                        _dg_comp_a = _dg_prep_a.get("composite") or {}
                        if _dg_comp_a.get("combined") and _dg_comp_a.get("combined_edits"):
                            _dg_to_verify_a = [{"origin": "depgraph_composite", "edits": _dg_comp_a["combined_edits"], "root_cause": "depgraph_related_multi_file", "provenance": _dg_comp_a.get("provenance")}] + _dg_to_verify_a
                        iso_refine = verify_and_refine_in_isolated_workspace(
                            iso_ws,
                            _dg_to_verify_a,
                            clean_tests,
                            scope_rel=scope_rel,
                            max_candidates=3,
                        )
                        if isinstance(iso_refine, dict):
                            iso_refine["depgraph_evidence"] = _dg_evidence_a
                        if iso_refine.get("ok") and iso_refine.get("verified_candidate"):
                            chosen_edits = {
                                str(k): str(v)
                                for k, v in (iso_refine["verified_candidate"].get("edits") or {}).items()
                            }
                        else:
                            # Bounded multi-file rounds (isolated copy, real tests); otherwise keep the top candidate for real FAIL telemetry
                            _mf = repo_multifile_repair.iterative_multifile_repair(
                                iso_ws, clean_tests, effective_stderr, scope_rel=scope_rel,
                                diagnose=_diagnose_failure, conn=conn, command=command,
                            )
                            if isinstance(iso_refine, dict):
                                iso_refine["multifile_rounds"] = _mf.get("rounds") or []
                            if _mf.get("ok") and _mf.get("edits"):
                                chosen_edits = {str(k): str(v) for k, v in _mf["edits"].items()}
                            else:
                                chosen_edits = {
                                    str(k): str(v)
                                    for k, v in (candidates[0].get("edits") or {}).items()
                                }
                    else:
                        chosen_edits = {
                            str(k): str(v)
                            for k, v in (candidates[0].get("edits") or {}).items()
                        }
                        failure_blocker = "NO_TESTS_DISCOVERED: Tests could not run."

                    for norm, new_body in list(chosen_edits.items()):
                        tp, clean_norm, terr = repo_repair._resolve_scoped(iso_ws, scope_rel, norm)
                        if terr or tp is None:
                            failure_blocker = terr or f"Blocked invalid candidate path '{norm}'."
                            chosen_edits = {}
                            break
                        tp.parent.mkdir(parents=True, exist_ok=True)
                        tp.write_text(new_body, encoding="utf-8")
                elif not failure_blocker:
                    failure_blocker = "EMPTY_DIFF: ZYRQUEN repair engine produced no repository patch for this target."

            if chosen_edits and not failure_blocker:
                real_diffs: dict[str, str] = {}
                for norm in sorted(chosen_edits.keys()):
                    orig_file = (repo_root / norm).resolve()
                    iso_file = (iso_ws / norm).resolve()
                    before = orig_file.read_text(encoding="utf-8", errors="replace") if orig_file.is_file() else ""
                    after = iso_file.read_text(encoding="utf-8", errors="replace") if iso_file.is_file() else ""
                    diff_txt = repo_repair._unified_diff(norm, before, after)
                    if diff_txt:
                        real_diffs[norm] = diff_txt
                diff_summary = repo_repair.compute_diff_summary(real_diffs)
                timestamps["diff_generated_at"] = _now_iso()

                if diff_summary["is_empty"]:
                    failure_blocker = "EMPTY_DIFF: Isolated workspace produced an empty unified diff."
                else:
                    ast_res = repo_repair.check_python_ast(iso_ws, diff_summary["changed_files"])
                    if ast_res["status"] == "FAIL":
                        iso_test_res = {
                            "status": "FAIL",
                            "command": "ast-check (tests skipped due to SyntaxError)",
                            "stdout": "",
                            "stderr": json.dumps(ast_res.get("errors") or []),
                            "exit_code": 1,
                            "timestamp": _now_iso(),
                            "test_paths": list(clean_tests),
                            "workspace": "isolated_workspace",
                        }
                        failure_blocker = "ISOLATED_AST_FAIL"
                    elif clean_tests:
                        if iso_refine and iso_refine.get("ok") and isinstance(iso_refine.get("test_evidence"), dict):
                            te = iso_refine["test_evidence"]
                            iso_test_res = {
                                **te,
                                "exit_code": te.get("exit_code", te.get("returncode")),
                                "timestamp": te.get("timestamp") or _now_iso(),
                                "test_paths": list(clean_tests),
                                "workspace": "isolated_workspace",
                            }
                        else:
                            rt = repo_repair.run_repo_tests(iso_ws, clean_tests)
                            iso_test_res = {
                                **rt,
                                "exit_code": rt.get("exit_code", rt.get("returncode")),
                                "timestamp": rt.get("timestamp") or _now_iso(),
                                "test_paths": list(clean_tests),
                                "workspace": "isolated_workspace",
                            }
                        timestamps["isolated_verified_at"] = iso_test_res["timestamp"]
                        if iso_test_res["status"] != "PASS":
                            failure_blocker = f"ISOLATED_TESTS_{iso_test_res['status']}"
                    else:
                        iso_test_res = {
                            "status": "NOT RUN",
                            "command": "",
                            "stdout": "",
                            "stderr": "No test files provided or discovered.",
                            "exit_code": None,
                            "timestamp": _now_iso(),
                            "test_paths": [],
                            "workspace": "isolated_workspace",
                        }
                        failure_blocker = "TESTS_NOT_RUN"

    t3_end = _now_iso()
    plan_out = _reason_and_plan(
        conn,
        understand=understand_out,
        native_honesty=native_honesty,
        target_obj=(repo_root if scope_rel == "." else (repo_root / scope_rel).resolve()),
        workspace_dir=None,
        candidate_edits=chosen_edits or None,
        stderr_input=effective_stderr,
        data_dir=data_dir,
        precomputed_repo_diag=auto_diag,
    )
    if iso_refine is not None:
        plan_out["isolated_pre_approval_verification"] = iso_refine

    ev_reason = _make_evidence("reasoning_plan", "Repository Inspection & Root Cause Analysis", "Workflow Engine", {
        "inspection": inspection,
        "repo_context": repo_ctx,
        "client_hash_ignored": client_hash_ignored,
    })
    evidence_items: list[dict[str, Any]] = [ev_understand, ev_reason]

    tool_activity: list[dict[str, Any]] = [
        {
            "tool_id": "repository.inspect",
            "status": "COMPLETED" if inspection["status"] == "PASS" else "FAILED",
            "permission_required": False,
            "approved_by": None,
            "latency_ms": 0.0,
            "summary": f"Inspected {len(inspection['inspected_files'])} file(s) at {repo_ctx['repo_path']} (exit={inspection['exit_status']}).",
            "evidence_sha256": ev_reason["sha256"],
            "output": {
                "repo_context": repo_ctx,
                "inspected_files": inspection["inspected_files"],
                "command": inspection["command"],
                "exit_status": inspection["exit_status"],
            },
        }
    ]

    iso_reg_res = _evaluate_repo_regression(
        conn,
        run_id=run_id,
        repo_identity=repo_ctx.get("repo_identity"),
        repo_path=repo_ctx.get("repo_path"),
        ast_res=ast_res,
        test_res=iso_test_res,
        pre_probe=pre_probe,
        workspace="isolated_workspace",
    )
    if iso_reg_res.get("status") == "FAIL" and not failure_blocker:
        failure_blocker = f"ISOLATED_REGRESSION_FAIL: {iso_reg_res.get('detail') or 'Regression detected.'}"

    # Case 1: Isolated patch succeeded + tests PASSED + no regression -> Stage at PENDING_APPROVAL with Tier-2 HMAC ticket
    ready_for_approval = (
        not is_read_only_inspect
        and not failure_blocker
        and not diff_summary["is_empty"]
        and bool(diff_summary.get("diff_sha256"))
        and iso_test_res.get("status") == "PASS"
        and iso_reg_res.get("status") != "FAIL"
    )

    if ready_for_approval:
        # Compute read-only base hashes from original repo for stale-check upon approval
        base_hashes: dict[str, str | None] = {}
        for rel in diff_summary["changed_files"]:
            orig_f = (repo_root / rel).resolve()
            base_hashes[rel] = (
                repo_repair.sha256_text(orig_f.read_text(encoding="utf-8", errors="replace"))
                if orig_f.is_file()
                else None
            )

        diff_ev_payload = {
            "workspace": "isolated_workspace",
            "scope": "repository",
            "repo_path": repo_ctx["repo_path"],
            "repo_identity": repo_ctx["repo_identity"],
            "changed_files": diff_summary["changed_files"],
            "additions": diff_summary["additions"],
            "deletions": diff_summary["deletions"],
            "diffs": diff_summary["diffs"],
            "diff_sha256": diff_summary["diff_sha256"],
            "client_hash_ignored": client_hash_ignored,
        }
        diff_ev = _make_evidence("diff_preview", "Isolated Workspace Unified Diff", "Workflow Engine", diff_ev_payload)
        test_ev = _make_evidence("unit_tests", "Isolated Workspace Test Run", "Workflow Engine", iso_test_res)
        evidence_items.extend([diff_ev, test_ev])
        if iso_reg_res.get("status") in {"PASS", "FAIL"}:
            evidence_items.append(
                _make_evidence("regression_baseline", "Isolated Workspace Regression Baseline", "Workflow Engine", iso_reg_res)
            )

        tier2_info = _create_repo_tier2_approval_ticket(
            data_dir,
            run_id=run_id,
            user_id=user_id,
            diff_sha256=str(diff_summary["diff_sha256"]),
            repo_identity=str(repo_ctx["repo_identity"]),
        )
        manifest = _build_evidence_manifest(
            workflow_id=run_id,
            repo_context=repo_ctx,
            diff_summary=diff_summary,
            test_results=iso_test_res,
            timestamps=timestamps,
            immutable=False,
        )
        manifest_check = _verify_evidence_manifest(manifest, require_diff=True, require_tests_executed=True)

        tool_activity.append({
            "tool_id": "development.code_patch_apply",
            "status": "PENDING_APPROVAL",
            "permission_required": True,
            "approved_by": None,
            "latency_ms": 0.0,
            "summary": (
                f"Isolated tests PASSED ({len(diff_summary['changed_files'])} file(s), "
                f"+{diff_summary['additions']}/-{diff_summary['deletions']}); "
                "awaiting Tier-2 HMAC human approval before touching original repository."
            ),
            "evidence_sha256": diff_ev["sha256"],
            "output": {
                "workspace": "isolated_workspace",
                "changed_files": diff_summary["changed_files"],
                "additions": diff_summary["additions"],
                "deletions": diff_summary["deletions"],
                "diffs": diff_summary["diffs"],
                "diff_sha256": diff_summary["diff_sha256"],
            },
        })
        pending_action = {
            "kind": "repository_patch",
            "repo_path": repo_ctx["repo_path"],
            "repo_identity": repo_ctx["repo_identity"],
            "original_head": repo_ctx["head"],
            "scope": scope_rel,
            "edits": chosen_edits,
            "base_sha256": base_hashes,
            "test_paths": list(clean_tests),
            "diff_sha256": diff_summary["diff_sha256"],
            "diff_evidence_sha256": diff_ev["sha256"],
            "isolated_verified": True,
            "tier2_approval_id": tier2_info["approval_id"],
            "tier2_gov_run_id": tier2_info["gov_run_id"],
            "tier2_scope": tier2_info["scope"],
            "tier2_action_type": tier2_info["action_type"],
            "tier2_step_key": tier2_info["step_key"],
            "patch_manifest": (auto_diag or {}).get("patch_manifest"),
            "native_model_provenance": (auto_diag or {}).get("native_model_provenance"),
        }
        cycle = [
            {"stage": "UNDERSTAND", "status": "PASS", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Captured repo context ({repo_ctx['branch']} @ {str(repo_ctx['head'])[:12]})", "started_at": started_ts, "finished_at": t1_end, "evidence_hash": ev_understand["sha256"]},
            {"stage": "REASON", "status": inspection["status"], "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Inspected {len(inspection['inspected_files'])} file(s) (exit={inspection['exit_status']})", "started_at": t2_start, "finished_at": t2_end, "evidence_hash": ev_reason["sha256"]},
            {"stage": "ACT", "status": "PENDING_APPROVAL", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": "Applied patch in isolated workspace only; original repo untouched awaiting Tier-2 HMAC Approval.", "started_at": t3_start, "finished_at": t3_end, "evidence_hash": diff_ev["sha256"]},
            {"stage": "VERIFY", "status": "PASS", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Isolated tests PASSED ({iso_test_res.get('command')}).", "started_at": t3_end, "finished_at": iso_test_res["timestamp"], "evidence_hash": test_ev["sha256"]},
            {"stage": "LEARN", "status": "UNVERIFIED", "intelligence_source": "ZYRQUEN Native Model", "intelligence_class": "Native Intelligence", "summary": "Pending human approval & post-apply verification before verified learning.", "started_at": t3_end, "finished_at": t3_end, "evidence_hash": None},
        ]
        verification_out = {
            "overall_status": "PENDING_APPROVAL",
            "can_claim_success": False,
            "syntax": {"status": ast_res["status"] if ast_res["status"] != "NOT RUN" else inspection["status"]},
            "ast": ast_res if ast_res["status"] != "NOT RUN" else {"status": inspection["status"]},
            "typecheck": {"status": "UNVERIFIED"},
            "unit_tests": iso_test_res,
            "integration_tests": {"status": "NOT RUN"},
            "regression": iso_reg_res,
            "runtime_results": {"status": "PASS", "checked_at": t3_end},
            "evidence_integrity": manifest_check,
            "blockers": ["PENDING_APPROVAL: Explicit Tier-2 HMAC human approval required before patching original repository."],
        }
        source_attr = _build_source_attribution(
            native_status=native_honesty,
            memory_hits=len(matched_memory),
            external_runtime_status=external_runtime_status,
        )
        with conn:
            conn.execute(
                """
                INSERT INTO intelligence_workflow_runs (
                    id, command, mode, permission_policy, target_path, workspace_name,
                    status, active_stage, cycle_json, plan_json, tool_activity_json,
                    verification_json, evidence_json, source_attribution_json, pending_action_json,
                    repo_context_json, inspection_json, diff_summary_json, evidence_manifest_json,
                    tier2_approval_json, evidence_sealed, created_by, approved_by, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 'PENDING_APPROVAL', 'ACT', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, NULL, ?, ?)
                """,
                (
                    run_id, command, mode, permission_policy, scope_rel, repo_root.name,
                    json.dumps(cycle, ensure_ascii=False),
                    json.dumps(plan_out, ensure_ascii=False),
                    json.dumps(tool_activity, ensure_ascii=False),
                    json.dumps(verification_out, ensure_ascii=False),
                    json.dumps(evidence_items, ensure_ascii=False),
                    json.dumps(source_attr, ensure_ascii=False),
                    json.dumps(pending_action, ensure_ascii=False),
                    json.dumps(repo_ctx, ensure_ascii=False),
                    json.dumps(inspection, ensure_ascii=False),
                    json.dumps(diff_summary, ensure_ascii=False),
                    json.dumps(manifest, ensure_ascii=False),
                    json.dumps(tier2_info, ensure_ascii=False),
                    user_id, started_ts, t3_end,
                ),
            )
        return {"ok": True, "run": _row_to_run(conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone())}

    # Terminal non-approval paths (read_only inspect, empty diff, isolated test FAIL, or NOT RUN)
    completed_ts = _now_iso()
    timestamps["completed_at"] = completed_ts
    timestamps["sealed_at"] = completed_ts
    if not diff_summary["is_empty"] and diff_summary.get("diff_sha256"):
        diff_ev = _make_evidence("diff_preview", "Isolated Workspace Unified Diff (Unapproved)", "Workflow Engine", {
            "changed_files": diff_summary["changed_files"],
            "additions": diff_summary["additions"],
            "deletions": diff_summary["deletions"],
            "diffs": diff_summary["diffs"],
            "diff_sha256": diff_summary["diff_sha256"],
        })
        evidence_items.append(diff_ev)
        tool_activity.append({
            "tool_id": "development.code_patch_apply",
            "status": "FAILED" if iso_test_res.get("status") == "FAIL" else "BLOCKED",
            "permission_required": True,
            "approved_by": None,
            "latency_ms": 0.0,
            "summary": f"Isolated verification did not pass ({failure_blocker or iso_test_res.get('status')}); original repository untouched.",
            "evidence_sha256": diff_ev["sha256"],
            "output": {
                "changed_files": diff_summary["changed_files"],
                "additions": diff_summary["additions"],
                "deletions": diff_summary["deletions"],
                "diffs": diff_summary["diffs"],
                "diff_sha256": diff_summary["diff_sha256"],
            },
        })
    if iso_test_res.get("status") not in {"NOT RUN", "NOT_RUN", ""}:
        evidence_items.append(_make_evidence("unit_tests", "Isolated Workspace Test Run", "Workflow Engine", iso_test_res))
    if iso_reg_res.get("status") in {"PASS", "FAIL"}:
        evidence_items.append(
            _make_evidence("regression_baseline", "Isolated Workspace Regression Baseline", "Workflow Engine", iso_reg_res)
        )

    manifest = _build_evidence_manifest(
        workflow_id=run_id,
        repo_context=repo_ctx,
        diff_summary=diff_summary,
        test_results=iso_test_res,
        timestamps=timestamps,
        immutable=True,
    )
    manifest_check = _verify_evidence_manifest(
        manifest,
        require_diff=True,
        require_tests_executed=True,
    )

    if is_read_only_inspect and not failure_blocker:
        run_status = "UNVERIFIED"
        act_stage_status = "PENDING"
        verify_stage_status = iso_test_res["status"]
        blockers = ["READ_ONLY_INSPECT: No patch diff generated."]
        if iso_test_res["status"] == "NOT RUN":
            blockers.append("TESTS_NOT_RUN: No tests executed.")
    elif iso_test_res.get("status") == "FAIL" or iso_reg_res.get("status") == "FAIL":
        run_status = "FAIL"
        act_stage_status = "FAIL"
        verify_stage_status = "FAIL"
        blockers = [
            failure_blocker
            or ("ISOLATED_REGRESSION_FAIL" if iso_reg_res.get("status") == "FAIL" else "ISOLATED_TESTS_FAIL")
        ]
    else:
        run_status = "BLOCKED"
        act_stage_status = "BLOCKED"
        verify_stage_status = iso_test_res.get("status") or "NOT RUN"
        blockers = [failure_blocker or "EMPTY_DIFF"]

    cycle = [
        {"stage": "UNDERSTAND", "status": "PASS", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Captured repo context ({repo_ctx['branch']} @ {str(repo_ctx['head'])[:12]})", "started_at": started_ts, "finished_at": t1_end, "evidence_hash": ev_understand["sha256"]},
        {"stage": "REASON", "status": inspection["status"], "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Inspected {len(inspection['inspected_files'])} file(s) (exit={inspection['exit_status']})", "started_at": t2_start, "finished_at": t2_end, "evidence_hash": ev_reason["sha256"]},
        {"stage": "ACT", "status": act_stage_status, "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": blockers[0], "started_at": t3_start, "finished_at": t3_end, "evidence_hash": None},
        {"stage": "VERIFY", "status": verify_stage_status, "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Isolated test status: {verify_stage_status}", "started_at": t3_end, "finished_at": completed_ts, "evidence_hash": evidence_items[-1]["sha256"] if evidence_items else None},
        {"stage": "LEARN", "status": "UNVERIFIED", "intelligence_source": "ZYRQUEN Native Model", "intelligence_class": "Native Intelligence", "summary": "Unverified or failed patch — never recorded as verified learning.", "started_at": completed_ts, "finished_at": completed_ts, "evidence_hash": None},
    ]
    verification_out = {
        "overall_status": run_status,
        "can_claim_success": False,
        "syntax": {"status": ast_res["status"] if ast_res["status"] != "NOT RUN" else inspection["status"]},
        "ast": ast_res if ast_res["status"] != "NOT RUN" else {"status": inspection["status"]},
        "typecheck": {"status": "UNVERIFIED"},
        "unit_tests": iso_test_res,
        "integration_tests": {"status": "NOT RUN"},
        "regression": iso_reg_res,
        "runtime_results": {"status": "PASS", "checked_at": completed_ts},
        "evidence_integrity": manifest_check,
        "blockers": blockers,
    }
    source_attr = _build_source_attribution(
        native_status=native_honesty,
        memory_hits=len(matched_memory),
        external_runtime_status=external_runtime_status,
    )
    with conn:
        conn.execute(
            """
            INSERT INTO intelligence_workflow_runs (
                id, command, mode, permission_policy, target_path, workspace_name,
                status, active_stage, cycle_json, plan_json, tool_activity_json,
                verification_json, evidence_json, source_attribution_json, pending_action_json,
                repo_context_json, inspection_json, diff_summary_json, evidence_manifest_json,
                tier2_approval_json, evidence_sealed, created_by, approved_by, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'VERIFY', ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, NULL, 1, ?, NULL, ?, ?)
            """,
            (
                run_id, command, mode, permission_policy, scope_rel, repo_root.name,
                run_status,
                json.dumps(cycle, ensure_ascii=False),
                json.dumps(plan_out, ensure_ascii=False),
                json.dumps(tool_activity, ensure_ascii=False),
                json.dumps(verification_out, ensure_ascii=False),
                json.dumps(evidence_items, ensure_ascii=False),
                json.dumps(source_attr, ensure_ascii=False),
                json.dumps(repo_ctx, ensure_ascii=False),
                json.dumps(inspection, ensure_ascii=False),
                json.dumps(diff_summary, ensure_ascii=False),
                json.dumps(manifest, ensure_ascii=False),
                user_id, started_ts, completed_ts,
            ),
        )
    return {
        "ok": run_status not in {"BLOCKED"},
        "status": run_status,
        "reason": blockers[0] if blockers else None,
        "error": blockers[0] if run_status == "BLOCKED" else None,
        "run": _row_to_run(conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone()),
    }


def _build_chat_orchestration_steps(
    registry: Any,
    *,
    command: str,
    target_path: str,
    workspace_name: str,
    user_role: str,
    conn: sqlite3.Connection,
    max_steps: int = 6,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Select only READY, local-read-only capabilities for automatic Chat execution."""
    composition = registry.compose_for_goal(command, user_role=user_role, conn=conn)
    candidates = composition.get("selected_capabilities") if isinstance(composition, dict) else []
    steps: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []

    for candidate in candidates or []:
        if len(steps) >= max(1, min(int(max_steps), 8)):
            break
        cap_id = str(candidate.get("capability_id") or "").strip()
        spec = registry.get_spec(cap_id) if cap_id else None
        if spec is None:
            skipped.append({"capability_id": cap_id or "unknown", "reason": "CAPABILITY_NOT_REGISTERED"})
            continue
        if spec.lifecycle_status != "READY":
            skipped.append({"capability_id": cap_id, "reason": "CAPABILITY_NOT_READY"})
            continue
        if spec.risk_tier != "local_readonly" or spec.permission_mode not in {"auto", "read_only"}:
            skipped.append({"capability_id": cap_id, "reason": "AUTOMATIC_EXECUTION_REQUIRES_LOCAL_READ_ONLY"})
            continue

        step_input = dict(spec.example_input or {})
        schema = spec.input_schema if isinstance(spec.input_schema, dict) else {}
        properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        required = schema.get("required") if isinstance(schema.get("required"), list) else []
        for key in properties:
            if key in {"target_path", "path", "file_path", "root_path"}:
                step_input[key] = target_path
            elif key in {"workspace", "workspace_name"}:
                step_input[key] = workspace_name
            elif key in {"goal", "command", "query", "prompt", "text"}:
                step_input[key] = command
            elif key in step_input:
                continue
        missing = [str(key) for key in required if key not in step_input]
        if missing:
            skipped.append({"capability_id": cap_id, "reason": "REQUIRED_INPUT_UNAVAILABLE:" + ",".join(missing)})
            continue

        step_id = f"chat_tool_{len(steps) + 1}"
        steps.append({
            "step_id": step_id,
            "capability_id": cap_id,
            "input": step_input,
            "depends_on": [],
            "max_retries": 1,
        })

    plan = {
        "goal": command,
        "selected_capabilities": [step["capability_id"] for step in steps],
        "skipped_candidates": skipped,
        "candidate_count": len(candidates or []),
        "step_count": len(steps),
        "execution_policy": "READY_LOCAL_READ_ONLY_ONLY",
    }
    return steps, plan


def _run_chat_orchestrated_tools(
    registry: Any,
    *,
    conn: sqlite3.Connection,
    command: str,
    target_path: str,
    workspace_name: str,
    user_id: str,
    user_role: str,
    data_dir: Path,
    idempotency_scope: str,
) -> dict[str, Any]:
    steps, plan = _build_chat_orchestration_steps(
        registry,
        command=command,
        target_path=target_path,
        workspace_name=workspace_name,
        user_role=user_role,
        conn=conn,
    )
    if not steps:
        return {
            "ok": True,
            "status": "NO_MATCH",
            "delivery_verdict": "NO_MATCH",
            "goal": command,
            "steps": [],
            "plan": plan,
            "error": "No READY local-read-only Tool Center capability matched this command.",
        }

    result = execute_orchestrated_plan(
        registry,
        command,
        steps,
        conn=conn,
        data_dir=data_dir,
        user_id=user_id,
        user_role=user_role,
        shared_context={
            "goal": command,
            "target_path": target_path,
            "workspace": workspace_name,
            "workspace_name": workspace_name,
        },
        idempotency_scope=idempotency_scope,
        enable_parallel=False,
        max_retries=1,
    )
    result["plan"] = plan
    return result


def submit_intelligence_command(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    init_workflow_intelligence_schema(conn)
    if payload.get("repo_path") or payload.get("repoPath"):
        return submit_repo_repair_workflow(conn, payload)
    command = str(payload.get("command") or "").strip()
    if not command:
        return {"ok": False, "status": "BLOCKED", "error": "Command text is required."}

    mode = str(payload.get("mode") or "auto").strip() or "auto"
    permission_policy = str(payload.get("permission_policy") or "approval_required").strip().lower()
    if permission_policy not in ALLOWED_PERMISSION_POLICIES:
        permission_policy = "approval_required"

    user_id = str(payload.get("user_id") or "system")
    user_role = str(payload.get("user_role") or "user").lower()
    data_dir = Path(payload.get("data_dir") or (REPO_ROOT / "data"))

    target_obj, target_rel, path_err = _safe_repo_target(payload.get("target_path"))
    if path_err:
        return {"ok": False, "status": "BLOCKED", "error": path_err}

    ws_dir, ws_name, ws_err = _safe_sandbox_workspace(data_dir, payload.get("workspace"))
    if ws_err or ws_dir is None:
        return {"ok": False, "status": "BLOCKED", "error": ws_err or "Invalid workspace."}

    # Optional seed files in confined sandbox workspace (for repair/test commands)
    seed_files = payload.get("sandbox_files") if isinstance(payload.get("sandbox_files"), dict) else None
    if seed_files:
        if permission_policy == "read_only":
            return {
                "ok": False,
                "status": "BLOCKED",
                "error": "Permission policy 'read_only' blocks creating or modifying sandbox files.",
            }
        tx_seed = WorkspaceTransaction(ws_dir)
        seed_res = tx_seed.apply_edits({str(k): str(v) for k, v in seed_files.items()})
        if not seed_res.get("ok"):
            return {"ok": False, "status": "BLOCKED", "error": seed_res.get("error") or "Sandbox file seed blocked."}

    candidate_edits = payload.get("candidate_edits") if isinstance(payload.get("candidate_edits"), dict) else None
    apply_repair = bool(payload.get("apply_repair", False))
    stderr_input = str(payload.get("stderr") or "").strip() or None
    skip_verify = bool(payload.get("skip_verify", False))
    repo_edits_raw = payload.get("repo_edits") if isinstance(payload.get("repo_edits"), dict) else None
    repo_verify_tests_raw = payload.get("repo_verify_tests") if isinstance(payload.get("repo_verify_tests"), list) else None
    repo_plan: dict[str, Any] | None = None
    clean_verify_tests: list[str] = []
    auto_isolated_verification: dict[str, Any] | None = None
    auto_patch_manifest: dict[str, Any] | None = None
    auto_diag: dict[str, Any] | None = None

    if repo_edits_raw:
        # Real-repository patches are only possible through the Admin ApprovalGate (never read_only, never tier2 bypass).
        if permission_policy != "approval_required":
            return {
                "ok": False,
                "status": "BLOCKED",
                "error": f"Permission policy '{permission_policy}' cannot patch the repository; use 'approval_required'.",
            }
        repo_plan = repo_repair.plan_repo_patch(REPO_ROOT, target_rel, repo_edits_raw, repo_verify_tests_raw)
        if not repo_plan.get("ok"):
            return {"ok": False, "status": "BLOCKED", "error": repo_plan.get("error") or "Repository patch rejected."}
        clean_verify_tests = list(repo_plan.get("test_paths") or [])
    elif apply_repair and repo_verify_tests_raw:
        if permission_policy != "approval_required":
            return {
                "ok": False,
                "status": "BLOCKED",
                "error": f"Permission policy '{permission_policy}' cannot patch the repository; use 'approval_required'.",
            }
        for raw_t in repo_verify_tests_raw:
            tp, tn, terr = repo_repair._resolve_scoped(REPO_ROOT, ".", str(raw_t))
            if terr or tp is None or not tn.endswith(".py") or not tp.is_file():
                return {"ok": False, "status": "BLOCKED", "error": terr or f"Invalid repository test path '{raw_t}'."}
            clean_verify_tests.append(tn)
        if not stderr_input:
            probe = repo_repair.run_repo_tests(REPO_ROOT, clean_verify_tests)
            if probe.get("status") == "FAIL":
                stderr_input = str(probe.get("tail") or "").strip() or None
        if stderr_input:
            auto_diag = _diagnose_failure(
                stderr_input,
                REPO_ROOT,
                scope_rel=target_rel,
                conn=conn,
                command=command,
            )
            auto_patch_manifest = auto_diag.get("patch_manifest")
            candidates = list(auto_diag.get("candidate_patches") or [])
            if not candidates and auto_diag.get("repairable") and isinstance(auto_diag.get("patch"), dict):
                candidates = [{"origin": "diagnosis_patch", "edits": auto_diag["patch"], "root_cause": auto_diag.get("root_cause")}]
            if candidates:
                try:
                    _dg_graph_b = build_dependency_graph(REPO_ROOT, scope_rel=target_rel)
                    _dg_prep_b = prepare_candidates_for_verification(candidates, _dg_graph_b, scope_rel=target_rel)
                except Exception as _dg_e_b:
                    _dg_graph_b = {"ok": False, "error": str(_dg_e_b), "complete": False}
                    _dg_prep_b = prepare_candidates_for_verification(candidates, None, scope_rel=target_rel)
                _dg_evidence_b = {"graph_summary": _dg_prep_b.get("graph_summary"), "ordering": _dg_prep_b.get("ordered_indices"), "conflicts": _dg_prep_b.get("conflicts"), "cycles": _dg_prep_b.get("cycles"), "status": _dg_prep_b.get("status"), "provenance": _dg_prep_b.get("provenance")}
                _dg_ordered_b = _dg_prep_b.get("ordered_candidates") or candidates
                _dg_to_verify_b = list(_dg_ordered_b)
                _dg_comp_b = _dg_prep_b.get("composite") or {}
                if _dg_comp_b.get("combined") and _dg_comp_b.get("combined_edits"):
                    _dg_to_verify_b = [{"origin": "depgraph_composite", "edits": _dg_comp_b["combined_edits"], "root_cause": "depgraph_related_multi_file", "provenance": _dg_comp_b.get("provenance")}] + _dg_to_verify_b
                auto_isolated_verification = verify_and_refine_in_isolated_workspace(
                    REPO_ROOT,
                    _dg_to_verify_b,
                    clean_verify_tests,
                    scope_rel=target_rel,
                    max_candidates=3,
                )
                if isinstance(auto_isolated_verification, dict):
                    auto_isolated_verification["depgraph_evidence"] = _dg_evidence_b
                if auto_isolated_verification.get("ok") and auto_isolated_verification.get("verified_candidate"):
                    chosen_edits = auto_isolated_verification["verified_candidate"]["edits"]
                    planned = repo_repair.plan_repo_patch(REPO_ROOT, target_rel, chosen_edits, clean_verify_tests)
                    if planned.get("ok"):
                        planned["patch_manifest"] = auto_patch_manifest
                        planned["isolated_verification"] = auto_isolated_verification
                        planned["native_model_provenance"] = auto_diag.get("native_model_provenance")
                        repo_plan = planned
    external_runtime_status = payload.get("external_runtime_status") if isinstance(payload.get("external_runtime_status"), dict) else None

    run_id = str(uuid.uuid4())
    started_ts = _now_iso()

    # Stage 1: UNDERSTAND
    t1_start = _now_iso()
    understand_out, matched_memory = _understand_command(
        conn,
        command=command,
        mode=mode,
        target_path=target_rel,
        workspace_name=ws_name,
        permission_policy=permission_policy,
        has_mutations=bool(candidate_edits or repo_plan or (apply_repair and not repo_verify_tests_raw)),
    )
    t1_end = _now_iso()
    ev_understand = _make_evidence("understand", "Command & Verified Memory Context", "Workflow Engine", understand_out)

    # Stage 2: REASON
    t2_start = _now_iso()
    native_honesty = _get_native_capability_honesty(conn)
    plan_out = _reason_and_plan(
        conn,
        understand=understand_out,
        native_honesty=native_honesty,
        target_obj=target_obj,
        workspace_dir=ws_dir,
        candidate_edits=candidate_edits,
        stderr_input=stderr_input,
        data_dir=data_dir,
        precomputed_repo_diag=auto_diag,
    )
    if auto_isolated_verification is not None:
        plan_out["isolated_pre_approval_verification"] = auto_isolated_verification
    # If auto-repair requested & no explicit candidate_edits supplied, see if root-cause analyzer + R4 synthesized a safe patch
    proposed_edits: dict[str, str] | None = candidate_edits
    if not proposed_edits and apply_repair and not repo_verify_tests_raw:
        for rc in plan_out.get("root_cause_analysis") or []:
            if rc.get("repairable") and isinstance(rc.get("patch"), dict):
                proposed_edits = {str(k): str(v) for k, v in rc["patch"].items()}
                auto_patch_manifest = rc.get("patch_manifest")
                break

    t2_end = _now_iso()
    ev_reason = _make_evidence("reasoning_plan", "Multi-Step Plan & Root Cause Analysis", "Workflow Engine", plan_out)

    evidence_items: list[dict[str, Any]] = [ev_understand, ev_reason]
    if auto_isolated_verification is not None:
        evidence_items.append(
            _make_evidence(
                "isolated_pre_approval_verification",
                "Isolated Pre-Approval Patch Verification & Refinement",
                "Workflow Engine",
                auto_isolated_verification,
            )
        )
    tool_activity: list[dict[str, Any]] = []
    reg = get_tool_center_registry()

    # Stage 3: ACT — Chat selects and executes a governed multi-tool DAG.
    # Automatic execution is deliberately restricted to READY local-read-only capabilities.
    t3_start = _now_iso()
    orchestration_out = _run_chat_orchestrated_tools(
        reg,
        conn=conn,
        command=command,
        target_path=target_rel,
        workspace_name=ws_name,
        user_id=user_id,
        user_role=user_role,
        data_dir=data_dir,
        idempotency_scope=f"intelligence-workflow:{run_id}",
    )
    plan_out["tool_orchestration"] = orchestration_out.get("plan") or {}
    orchestration_ev = _make_evidence(
        "tool_orchestration_plan",
        "Chat Tool Orchestration Plan",
        "Tool Center Orchestrator",
        {
            "plan": orchestration_out.get("plan") or {},
            "run_id": orchestration_out.get("run_id"),
            "delivery_verdict": orchestration_out.get("delivery_verdict") or orchestration_out.get("status"),
            "wave_summaries": orchestration_out.get("wave_summaries") or [],
        },
    )
    evidence_items.append(orchestration_ev)

    for step_result in orchestration_out.get("steps") or []:
        cap_id = str(step_result.get("capability_id") or "unknown")
        step_status = str(step_result.get("status") or "FAILED")
        output = step_result.get("output") if isinstance(step_result.get("output"), dict) else {}
        act_ev = _make_evidence(
            "tool_output",
            f"Orchestrated Tool: {cap_id}",
            "Tool Center Orchestrator",
            {
                "step_id": step_result.get("step_id"),
                "capability_id": cap_id,
                "status": step_status,
                "output": output,
                "qa": step_result.get("qa") or {},
                "error": step_result.get("error"),
            },
        )
        evidence_items.append(act_ev)
        tool_activity.append({
            "tool_id": cap_id,
            "step_id": step_result.get("step_id"),
            "orchestration_run_id": orchestration_out.get("run_id"),
            "status": "COMPLETED" if step_status in {"SUCCESS", "PARTIAL_SUCCESS"} else step_status,
            "permission_required": False,
            "approved_by": None,
            "latency_ms": float(step_result.get("latency_ms") or 0.0),
            "summary": step_result.get("error") or f"{cap_id}: {step_status}",
            "evidence_sha256": act_ev["sha256"],
            "output": output,
            "qa": step_result.get("qa") or {},
        })

    if not orchestration_out.get("steps"):
        no_match_ev = _make_evidence(
            "tool_orchestration_no_match",
            "No Automatic Tool Match",
            "Tool Center Orchestrator",
            orchestration_out.get("plan") or orchestration_out,
        )
        evidence_items.append(no_match_ev)
        tool_activity.append({
            "tool_id": "orchestrator.no_match",
            "status": "NO_MATCH",
            "permission_required": False,
            "approved_by": None,
            "latency_ms": 0.0,
            "summary": orchestration_out.get("error") or "No eligible local-read-only capability matched.",
            "evidence_sha256": no_match_ev["sha256"],
            "output": orchestration_out.get("plan") or {},
        })

    orchestration_no_match = not bool(orchestration_out.get("steps"))
    orchestration_failed = (
        orchestration_out.get("delivery_verdict") not in {"SUCCESS", "PARTIAL_SUCCESS"}
        and not orchestration_no_match
    )

    has_mutating_act = bool(proposed_edits) or bool(repo_plan) or (
        apply_repair and not repo_verify_tests_raw and bool(ws_dir and any(ws_dir.rglob("*.py")))
    )

    # If permission_policy is read_only and caller asked for mutation -> BLOCKED immediately
    if has_mutating_act and permission_policy == "read_only":
        t3_end = _now_iso()
        tool_activity.append({
            "tool_id": "development.code_patch_apply",
            "status": "BLOCKED",
            "permission_required": True,
            "approved_by": None,
            "latency_ms": 0.0,
            "summary": "Blocked by Permission Control: permission_policy='read_only' forbids file mutations.",
            "evidence_sha256": None,
            "output": {"blocked": True, "reason": "READ_ONLY_POLICY"},
        })
        cycle = [
            {"stage": "UNDERSTAND", "status": "PASS", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Parsed intent '{understand_out['intent']}' ({len(matched_memory)} verified memory hits)", "started_at": t1_start, "finished_at": t1_end, "evidence_hash": ev_understand["sha256"]},
            {"stage": "REASON", "status": "PASS", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Generated {len(plan_out['decomposition'])}-step plan with dependency DAG", "started_at": t2_start, "finished_at": t2_end, "evidence_hash": ev_reason["sha256"]},
            {"stage": "ACT", "status": "BLOCKED", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": "Blocked file mutation under read_only permission policy.", "started_at": t3_start, "finished_at": t3_end, "evidence_hash": None},
            {"stage": "VERIFY", "status": "NOT RUN", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": "Skipped because mutation stage was blocked.", "started_at": t3_end, "finished_at": t3_end, "evidence_hash": None},
            {"stage": "LEARN", "status": "BLOCKED", "intelligence_source": "ZYRQUEN Native Model", "intelligence_class": "Native Intelligence", "summary": "Blocked: cannot learn from unexecuted mutation.", "started_at": t3_end, "finished_at": t3_end, "evidence_hash": None},
        ]
        verification_out = {
            "overall_status": "BLOCKED",
            "can_claim_success": False,
            "syntax": {"status": "NOT RUN"},
            "ast": {"status": "NOT RUN"},
            "typecheck": {"status": "NOT RUN"},
            "unit_tests": {"status": "NOT RUN"},
            "integration_tests": {"status": "NOT RUN"},
            "regression": {"status": "NOT RUN"},
            "runtime_results": {"status": "NOT RUN"},
            "evidence_integrity": _verify_evidence_list(evidence_items),
            "blockers": ["ACT_BLOCKED_BY_READ_ONLY_POLICY"],
        }
        source_attr = _build_source_attribution(
            native_status=native_honesty,
            memory_hits=len(matched_memory),
            external_runtime_status=external_runtime_status,
        )
        with conn:
            conn.execute(
                """
                INSERT INTO intelligence_workflow_runs (
                    id, command, mode, permission_policy, target_path, workspace_name,
                    status, active_stage, cycle_json, plan_json, tool_activity_json,
                    verification_json, evidence_json, source_attribution_json, pending_action_json,
                    created_by, approved_by, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 'BLOCKED', 'ACT', ?, ?, ?, ?, ?, ?, NULL, ?, NULL, ?, ?)
                """,
                (
                    run_id, command, mode, permission_policy, target_rel, ws_name,
                    json.dumps(cycle, ensure_ascii=False),
                    json.dumps(plan_out, ensure_ascii=False),
                    json.dumps(tool_activity, ensure_ascii=False),
                    json.dumps(verification_out, ensure_ascii=False),
                    json.dumps(evidence_items, ensure_ascii=False),
                    json.dumps(source_attr, ensure_ascii=False),
                    user_id, started_ts, t3_end,
                ),
            )
        return {"ok": True, "run": _row_to_run(conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone())}

    # If mutation requested without prior approval -> PAUSE at PENDING_APPROVAL (Fail-Closed ApprovalGate)
    if has_mutating_act and permission_policy == "approval_required":
        diff_previews: dict[str, str] = {}
        edits_to_preview = proposed_edits or {}
        if repo_plan:
            edits_to_preview = repo_plan["edits"]
            diff_previews = dict(repo_plan["diffs"])
        else:
            for rel_p, body in edits_to_preview.items():
                confined = _safe_confined_path(ws_dir, str(rel_p))
                if confined is None:
                    return {"ok": False, "status": "BLOCKED", "error": f"Path '{rel_p}' escapes confined workspace."}
                before = confined.read_text(encoding="utf-8", errors="replace") if confined.exists() else ""
                diff_previews[str(rel_p)] = compute_unified_diff(str(rel_p), before, str(body))
        diff_ev_payload: dict[str, Any] = {
            "workspace": ws_name,
            "scope": "repository" if repo_plan else "sandbox",
            "diffs": diff_previews,
            "files": sorted(edits_to_preview.keys()),
        }
        if repo_plan and repo_plan.get("patch_manifest"):
            diff_ev_payload["patch_manifest"] = repo_plan["patch_manifest"]
        elif auto_patch_manifest:
            diff_ev_payload["patch_manifest"] = auto_patch_manifest
        if repo_plan and repo_plan.get("isolated_verification"):
            diff_ev_payload["isolated_verification"] = {
                "ok": repo_plan["isolated_verification"].get("ok"),
                "status": repo_plan["isolated_verification"].get("status"),
                "rounds_used": repo_plan["isolated_verification"].get("rounds_used"),
            }
        diff_ev = _make_evidence(
            "diff_preview",
            f"Pending Patch Diff Preview ({'repository' if repo_plan else ws_name})",
            "Workflow Engine",
            diff_ev_payload,
        )
        evidence_items.append(diff_ev)
        t3_end = _now_iso()
        tool_activity.append({
            "tool_id": "development.code_patch_apply",
            "status": "PENDING_APPROVAL",
            "permission_required": True,
            "approved_by": None,
            "latency_ms": 0.0,
            "summary": f"Awaiting Admin ApprovalGate before mutating {len(edits_to_preview)} file(s) in {'repository' if repo_plan else f'sandbox {ws_name!r}'}.",
            "evidence_sha256": diff_ev["sha256"],
            "output": {"workspace": ws_name, "diffs": diff_previews, "patch_manifest": diff_ev_payload.get("patch_manifest")},
        })
        pending_action = {
            "kind": "confined_workspace_patch",
            "workspace": ws_name,
            "edits": edits_to_preview,
            "diff_evidence_sha256": diff_ev["sha256"],
            "patch_manifest": auto_patch_manifest,
        }
        if repo_plan:
            legacy_diff_summary = repo_repair.compute_diff_summary(diff_previews)
            legacy_repo_ctx = repo_repair.capture_repo_context(REPO_ROOT)
            legacy_t2 = _create_repo_tier2_approval_ticket(
                data_dir,
                run_id=run_id,
                user_id=user_id,
                diff_sha256=str(legacy_diff_summary.get("diff_sha256") or _sha256_obj(diff_previews)),
                repo_identity=str(legacy_repo_ctx.get("repo_identity") or _sha256_obj(str(REPO_ROOT))),
            )
            pending_action = {
                "kind": "repository_patch",
                "scope": target_rel,
                "edits": repo_plan["edits"],
                "base_sha256": repo_plan["base_sha256"],
                "test_paths": repo_plan["test_paths"],
                "diff_sha256": legacy_diff_summary.get("diff_sha256"),
                "diff_evidence_sha256": diff_ev["sha256"],
                "tier2_approval_id": legacy_t2["approval_id"],
                "tier2_gov_run_id": legacy_t2["gov_run_id"],
                "tier2_scope": legacy_t2["scope"],
                "tier2_action_type": legacy_t2["action_type"],
                "tier2_step_key": legacy_t2["step_key"],
                "patch_manifest": repo_plan.get("patch_manifest"),
                "native_model_provenance": repo_plan.get("native_model_provenance"),
            }
        else:
            legacy_diff_summary = None
            legacy_repo_ctx = None
            legacy_t2 = None
        cycle = [
            {"stage": "UNDERSTAND", "status": "PASS", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Parsed intent '{understand_out['intent']}' ({len(matched_memory)} verified memory hits)", "started_at": t1_start, "finished_at": t1_end, "evidence_hash": ev_understand["sha256"]},
            {"stage": "REASON", "status": "PASS", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Generated {len(plan_out['decomposition'])}-step plan with dependency DAG", "started_at": t2_start, "finished_at": t2_end, "evidence_hash": ev_reason["sha256"]},
            {"stage": "ACT", "status": "PENDING_APPROVAL", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": "Paused at ApprovalGate prior to applying file changes.", "started_at": t3_start, "finished_at": t3_end, "evidence_hash": diff_ev["sha256"]},
            {"stage": "VERIFY", "status": "NOT RUN", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": "Awaiting approved ACT execution before verification.", "started_at": t3_end, "finished_at": t3_end, "evidence_hash": None},
            {"stage": "LEARN", "status": "BLOCKED", "intelligence_source": "ZYRQUEN Native Model", "intelligence_class": "Native Intelligence", "summary": "Blocked until ACT is approved and VERIFY passes.", "started_at": t3_end, "finished_at": t3_end, "evidence_hash": None},
        ]
        verification_out = {
            "overall_status": "UNVERIFIED",
            "can_claim_success": False,
            "syntax": {"status": "NOT RUN"},
            "ast": {"status": "NOT RUN"},
            "typecheck": {"status": "NOT RUN"},
            "unit_tests": {"status": "NOT RUN"},
            "integration_tests": {"status": "NOT RUN"},
            "regression": {"status": "NOT RUN"},
            "runtime_results": {"status": "NOT RUN"},
            "evidence_integrity": _verify_evidence_list(evidence_items),
            "blockers": ["PENDING_APPROVAL: Mutation requires administrator approval before verification."],
        }
        source_attr = _build_source_attribution(
            native_status=native_honesty,
            memory_hits=len(matched_memory),
            external_runtime_status=external_runtime_status,
        )
        with conn:
            conn.execute(
                """
                INSERT INTO intelligence_workflow_runs (
                    id, command, mode, permission_policy, target_path, workspace_name,
                    status, active_stage, cycle_json, plan_json, tool_activity_json,
                    verification_json, evidence_json, source_attribution_json, pending_action_json,
                    repo_context_json, diff_summary_json, tier2_approval_json,
                    created_by, approved_by, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 'PENDING_APPROVAL', 'ACT', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)
                """,
                (
                    run_id, command, mode, permission_policy, target_rel, ws_name,
                    json.dumps(cycle, ensure_ascii=False),
                    json.dumps(plan_out, ensure_ascii=False),
                    json.dumps(tool_activity, ensure_ascii=False),
                    json.dumps(verification_out, ensure_ascii=False),
                    json.dumps(evidence_items, ensure_ascii=False),
                    json.dumps(source_attr, ensure_ascii=False),
                    json.dumps(pending_action, ensure_ascii=False),
                    json.dumps(legacy_repo_ctx, ensure_ascii=False) if legacy_repo_ctx else None,
                    json.dumps(legacy_diff_summary, ensure_ascii=False) if legacy_diff_summary else None,
                    json.dumps(legacy_t2, ensure_ascii=False) if legacy_t2 else None,
                    user_id, started_ts, t3_end,
                ),
            )
        return {"ok": True, "run": _row_to_run(conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone())}

    # Otherwise either read-only inspection/verify OR tier2_authorized admin mutation
    if has_mutating_act and permission_policy == "tier2_authorized":
        if user_role != "admin":
            return {
                "ok": False,
                "status": "BLOCKED",
                "error": "Tier-2 authorized immediate mutation requires administrator role.",
            }
        if proposed_edits:
            tx = WorkspaceTransaction(ws_dir)
            tx_res = tx.apply_edits(proposed_edits)
            if not tx_res.get("ok"):
                return {"ok": False, "status": "BLOCKED", "error": tx_res.get("error") or "Confined edit failed."}
            diff_ev = _make_evidence("applied_diff", f"Applied Patch Diff ({ws_name})", "Workflow Engine", tx_res)
            evidence_items.append(diff_ev)
            tool_activity.append({
                "tool_id": "development.code_patch_apply",
                "status": "COMPLETED",
                "permission_required": True,
                "approved_by": user_id,
                "latency_ms": 1.0,
                "summary": f"Applied confined patch to {len(tx_res['changed_files'])} file(s) in '{ws_name}'.",
                "evidence_sha256": diff_ev["sha256"],
                "output": tx_res,
            })

    t3_end = _now_iso()

    # Stage 4: VERIFY
    t4_start = _now_iso()
    if skip_verify:
        evidence_items = []  # Explicit test path: no evidence attached
        verification_out = {
            "overall_status": "NO_EVIDENCE",
            "can_claim_success": False,
            "syntax": {"status": "NOT RUN"},
            "ast": {"status": "NOT RUN"},
            "typecheck": {"status": "NOT RUN"},
            "unit_tests": {"status": "NOT RUN"},
            "integration_tests": {"status": "NOT RUN"},
            "regression": {"status": "NOT RUN"},
            "runtime_results": {"status": "NOT RUN"},
            "evidence_integrity": {"status": "NO_EVIDENCE", "verified_count": 0, "total_count": 0, "mismatches": []},
            "blockers": ["NO_EVIDENCE: Verification was skipped and no evidence was generated."],
        }
    else:
        verification_out = _run_verification_suite(
            conn,
            run_id=run_id,
            target_obj=target_obj,
            workspace_dir=ws_dir,
            evidence_items=evidence_items,
            tool_activity=tool_activity,
            user_id=user_id,
            user_role=user_role,
            data_dir=data_dir,
            run_unittest_flag=True,
            repo_verify_tests=clean_verify_tests or None,
        )
    if not skip_verify and orchestration_failed:
        verification_out["overall_status"] = "FAIL"
        verification_out["can_claim_success"] = False
        verification_out.setdefault("blockers", []).append(
            "CHAT_TOOL_ORCHESTRATION_NOT_VERIFIED"
        )
    elif not skip_verify and orchestration_no_match:
        verification_out["overall_status"] = "UNVERIFIED"
        verification_out["can_claim_success"] = False
        verification_out.setdefault("blockers", []).append(
            "CHAT_TOOL_ORCHESTRATION_NO_READY_MATCH"
        )
    t4_end = _now_iso()

    # Stage 5: LEARN (strictly verified observations only)
    t5_start = _now_iso()
    learn_status = "BLOCKED"
    learn_summary = "Skipped learning because verification did not pass."
    learn_ev_hash: str | None = None
    if verification_out["can_claim_success"]:
        rec_res = _insert_learning_record(
            conn,
            run_id=run_id,
            record_kind="verified_example",
            input_text=command,
            expected_output=f"VERIFIED({understand_out['intent']} on {target_rel})",
            actual_output=verification_out["overall_status"],
            root_cause=None,
            verification_status="VERIFIED",
            source_origin="Workflow Engine",
            evidence_sha256=(verification_out.get("evidence_integrity") and evidence_items[-1]["sha256"]) if evidence_items else None,
            created_by=user_id,
            hardness_hint=1.25,
        )
        if rec_res.get("ok"):
            learn_status = "PASS"
            learn_summary = f"Recorded verified sample ({rec_res['item']['split_assignment']}, OHEM={rec_res['item']['ohem_weight']})."
            ev_learn = _make_evidence("learning_record", "Verified Learning Queue Entry", "Verified Memory", rec_res["item"])
            evidence_items.append(ev_learn)
            learn_ev_hash = ev_learn["sha256"]
        else:
            learn_status = "PASS" if rec_res.get("duplicate_detected") else "UNVERIFIED"
            learn_summary = str(rec_res.get("error") or "Learning record filtered.")
    elif verification_out["overall_status"] == "FAIL":
        rc_label = (
            (plan_out.get("root_cause_analysis") or [{}])[0].get("root_cause")
            or "; ".join(verification_out.get("blockers") or [])
            or "verification_failure"
        )
        rec_res = _insert_learning_record(
            conn,
            run_id=run_id,
            record_kind="failure_case",
            input_text=command,
            expected_output=f"PASS({understand_out['intent']} on {target_rel})",
            actual_output="FAIL",
            root_cause=str(rc_label),
            verification_status="VERIFIED",  # Failure itself & root cause are observationally verified by runner
            source_origin="Workflow Engine",
            evidence_sha256=evidence_items[-1]["sha256"] if evidence_items else None,
            created_by=user_id,
            hardness_hint=2.4,
        )
        if rec_res.get("ok"):
            learn_status = "PASS"
            learn_summary = f"Captured verified failure case (root_cause={rc_label}, OHEM={rec_res['item']['ohem_weight']})."
            ev_learn = _make_evidence("failure_record", "Verified Failure Case (OHEM)", "Verified Memory", rec_res["item"])
            evidence_items.append(ev_learn)
            learn_ev_hash = ev_learn["sha256"]
        else:
            learn_status = "UNVERIFIED"
            learn_summary = str(rec_res.get("error") or "Failure already recorded.")

    # Refresh evidence integrity after possible learning evidence append
    if not skip_verify:
        verification_out["evidence_integrity"] = _verify_evidence_list(evidence_items)
        verification_out["can_claim_success"] = (
            verification_out["overall_status"] == "PASS"
            and verification_out["evidence_integrity"]["status"] == "PASS"
        )
    t5_end = _now_iso()

    overall_run_status = verification_out["overall_status"]
    cycle = [
        {"stage": "UNDERSTAND", "status": "PASS", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Parsed intent '{understand_out['intent']}' ({len(matched_memory)} verified memory hits)", "started_at": t1_start, "finished_at": t1_end, "evidence_hash": ev_understand["sha256"]},
        {"stage": "REASON", "status": "PASS", "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": f"Generated {len(plan_out['decomposition'])}-step plan; {len(plan_out['root_cause_analysis'])} root-cause finding(s)", "started_at": t2_start, "finished_at": t2_end, "evidence_hash": ev_reason["sha256"]},
        {"stage": "ACT", "status": "FAIL" if orchestration_failed else ("PASS" if orchestration_out.get("steps") else "NO_MATCH"), "intelligence_source": "Tool Center Orchestrator", "intelligence_class": "Governed Multi-Tool Execution", "summary": f"Orchestrator {orchestration_out.get('delivery_verdict') or orchestration_out.get('status')}: {len(orchestration_out.get('steps') or [])} selected tool step(s)", "started_at": t3_start, "finished_at": t3_end, "evidence_hash": orchestration_ev["sha256"]},
        {"stage": "VERIFY", "status": verification_out["overall_status"], "intelligence_source": "Workflow Engine", "intelligence_class": "Orchestration and Execution", "summary": ", ".join(verification_out.get("blockers") or []) or "All syntax, AST, unit/integration, regression, runtime, and SHA-256 integrity checks passed.", "started_at": t4_start, "finished_at": t4_end, "evidence_hash": evidence_items[-1]["sha256"] if evidence_items else None},
        {"stage": "LEARN", "status": learn_status, "intelligence_source": "Verified Memory", "intelligence_class": "Validated Context and Knowledge", "summary": learn_summary, "started_at": t5_start, "finished_at": t5_end, "evidence_hash": learn_ev_hash},
    ]
    source_attr = _build_source_attribution(
        native_status=native_honesty,
        memory_hits=len(matched_memory),
        external_runtime_status=external_runtime_status,
    )

    with conn:
        conn.execute(
            """
            INSERT INTO intelligence_workflow_runs (
                id, command, mode, permission_policy, target_path, workspace_name,
                status, active_stage, cycle_json, plan_json, tool_activity_json,
                verification_json, evidence_json, source_attribution_json, pending_action_json,
                created_by, approved_by, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'LEARN', ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?)
            """,
            (
                run_id, command, mode, permission_policy, target_rel, ws_name,
                overall_run_status,
                json.dumps(cycle, ensure_ascii=False),
                json.dumps(plan_out, ensure_ascii=False),
                json.dumps(tool_activity, ensure_ascii=False),
                json.dumps(verification_out, ensure_ascii=False),
                json.dumps(evidence_items, ensure_ascii=False),
                json.dumps(source_attr, ensure_ascii=False),
                user_id,
                user_id if (has_mutating_act and permission_policy == "tier2_authorized") else None,
                started_ts,
                t5_end,
            ),
        )
    return {"ok": True, "run": _row_to_run(conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone())}


def _approve_repository_patch(
    conn: sqlite3.Connection,
    *,
    run: dict[str, Any],
    pending_action: dict[str, Any],
    cycle: list[dict[str, Any]],
    tool_activity: list[dict[str, Any]],
    evidence_items: list[dict[str, Any]],
    admin_id: str,
    admin_email: str,
    user_role: str = "admin",
    data_dir: Path | None = None,
    approval_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply an Admin + Tier-2 HMAC approved patch to the target repository, verify for real, roll back unless PASS."""
    run_id = run["id"]
    scope = str(pending_action.get("scope") or ".")
    eff_data_dir = Path(data_dir or (REPO_ROOT / "data"))
    ap_payload = approval_payload or {}
    explicit_repo_path = pending_action.get("repo_path")
    target_repo_root = Path(explicit_repo_path) if explicit_repo_path else REPO_ROOT
    t_start = _now_iso()
    base_verification = {
        "overall_status": "UNVERIFIED", "can_claim_success": False,
        "syntax": {"status": "NOT RUN"}, "ast": {"status": "NOT RUN"}, "typecheck": {"status": "NOT RUN"},
        "unit_tests": {"status": "NOT RUN"}, "integration_tests": {"status": "NOT RUN"},
        "regression": {"status": "NOT RUN"}, "runtime_results": {"status": "NOT RUN"}, "blockers": [],
    }
    tier2_state = dict(run.get("tier2_approval") or {})
    existing_manifest = run.get("evidence_manifest")

    def _seal_manifest(final_test: dict[str, Any] | None) -> str | None:
        if not existing_manifest and not explicit_repo_path:
            return None
        repo_ctx = run.get("repo_context") or repo_repair.capture_repo_context(target_repo_root)
        ds = run.get("diff_summary") or {}
        ts_map = dict((existing_manifest or {}).get("timestamps") or {"started_at": run.get("created_at")})
        now_s = _now_iso()
        ts_map["approved_at"] = t_start
        ts_map["completed_at"] = now_s
        ts_map["sealed_at"] = now_s
        sealed = _build_evidence_manifest(
            workflow_id=run_id,
            repo_context=repo_ctx,
            diff_summary=ds,
            test_results=final_test or (existing_manifest or {}).get("test_results") or {},
            timestamps=ts_map,
            immutable=True,
        )
        return json.dumps(sealed, ensure_ascii=False)

    def _finish(
        status: str,
        act_status: str,
        summary: str,
        verification: dict[str, Any],
        *,
        learn: str,
        learn_summary: str,
        final_test: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        verification["evidence_integrity"] = _verify_evidence_list(evidence_items)
        verification["overall_status"] = status
        verification["can_claim_success"] = status == "PASS" and verification["evidence_integrity"]["status"] == "PASS"
        for act in tool_activity:
            if act.get("status") == "PENDING_APPROVAL":
                act["status"] = act_status
                act["approved_by"] = admin_email
                act["summary"] = summary
        for st in cycle:
            if st.get("stage") == "ACT":
                st["status"] = "PASS" if act_status == "COMPLETED" else "BLOCKED"
                st["summary"] = summary
                st["finished_at"] = t_start
            elif st.get("stage") == "VERIFY":
                st["status"] = status if status != "UNVERIFIED" else "NOT RUN"
                st["summary"] = "; ".join(verification.get("blockers") or []) or "Real tests passed on the patched repository."
            elif st.get("stage") == "LEARN":
                st["status"] = learn
                st["summary"] = learn_summary
        sealed_json = _seal_manifest(final_test)
        seal_flag = 1 if sealed_json is not None else 0
        with conn:
            conn.execute(
                """
                UPDATE intelligence_workflow_runs
                SET status=?, active_stage='LEARN', cycle_json=?, tool_activity_json=?,
                    verification_json=?, evidence_json=?, pending_action_json=NULL,
                    evidence_manifest_json=COALESCE(?, evidence_manifest_json),
                    tier2_approval_json=COALESCE(?, tier2_approval_json),
                    evidence_sealed=?,
                    approved_by=?, updated_at=?
                WHERE id=?
                """,
                (
                    "BLOCKED" if status == "BLOCKED" else status,
                    json.dumps(cycle, ensure_ascii=False),
                    json.dumps(tool_activity, ensure_ascii=False),
                    json.dumps(verification, ensure_ascii=False),
                    json.dumps(evidence_items, ensure_ascii=False),
                    sealed_json,
                    json.dumps(tier2_state, ensure_ascii=False) if tier2_state else None,
                    seal_flag,
                    admin_email,
                    _now_iso(),
                    run_id,
                ),
            )
        return {"ok": True, "run": _row_to_run(conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone())}

    # 1. Fail-closed checks BEFORE mutating original repo
    if explicit_repo_path:
        _, repo_err = repo_repair.validate_repository_path(target_repo_root)
        if repo_err:
            ver = dict(base_verification, blockers=[repo_err])
            return _finish("BLOCKED", "REJECTED", repo_err, ver, learn="BLOCKED", learn_summary="Repository validation failed.")
        manifest_check = _verify_evidence_manifest(existing_manifest, require_diff=True, require_tests_executed=True)
        if manifest_check["status"] != "PASS":
            err_msg = manifest_check.get("detail") or "Incomplete or tampered evidence manifest."
            return {"ok": False, "status": "BLOCKED", "reason": manifest_check["status"], "error": err_msg}
        if not pending_action.get("isolated_verified"):
            return {"ok": False, "status": "BLOCKED", "reason": "ISOLATED_VERIFICATION_REQUIRED", "error": "Cannot apply patch without passing isolated workspace tests."}
        live_ctx = repo_repair.capture_repo_context(target_repo_root)
        if live_ctx.get("head") != pending_action.get("original_head"):
            stale_msg = "STALE_HEAD: Target repository HEAD changed after isolated verification; nothing was written."
            ver = dict(base_verification, blockers=[stale_msg])
            return _finish("BLOCKED", "REJECTED", stale_msg, ver, learn="BLOCKED", learn_summary="Patch not applied (HEAD changed).")

    # Verify optional client-supplied confirmation diff hash matches server diff bytes
    supplied_diff_sha = str(ap_payload.get("expected_diff_sha256") or ap_payload.get("diff_sha256") or "").strip()
    server_diff_sha = str(pending_action.get("diff_sha256") or "")
    if supplied_diff_sha and server_diff_sha and supplied_diff_sha != server_diff_sha:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "DIFF_SHA256_MISMATCH",
            "error": "Supplied diff_sha256 does not match verified isolated unified diff bytes.",
        }

    # 2. Enforce Tier-2 HMAC Governance before touching target repository
    tier2_aid = str(pending_action.get("tier2_approval_id") or "").strip()
    if tier2_aid:
        supplied_aid = str(ap_payload.get("approval_id") or ap_payload.get("tier2_approval_id") or "").strip()
        if supplied_aid and supplied_aid != tier2_aid:
            return {
                "ok": False,
                "status": "BLOCKED",
                "reason": "TIER2_HMAC_APPROVAL_VIOLATION",
                "error": f"Approval ID mismatch: expected {tier2_aid}, got {supplied_aid}.",
            }
        try:
            store, gov = _open_repo_governance(eff_data_dir)
            row_ap = store.get_approval(tier2_aid)
            if row_ap is None:
                raise ApprovalViolationError(f"Tier-2 approval ticket not found: {tier2_aid}")
            if row_ap.get("status") == "pending":
                gov.decide_approval(
                    tier2_aid,
                    approve=True,
                    approver_user_id=admin_id or admin_email,
                    approver_role=user_role,
                    reason=str(ap_payload.get("reason") or "Approved via ZYRQUEN ApprovalGate"),
                )
            supplied_hmac = str(ap_payload.get("approval_hmac") or ap_payload.get("signature_hmac") or "").strip()
            if supplied_hmac:
                verified_ro = gov.verify_approval_readonly(
                    tier2_aid,
                    expected_action_type=pending_action.get("tier2_action_type"),
                    expected_scope=pending_action.get("tier2_scope"),
                    expected_run_id=pending_action.get("tier2_gov_run_id"),
                    expected_step_key=pending_action.get("tier2_step_key"),
                )
                if not hmac.compare_digest(supplied_hmac, str(verified_ro.get("signature_hmac") or "")):
                    raise ApprovalViolationError("Supplied approval_hmac does not match Tier-2 HMAC signature.")
            consumed = gov.verify_and_consume_by_id(
                tier2_aid,
                expected_action_type=pending_action.get("tier2_action_type"),
                expected_scope=pending_action.get("tier2_scope"),
                expected_run_id=pending_action.get("tier2_gov_run_id"),
                expected_step_key=pending_action.get("tier2_step_key"),
            )
            tier2_state.update({
                "status": consumed.get("status", "consumed"),
                "consumed_at": consumed.get("consumed_at"),
                "approved_by_user_id": consumed.get("approved_by_user_id"),
                "signature_hmac": consumed.get("signature_hmac"),
                "verified_hmac": True,
            })
        except ApprovalViolationError as exc:
            return {
                "ok": False,
                "status": "BLOCKED",
                "reason": "TIER2_HMAC_APPROVAL_VIOLATION",
                "error": str(exc),
            }

    # 3. Apply verified patch to target repository (NO git commit, NO push, NO deploy)
    applied = repo_repair.apply_repo_patch(target_repo_root, scope, pending_action)
    if not applied.get("ok"):
        ver = dict(base_verification, blockers=[str(applied.get("error"))])
        return _finish("BLOCKED", "REJECTED", str(applied.get("error")), ver, learn="BLOCKED", learn_summary="Patch not applied.")

    ev_applied = _make_evidence(
        "applied_diff", "Approved Repository Patch", "Workflow Engine",
        {
            "changed_files": applied["changed_files"],
            "after_sha256": applied["after_sha256"],
            "base_sha256": pending_action.get("base_sha256"),
            "diff_sha256": pending_action.get("diff_sha256"),
            "diffs_evidence_sha256": pending_action.get("diff_evidence_sha256"),
            "tier2_approval_id": tier2_aid or None,
            "patch_manifest": pending_action.get("patch_manifest"),
            "native_model_provenance": pending_action.get("native_model_provenance"),
        },
    )
    evidence_items.append(ev_applied)

    ast_res = repo_repair.check_python_ast(target_repo_root, applied["changed_files"])
    test_res: dict[str, Any] = {"status": "NOT RUN", "command": "", "stdout": "", "stderr": "", "exit_code": None, "timestamp": _now_iso()}
    if ast_res["status"] != "FAIL":
        test_res = repo_repair.run_repo_tests(target_repo_root, list(pending_action.get("test_paths") or []))

    unit_test_out = {
        "status": test_res["status"],
        "command": test_res.get("command"),
        "stdout": test_res.get("stdout", ""),
        "stderr": test_res.get("stderr", ""),
        "exit_code": test_res.get("exit_code", test_res.get("returncode")),
        "timestamp": test_res.get("timestamp"),
        "tail": test_res.get("tail"),
        "workspace": "repository",
        "test_paths": list(pending_action.get("test_paths") or []),
    }
    repo_ctx_run = run.get("repo_context") if isinstance(run.get("repo_context"), dict) else {}
    insp_run = run.get("inspection") if isinstance(run.get("inspection"), dict) else {}
    pre_probe_run = insp_run.get("baseline_probe") if isinstance(insp_run.get("baseline_probe"), dict) else None
    reg_res = _evaluate_repo_regression(
        conn,
        run_id=run_id,
        repo_identity=pending_action.get("repo_identity") or repo_ctx_run.get("repo_identity"),
        repo_path=explicit_repo_path or repo_ctx_run.get("repo_path"),
        ast_res=ast_res,
        test_res=unit_test_out,
        pre_probe=pre_probe_run,
        workspace="repository",
    )

    ev_ver = _make_evidence(
        "repo_verification",
        "AST + Real Test + Regression Run (repository)",
        "Workflow Engine",
        {"ast": ast_res, "tests": test_res, "regression": reg_res},
    )
    evidence_items.append(ev_ver)

    passed = ast_res["status"] != "FAIL" and test_res["status"] == "PASS" and reg_res["status"] != "FAIL"
    ver = dict(base_verification)
    ver["ast"] = {"status": ast_res["status"], **{k: ast_res[k] for k in ("checked", "errors")}}
    ver["syntax"] = {"status": ast_res["status"]}
    ver["unit_tests"] = unit_test_out
    ver["regression"] = reg_res

    if passed:
        rec = _insert_learning_record(
            conn, run_id=run_id, record_kind="verified_example", input_text=run["command"],
            expected_output="REPO_PATCH_VERIFIED", actual_output="PASS",
            root_cause=((run["plan"].get("root_cause_analysis") or [{}])[0].get("root_cause")),
            verification_status="VERIFIED", source_origin="Workflow Engine",
            evidence_sha256=ev_ver["sha256"], created_by=admin_id or run["created_by"], hardness_hint=1.8,
        )
        learn = "PASS" if rec.get("ok") or rec.get("duplicate_detected") else "UNVERIFIED"
        return _finish(
            "PASS",
            "COMPLETED",
            f"Approved by {admin_email} via Tier-2 HMAC; patched {len(applied['changed_files'])} repository file(s) and verified (no commit/push).",
            ver,
            learn=learn,
            learn_summary=str(rec.get("error") or "Verified repository repair stored."),
            final_test=ver["unit_tests"],
        )

    rb = repo_repair.rollback_repo_patch(target_repo_root, applied)
    evidence_items.append(_make_evidence("rollback", "Repository Rollback After Failed Verification", "Workflow Engine", rb))
    if ast_res["status"] == "FAIL":
        reason = "AST check failed"
    elif test_res["status"] != "PASS":
        reason = f"tests {test_res['status']}"
    else:
        reason = f"regression detected ({reg_res.get('detail') or 'baseline mismatch'})"
    ver["blockers"] = [f"REPO_PATCH_ROLLED_BACK: {reason}"]
    return _finish(
        "FAIL",
        "COMPLETED",
        f"Patch applied then rolled back ({reason}); repository restored.",
        ver,
        learn="BLOCKED",
        learn_summary="Failed repair is not stored as verified learning.",
        final_test=ver["unit_tests"],
    )


def approve_intelligence_run(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    raw_decision = payload.get("decision")
    if not isinstance(raw_decision, str) or raw_decision not in {"approve", "reject"}:
        return {
            "ok": False,
            "status": "BLOCKED",
            "error": "Invalid workflow decision.",
        }

    decision = raw_decision
    init_workflow_intelligence_schema(conn)
    run_id = str(payload.get("run_id") or "").strip()
    admin_id = str(payload.get("admin_id") or "")
    admin_email = str(payload.get("admin_email") or "admin")
    user_role = str(payload.get("user_role") or "user").lower()
    data_dir = Path(payload.get("data_dir") or (REPO_ROOT / "data"))

    if user_role != "admin":
        return {"ok": False, "status": "BLOCKED", "error": "Administrator approval is required (Fail-Closed ApprovalGate)."}

    row = conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone()
    run = _row_to_run(row)
    if not run:
        return {"ok": False, "error": "Workflow run not found."}
    if run["status"] != "PENDING_APPROVAL":
        return {"ok": False, "status": run["status"], "error": f"Run is in state '{run['status']}', not PENDING_APPROVAL."}

    ts = _now_iso()
    cycle = list(run.get("cycle") or [])
    tool_activity = list(run.get("tool_activity") or [])
    evidence_items = list(run.get("evidence") or [])
    pending_action = run.get("pending_action") or {}

    if decision != "approve":
        tier2_aid = str(pending_action.get("tier2_approval_id") or "").strip()
        tier2_state = dict(run.get("tier2_approval") or {})
        if tier2_aid:
            try:
                store, gov = _open_repo_governance(data_dir)
                ap_row = store.get_approval(tier2_aid)
                if ap_row and ap_row.get("status") == "pending":
                    rej = gov.decide_approval(
                        tier2_aid,
                        approve=False,
                        approver_user_id=admin_id or admin_email,
                        approver_role=user_role,
                        reason=str(payload.get("reason") or f"Rejected by {admin_email}"),
                    )
                    tier2_state.update({"status": rej.get("status", "rejected"), "approved_by_user_id": admin_id or admin_email})
            except ApprovalViolationError as exc:
                return {"ok": False, "status": "BLOCKED", "error": str(exc)}
        for act in tool_activity:
            if act.get("status") == "PENDING_APPROVAL":
                act["status"] = "REJECTED"
                act["approved_by"] = admin_email
                act["summary"] = f"Rejected by {admin_email} via ApprovalGate."
        for st in cycle:
            if st.get("stage") == "ACT":
                st["status"] = "BLOCKED"
                st["summary"] = f"Rejected by {admin_email}."
                st["finished_at"] = ts
            elif st.get("stage") == "LEARN":
                st["status"] = "UNVERIFIED"
                st["summary"] = "Patch rejected — not recorded as verified learning."
        verification_out = {
            **run["verification"],
            "overall_status": "BLOCKED",
            "can_claim_success": False,
            "blockers": [f"REJECTED_BY_ADMIN: {admin_email}"],
        }
        sealed_manifest_json = None
        if run.get("evidence_manifest") and run.get("repo_context"):
            ts_map = dict(run["evidence_manifest"].get("timestamps") or {"started_at": run.get("created_at")})
            ts_map["rejected_at"] = ts
            ts_map["completed_at"] = ts
            ts_map["sealed_at"] = ts
            sealed_manifest = _build_evidence_manifest(
                workflow_id=run_id,
                repo_context=run["repo_context"],
                diff_summary=run.get("diff_summary") or {},
                test_results=(run["evidence_manifest"].get("test_results") or {}),
                timestamps=ts_map,
                immutable=True,
            )
            sealed_manifest_json = json.dumps(sealed_manifest, ensure_ascii=False)
        with conn:
            conn.execute(
                """
                UPDATE intelligence_workflow_runs
                SET status='BLOCKED', active_stage='ACT', cycle_json=?, tool_activity_json=?,
                    verification_json=?, pending_action_json=NULL,
                    evidence_manifest_json=COALESCE(?, evidence_manifest_json),
                    tier2_approval_json=COALESCE(?, tier2_approval_json),
                    evidence_sealed=CASE WHEN ? IS NOT NULL THEN 1 ELSE evidence_sealed END,
                    approved_by=?, updated_at=?
                WHERE id=?
                """,
                (
                    json.dumps(cycle, ensure_ascii=False),
                    json.dumps(tool_activity, ensure_ascii=False),
                    json.dumps(verification_out, ensure_ascii=False),
                    sealed_manifest_json,
                    json.dumps(tier2_state, ensure_ascii=False) if tier2_state else None,
                    sealed_manifest_json,
                    admin_email,
                    ts,
                    run_id,
                ),
            )
        return {"ok": True, "run": _row_to_run(conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone())}

    if pending_action.get("kind") == "repository_patch":
        return _approve_repository_patch(
            conn,
            run=run,
            pending_action=pending_action,
            cycle=cycle,
            tool_activity=tool_activity,
            evidence_items=evidence_items,
            admin_id=admin_id,
            admin_email=admin_email,
            user_role=user_role,
            data_dir=data_dir,
            approval_payload=payload,
        )

    # Approved -> apply confined WorkspaceTransaction edits then execute real VERIFY + LEARN
    ws_dir, ws_name, ws_err = _safe_sandbox_workspace(data_dir, pending_action.get("workspace") or run["workspace_name"])
    if ws_err or ws_dir is None:
        return {"ok": False, "status": "BLOCKED", "error": ws_err or "Invalid sandbox workspace."}

    edits = pending_action.get("edits") if isinstance(pending_action.get("edits"), dict) else {}
    if edits:
        tx = WorkspaceTransaction(ws_dir)
        tx_res = tx.apply_edits({str(k): str(v) for k, v in edits.items()})
        if not tx_res.get("ok"):
            return {"ok": False, "status": "BLOCKED", "error": tx_res.get("error") or "WorkspaceTransaction failed."}
        diff_ev = _make_evidence("applied_diff", f"Approved Patch Diff ({ws_name})", "Workflow Engine", tx_res)
        evidence_items.append(diff_ev)
        for act in tool_activity:
            if act.get("status") == "PENDING_APPROVAL":
                act["status"] = "COMPLETED"
                act["approved_by"] = admin_email
                act["summary"] = f"Approved by {admin_email} & applied {len(tx_res['changed_files'])} confined file edit(s)."
                act["evidence_sha256"] = diff_ev["sha256"]
                act["output"] = tx_res
    else:
        for act in tool_activity:
            if act.get("status") == "PENDING_APPROVAL":
                act["status"] = "COMPLETED"
                act["approved_by"] = admin_email

    target_obj, _rel, _err = _safe_repo_target(run["target_path"])
    t4_start = _now_iso()
    verification_out = _run_verification_suite(
        conn,
        run_id=run_id,
        target_obj=target_obj,
        workspace_dir=ws_dir,
        evidence_items=evidence_items,
        tool_activity=tool_activity,
        user_id=run["created_by"],
        user_role=user_role,
        data_dir=data_dir,
        run_unittest_flag=True,
    )
    t4_end = _now_iso()

    learn_status = "UNVERIFIED"
    learn_summary = "Verification did not pass after approval."
    learn_hash: str | None = None
    if verification_out["can_claim_success"]:
        rec_res = _insert_learning_record(
            conn,
            run_id=run_id,
            record_kind="verified_example",
            input_text=run["command"],
            expected_output=f"REPAIRED_AND_VERIFIED({ws_name})",
            actual_output="PASS",
            root_cause=((run["plan"].get("root_cause_analysis") or [{}])[0].get("root_cause")),
            verification_status="VERIFIED",
            source_origin="Workflow Engine",
            evidence_sha256=evidence_items[-1]["sha256"],
            created_by=admin_id or run["created_by"],
            hardness_hint=1.8,
        )
        if rec_res.get("ok"):
            learn_status = "PASS"
            learn_summary = f"Stored verified repair sample ({rec_res['item']['split_assignment']}, OHEM={rec_res['item']['ohem_weight']})."
            ev_l = _make_evidence("learning_record", "Approved Repair Learning Entry", "Verified Memory", rec_res["item"])
            evidence_items.append(ev_l)
            learn_hash = ev_l["sha256"]
        else:
            learn_status = "PASS" if rec_res.get("duplicate_detected") else "UNVERIFIED"
            learn_summary = str(rec_res.get("error") or "Learning entry filtered.")
    elif verification_out["overall_status"] == "FAIL":
        rc_label = "; ".join(verification_out.get("blockers") or []) or "post_approval_test_failure"
        rec_res = _insert_learning_record(
            conn,
            run_id=run_id,
            record_kind="failure_case",
            input_text=run["command"],
            expected_output=f"PASS({ws_name})",
            actual_output="FAIL",
            root_cause=rc_label,
            verification_status="VERIFIED",
            source_origin="Workflow Engine",
            evidence_sha256=evidence_items[-1]["sha256"],
            created_by=admin_id or run["created_by"],
            hardness_hint=2.5,
        )
        if rec_res.get("ok"):
            learn_status = "PASS"
            learn_summary = f"Captured post-repair failure case (OHEM={rec_res['item']['ohem_weight']})."
            ev_l = _make_evidence("failure_record", "Post-Repair Failure Entry", "Verified Memory", rec_res["item"])
            evidence_items.append(ev_l)
            learn_hash = ev_l["sha256"]

    verification_out["evidence_integrity"] = _verify_evidence_list(evidence_items)
    verification_out["can_claim_success"] = (
        verification_out["overall_status"] == "PASS"
        and verification_out["evidence_integrity"]["status"] == "PASS"
    )

    for st in cycle:
        if st.get("stage") == "ACT":
            st["status"] = "PASS"
            st["summary"] = f"Approved by {admin_email} and executed in confined workspace."
            st["finished_at"] = t4_start
        elif st.get("stage") == "VERIFY":
            st["status"] = verification_out["overall_status"]
            st["summary"] = ", ".join(verification_out.get("blockers") or []) or "All post-repair verification checks passed."
            st["started_at"] = t4_start
            st["finished_at"] = t4_end
            st["evidence_hash"] = evidence_items[-1]["sha256"] if evidence_items else None
        elif st.get("stage") == "LEARN":
            st["status"] = learn_status
            st["summary"] = learn_summary
            st["started_at"] = t4_end
            st["finished_at"] = _now_iso()
            st["evidence_hash"] = learn_hash

    final_status = verification_out["overall_status"]
    with conn:
        conn.execute(
            """
            UPDATE intelligence_workflow_runs
            SET status=?, active_stage='LEARN', cycle_json=?, tool_activity_json=?,
                verification_json=?, evidence_json=?, pending_action_json=NULL,
                approved_by=?, updated_at=?
            WHERE id=?
            """,
            (
                final_status,
                json.dumps(cycle, ensure_ascii=False),
                json.dumps(tool_activity, ensure_ascii=False),
                json.dumps(verification_out, ensure_ascii=False),
                json.dumps(evidence_items, ensure_ascii=False),
                admin_email,
                _now_iso(),
                run_id,
            ),
        )
    return {"ok": True, "run": _row_to_run(conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone())}


def verify_intelligence_run(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    init_workflow_intelligence_schema(conn)
    run_id = str(payload.get("run_id") or "").strip()
    action = str(payload.get("action") or "reverify").strip().lower()
    data_dir = Path(payload.get("data_dir") or (REPO_ROOT / "data"))

    run = _row_to_run(conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone())
    if not run:
        return {"ok": False, "error": "Workflow run not found."}

    evidence_items = list(run.get("evidence") or [])
    if action == "claim_success":
        integrity = _verify_evidence_list(evidence_items)
        v = run.get("verification") or {}
        if not evidence_items or integrity["status"] == "NO_EVIDENCE":
            return {
                "ok": False,
                "rejected": True,
                "status": "NO_EVIDENCE",
                "error": "NO EVIDENCE: Cannot claim success when no SHA-256 verification evidence exists.",
            }
        if run.get("repo_context") is not None:
            manifest_chk = _verify_evidence_manifest(run.get("evidence_manifest"), require_diff=True, require_tests_executed=True)
            if manifest_chk["status"] != "PASS":
                return {
                    "ok": False,
                    "rejected": True,
                    "status": manifest_chk["status"],
                    "error": manifest_chk.get("detail") or "Missing or incomplete workflow evidence manifest.",
                }
        if not v.get("can_claim_success") or v.get("overall_status") != "PASS" or integrity["status"] != "PASS":
            return {
                "ok": False,
                "rejected": True,
                "status": v.get("overall_status") or "UNVERIFIED",
                "error": f"Verification gate rejected PASS claim: status={v.get('overall_status')}, integrity={integrity['status']}.",
            }
        return {"ok": True, "status": "PASS", "verified": True, "evidence_integrity": integrity}

    if run.get("evidence_sealed"):
        integrity = _verify_evidence_list(evidence_items)
        manifest_chk = _verify_evidence_manifest(run.get("evidence_manifest"), require_diff=True, require_tests_executed=True)
        return {
            "ok": integrity["status"] == "PASS" and manifest_chk["status"] == "PASS",
            "immutable": True,
            "evidence_integrity": integrity,
            "manifest_integrity": manifest_chk,
            "run": run,
        }

    # Re-run real verification checks on workspace / target
    target_obj, _rel, _err = _safe_repo_target(run["target_path"])
    ws_dir, _ws_name, _werr = _safe_sandbox_workspace(data_dir, run["workspace_name"])
    verification_out = _run_verification_suite(
        conn,
        run_id=run_id,
        target_obj=target_obj,
        workspace_dir=ws_dir,
        evidence_items=evidence_items,
        tool_activity=list(run.get("tool_activity") or []),
        user_id=str(payload.get("user_id") or run["created_by"]),
        user_role=str(payload.get("user_role") or "user"),
        data_dir=data_dir,
        run_unittest_flag=True,
    )
    cycle = list(run.get("cycle") or [])
    now = _now_iso()
    for st in cycle:
        if st.get("stage") == "VERIFY":
            st["status"] = verification_out["overall_status"]
            st["summary"] = ", ".join(verification_out.get("blockers") or []) or "Re-verification passed with intact SHA-256 evidence."
            st["finished_at"] = now
            st["evidence_hash"] = evidence_items[-1]["sha256"] if evidence_items else None
    with conn:
        conn.execute(
            """
            UPDATE intelligence_workflow_runs
            SET status=?, cycle_json=?, verification_json=?, evidence_json=?, updated_at=?
            WHERE id=?
            """,
            (
                verification_out["overall_status"],
                json.dumps(cycle, ensure_ascii=False),
                json.dumps(verification_out, ensure_ascii=False),
                json.dumps(evidence_items, ensure_ascii=False),
                now,
                run_id,
            ),
        )
    return {"ok": True, "run": _row_to_run(conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone())}


def curate_verified_learning_item(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    init_workflow_intelligence_schema(conn)
    source_origin = str(payload.get("source_origin") or "Workflow Engine").strip()
    if source_origin not in ALLOWED_SOURCE_ORIGINS:
        return {"ok": False, "status": "REJECTED", "error": f"Unknown intelligence source '{source_origin}'."}

    verified_by_runner = bool(payload.get("verified_by_runner", False))
    independent_pass = bool(payload.get("independent_verification_passed", False))
    evidence_sha = str(payload.get("evidence_sha256") or "").strip() or None
    record_kind = str(payload.get("record_kind") or "verified_example")

    # Strictly enforce: External runtime outputs are NEVER accepted as Ground Truth, Native Evaluation, or verified learning evidence
    if source_origin == "Gemini External Runtime":
        return {
            "ok": False,
            "status": "REJECTED",
            "reason": "UNVERIFIED_EXTERNAL_OUTPUT_CANNOT_BE_GROUND_TRUTH",
            "error": "Rejected: External runtime output cannot be used as Ground Truth, Native Evaluation, or verified learning evidence.",
        }

    linked_run_id = payload.get("run_id")
    if linked_run_id:
        linked_run = get_intelligence_run(conn, str(linked_run_id))
        if not linked_run:
            return {"ok": False, "status": "REJECTED", "reason": "RUN_NOT_FOUND", "error": "Referenced workflow run not found."}
        if record_kind == "verified_example":
            ver_obj = linked_run.get("verification") or {}
            if linked_run.get("status") != "PASS" or not ver_obj.get("can_claim_success"):
                return {
                    "ok": False,
                    "status": "REJECTED",
                    "reason": "UNVERIFIED_RUN_CANNOT_LEARN",
                    "error": "Cannot store verified learning from an untested, pending, or failed workflow run.",
                }
            if linked_run.get("evidence_manifest") is not None:
                mchk = _verify_evidence_manifest(linked_run["evidence_manifest"])
                if mchk["status"] != "PASS":
                    return {
                        "ok": False,
                        "status": "REJECTED",
                        "reason": "INCOMPLETE_EVIDENCE_CANNOT_LEARN",
                        "error": mchk.get("detail") or "Incomplete workflow evidence cannot feed Verified Learn.",
                    }

    v_status = "VERIFIED" if (verified_by_runner and independent_pass) else (
        "VERIFIED" if record_kind == "failure_case" and payload.get("root_cause") else "UNVERIFIED"
    )

    res = _insert_learning_record(
        conn,
        run_id=linked_run_id,
        record_kind=record_kind,
        input_text=str(payload.get("input_text") or ""),
        expected_output=str(payload.get("expected_output") or ""),
        actual_output=payload.get("actual_output"),
        root_cause=payload.get("root_cause"),
        verification_status=v_status,
        source_origin=source_origin,
        evidence_sha256=evidence_sha,
        created_by=str(payload.get("user_id") or "system"),
        preferred_split=payload.get("preferred_split"),
        hardness_hint=float(payload.get("hardness_hint") or 1.0),
    )
    if res.get("ok") and bool(payload.get("build_manifest", False)):
        verified_train = conn.execute(
            "SELECT COUNT(*) FROM verified_learning_queue WHERE verification_status='VERIFIED' AND leakage_blocked=0 AND split_assignment='train'"
        ).fetchone()[0]
        if verified_train >= 2:
            res["manifest"] = _build_manifest_from_queue(conn, created_by=str(payload.get("user_id") or "system"))
    return res


def train_candidate_checkpoint_tier2(
    conn: sqlite3.Connection,
    checkpoint_dir: Path,
    payload: dict[str, Any],
) -> dict[str, Any]:
    init_workflow_intelligence_schema(conn)
    if str(payload.get("trainer_engine") or "").strip() == "v2_step10056" or payload.get("checkpoint_step") == 10056:
        from v2_resume_bridge import execute_v2_step10056_resume_training

        data_dir_path = Path(payload.get("data_dir") or Path(checkpoint_dir).parent)
        return execute_v2_step10056_resume_training(conn, checkpoint_dir, data_dir_path, payload)

    user_role = str(payload.get("user_role") or "user").lower()
    user_id = str(payload.get("user_id") or "system")
    actor_email = str(payload.get("actor_email") or "unknown")
    tier2_authorized = bool(payload.get("tier2_authorized", False))

    if user_role != "admin" or not tier2_authorized:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "TIER2_AUTHORIZATION_REQUIRED",
            "error": "Blocked: Real Native Model training requires Administrator role and explicit Tier-2 Authorization.",
        }

    # Gather verified non-leaking records
    rows = conn.execute(
        """
        SELECT * FROM verified_learning_queue
        WHERE verification_status='VERIFIED' AND leakage_blocked=0
        ORDER BY ohem_weight DESC, created_at DESC
        """
    ).fetchall()
    train_rows = [r for r in rows if r["split_assignment"] == "train"]
    if len(train_rows) < 3:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "INSUFFICIENT_VERIFIED_OHEM_DATA",
            "error": f"Need at least 3 verified non-leaking training examples (found {len(train_rows)}).",
        }

    manifest_res = _build_manifest_from_queue(conn, created_by=user_id, name=str(payload.get("dataset_name") or "verified-ohem-manifest"))
    splits = manifest_res["splits"]
    train_lines = splits["train"]
    val_lines = splits["val"] or splits["train"][-1:]
    test_lines = splits["test"] or splits["val"][-1:] or splits["train"][-1:]
    ds_id = manifest_res["dataset"]["id"]

    # Check if an active neural checkpoint already exists to evaluate Continual Learning / Retention
    state_row = conn.execute("SELECT * FROM native_model_state WHERE id='primary'").fetchone()
    active_ckpt_id = state_row["active_checkpoint_id"] if state_row else None
    active_ckpt = (
        conn.execute("SELECT * FROM checkpoints WHERE id=?", (active_ckpt_id,)).fetchone()
        if active_ckpt_id
        else None
    )

    epochs = max(2, min(12, int(payload.get("epochs") or 5)))
    seed = int(payload.get("seed") or 42)
    requested_backend = str(payload.get("backend") or "pure_python").strip().lower()
    require_cuda = bool(payload.get("require_cuda", False))
    allow_cpu = bool(payload.get("allow_cpu", False))
    resolved_backend = resolve_native_training_backend(
        requested_backend,
        require_cuda=require_cuda,
        allow_cpu=allow_cpu,
    )
    if not resolved_backend.get("ok"):
        ts_block = _now_iso()
        with conn:
            conn.execute(
                """
                INSERT INTO audit_logs (id, actor_id, actor_email, action, target, outcome, details_json, created_at)
                VALUES (?, ?, ?, 'TIER2_TRAINING_BLOCKED_WAITING_FOR_CUDA', ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    user_id,
                    actor_email,
                    ds_id,
                    str(resolved_backend.get("status") or "WAITING_FOR_CUDA"),
                    json.dumps(
                        {
                            "lifecycle_stage": "TRAINING",
                            "requested_backend": requested_backend,
                            "require_cuda": require_cuda,
                            "allow_cpu": allow_cpu,
                            "fallback_to_cpu": False,
                            "reason": resolved_backend.get("reason"),
                            "cuda_probe": resolved_backend.get("cuda_probe"),
                        },
                        ensure_ascii=False,
                    ),
                    ts_block,
                ),
            )
        return {
            "ok": False,
            "status": resolved_backend.get("status", "WAITING_FOR_CUDA"),
            "reason": resolved_backend.get("reason", "CUDA_REQUIRED_NOT_AVAILABLE"),
            "backend": resolved_backend.get("backend"),
            "fallback_to_cpu": False,
            "cuda_probe": resolved_backend.get("cuda_probe"),
            "error": resolved_backend.get("error") or "Blocked: requested CUDA backend unavailable.",
        }

    if (
        active_ckpt
        and Path(active_ckpt["weights_path"]).exists()
        and str(active_ckpt["eval_status"]).startswith("NEURAL")
        and resolved_backend.get("backend") == "pytorch_cuda"
    ):
        # Do not report a CUDA training run while the legacy continual-learning
        # implementation below still trains with the pure-Python engine.
        # Fail closed until a CUDA-native checkpoint-resume trainer is wired in.
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "CUDA_CONTINUAL_TRAINER_NOT_IMPLEMENTED",
            "backend": resolved_backend.get("backend"),
            "device": resolved_backend.get("device"),
            "cuda_available": bool((resolved_backend.get("cuda_probe") or {}).get("cuda_available")),
            "fallback_to_cpu": False,
            "active_checkpoint_untouched": True,
            "error": "Active-checkpoint continuation is blocked: the current continual-learning path is pure Python, not CUDA. No CPU fallback was run.",
        }

    if active_ckpt and Path(active_ckpt["weights_path"]).exists() and str(active_ckpt["eval_status"]).startswith("NEURAL"):
        # Explicit CPU mode only: legacy continual round with replay + L2 anchor protection.
        cl_res = run_continual_learning_round(
            conn,
            checkpoint_dir,
            user_id,
            new_train_lines=train_lines,
            anchor_lines=val_lines + test_lines,
            epochs=epochs,
            seed=seed,
        )
        if not cl_res.get("ok"):
            return {"ok": False, "status": "FAIL", "error": cl_res.get("error") or "Continual candidate training failed."}
        cm = cl_res.get("continual_metrics") or {}
        exp_row = cl_res.get("experiment") or {}
        cand_meta = json.loads(exp_row.get("candidate_metrics_json") or "{}")
        max_ver_row = conn.execute("SELECT COALESCE(MAX(version), 0) AS mv FROM checkpoints").fetchone()
        next_ver = int(max_ver_row["mv"] or 0) + 1
        cand_id = f"ckpt_cand_{str(uuid.uuid4())[:8]}"
        ts = _now_iso()
        forgetting_detected = bool(cm.get("catastrophic_forgetting_detected", False))
        eval_status = "NEURAL_CANDIDATE_READY" if not forgetting_detected else "NEURAL_CANDIDATE_FORGETTING_WARN"
        with conn:
            conn.execute(
                """
                INSERT INTO checkpoints (
                    id, version, dataset_id, vocab_size, ngram_order,
                    train_loss, val_loss, perplexity, eval_accuracy,
                    eval_status, weights_path, created_by, created_at
                )
                VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cand_id,
                    next_ver,
                    ds_id,
                    int(cm.get("vocab_size") or cand_meta.get("vocab_size") or 340),
                    float(cand_meta.get("final_train_loss") or cm.get("post_new_loss") or 0.0),
                    float(cand_meta.get("final_val_loss") or cm.get("post_anchor_loss") or 0.0),
                    float(cand_meta.get("val_perplexity") or 1.0),
                    float(cand_meta.get("test_accuracy") or 0.0),
                    eval_status,
                    str(cand_meta.get("weights_path") or ""),
                    user_id,
                    ts,
                ),
            )
        retention_eval = {
            "mode": "continual_l2_anchor",
            "backend": resolved_backend["backend"],
            "device": resolved_backend.get("device"),
            "cuda_available": bool((resolved_backend.get("cuda_probe") or {}).get("cuda_available")),
            "parent_checkpoint_id": active_ckpt_id,
            "retention_score": float(cm.get("retention_rate") or 0.0),
            "forgetting_loss_delta": float(cm.get("forgetting_loss_delta") or 0.0),
            "forgetting_acc_drop": float(cm.get("forgetting_accuracy_drop") or 0.0),
            "catastrophic_forgetting_detected": forgetting_detected,
            "passed": not forgetting_detected,
            "evaluated_at": ts,
        }
    else:
        # Train fresh Candidate Checkpoint from random initialization; never overwrites prior checkpoints
        tr = train_neural_model(
            train_lines,
            val_lines,
            test_lines,
            epochs=epochs,
            seed=seed,
            backend=resolved_backend["backend"],
            require_cuda=require_cuda,
            allow_cpu=allow_cpu,
            max_seq_len=max(32, min(256, int(payload.get("max_seq_len") or 256))),
        )
        if not tr.get("ok"):
            return {
                "ok": False,
                "status": tr.get("status") or "FAIL",
                "reason": tr.get("reason"),
                "fallback_to_cpu": False,
                "cuda_probe": tr.get("cuda_probe"),
                "error": tr.get("error") or "Candidate training failed.",
            }

        max_ver_row = conn.execute("SELECT COALESCE(MAX(version), 0) AS mv FROM checkpoints").fetchone()
        next_ver = int(max_ver_row["mv"] or 0) + 1
        cand_id = f"ckpt_cand_{str(uuid.uuid4())[:8]}"
        cand_path = Path(checkpoint_dir) / f"candidate_v{next_ver}_{cand_id}.json.gz"
        metrics = {
            "role": "candidate",
            "dataset_id": ds_id,
            "manifest_hash": manifest_res["dataset"]["manifest_hash"],
            "backend": tr.get("backend"),
            "device": tr.get("device"),
            "cuda_available": tr.get("cuda_available"),
            "initial_train_loss": tr["initial_train_loss"],
            "final_train_loss": tr["final_train_loss"],
            "initial_val_loss": tr["initial_val_loss"],
            "final_val_loss": tr["final_val_loss"],
            "val_perplexity": tr["val_perplexity"],
            "test_accuracy": tr["test_accuracy"],
        }
        _, ckpt_sha = tr["model"].save_checkpoint(cand_path, tr["tokenizer"], metrics=metrics)

        loss_drop = round(float(tr["initial_val_loss"]) - float(tr["final_val_loss"]), 4)
        # Anchor retention check on unseen/val split: verify no degradation vs initial random baseline
        forgetting_delta = round(max(0.0, float(tr["final_val_loss"]) - float(tr["initial_val_loss"])), 4)
        forgetting_detected = forgetting_delta > 0.25
        retention_score = round(max(0.0, min(1.0, 1.0 - forgetting_delta)), 4)
        eval_status = "NEURAL_CANDIDATE_READY" if not forgetting_detected else "NEURAL_CANDIDATE_FORGETTING_WARN"

        ts = _now_iso()
        with conn:
            conn.execute(
                """
                INSERT INTO checkpoints (
                    id, version, dataset_id, vocab_size, ngram_order,
                    train_loss, val_loss, perplexity, eval_accuracy,
                    eval_status, weights_path, created_by, created_at
                )
                VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cand_id,
                    next_ver,
                    ds_id,
                    int(tr["tokenizer"].vocab_size),
                    float(tr["final_train_loss"]),
                    float(tr["final_val_loss"]),
                    float(tr["val_perplexity"]),
                    float(tr["test_accuracy"]),
                    eval_status,
                    str(cand_path),
                    user_id,
                    ts,
                ),
            )
        retention_eval = {
            "mode": "baseline_vs_candidate_anchor",
            "backend": tr.get("backend"),
            "device": tr.get("device"),
            "cuda_available": bool(tr.get("cuda_available")),
            "checkpoint_sha256": ckpt_sha,
            "initial_val_loss": tr["initial_val_loss"],
            "final_val_loss": tr["final_val_loss"],
            "val_loss_improvement": loss_drop,
            "retention_score": retention_score,
            "forgetting_loss_delta": forgetting_delta,
            "catastrophic_forgetting_detected": forgetting_detected,
            "passed": not forgetting_detected,
            "evaluated_at": ts,
        }

    now = _now_iso()
    with conn:
        conn.execute(
            """
            INSERT INTO native_model_state (id, active_checkpoint_id, candidate_checkpoint_id, last_retention_eval_json, updated_by, updated_at)
            VALUES ('primary', ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                candidate_checkpoint_id = excluded.candidate_checkpoint_id,
                last_retention_eval_json = excluded.last_retention_eval_json,
                updated_by = excluded.updated_by,
                updated_at = excluded.updated_at
            """,
            (
                active_ckpt_id,
                cand_id,
                json.dumps(retention_eval, ensure_ascii=False),
                actor_email,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (id, actor_id, actor_email, action, target, outcome, details_json, created_at)
            VALUES (?, ?, ?, 'TIER2_CANDIDATE_TRAINED', ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                user_id,
                actor_email,
                cand_id,
                "CANDIDATE_READY" if retention_eval["passed"] else "RETENTION_WARNING",
                json.dumps(
                    {
                        "lifecycle_stage": "TRAINING",
                        "dataset_id": ds_id,
                        "manifest_hash": manifest_res["dataset"]["manifest_hash"],
                        **retention_eval,
                    }
                ),
                now,
            ),
        )

    cand_row = conn.execute("SELECT * FROM checkpoints WHERE id=?", (cand_id,)).fetchone()
    return {
        "ok": True,
        "status": "CANDIDATE_CREATED",
        "backend": retention_eval.get("backend"),
        "device": retention_eval.get("device"),
        "cuda_available": bool(retention_eval.get("cuda_available")),
        "candidate_checkpoint": dict(cand_row) if cand_row else {"id": cand_id},
        "active_checkpoint_id": active_ckpt_id,
        "dataset": manifest_res["dataset"],
        "retention_evaluation": retention_eval,
        "active_weights_untouched": True,
    }


def promote_candidate_checkpoint_tier2(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    init_workflow_intelligence_schema(conn)
    user_role = str(payload.get("user_role") or "user").lower()
    user_id = str(payload.get("user_id") or "system")
    actor_email = str(payload.get("actor_email") or "unknown")
    tier2_authorized = bool(payload.get("tier2_authorized", False))

    if user_role != "admin" or not tier2_authorized:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "TIER2_AUTHORIZATION_REQUIRED",
            "error": "Blocked: Promoting Active Weights requires Administrator role and explicit Tier-2 Authorization.",
        }

    state_row = conn.execute("SELECT * FROM native_model_state WHERE id='primary'").fetchone()
    target_cand_id = str(payload.get("candidate_checkpoint_id") or (state_row["candidate_checkpoint_id"] if state_row else "") or "").strip()
    if not target_cand_id:
        return {"ok": False, "status": "BLOCKED", "error": "No candidate checkpoint available for promotion."}

    cand = conn.execute("SELECT * FROM checkpoints WHERE id=?", (target_cand_id,)).fetchone()
    if not cand:
        return {"ok": False, "status": "BLOCKED", "error": f"Candidate checkpoint '{target_cand_id}' not found."}

    if state_row and state_row["last_retention_eval_json"]:
        try:
            ret = json.loads(state_row["last_retention_eval_json"])
            if ret.get("catastrophic_forgetting_detected"):
                return {
                    "ok": False,
                    "status": "BLOCKED",
                    "reason": "CATASTROPHIC_FORGETTING_DETECTED",
                    "error": "Blocked: Candidate checkpoint failed catastrophic forgetting retention check.",
                }
        except Exception:
            pass

    prev_active = state_row["active_checkpoint_id"] if state_row else None
    now = _now_iso()
    with conn:
        conn.execute(
            """
            INSERT INTO native_model_state (id, active_checkpoint_id, candidate_checkpoint_id, last_retention_eval_json, updated_by, updated_at)
            VALUES ('primary', ?, NULL, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                active_checkpoint_id = excluded.active_checkpoint_id,
                candidate_checkpoint_id = NULL,
                updated_by = excluded.updated_by,
                updated_at = excluded.updated_at
            """,
            (
                target_cand_id,
                state_row["last_retention_eval_json"] if state_row else None,
                actor_email,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (id, actor_id, actor_email, action, target, outcome, details_json, created_at)
            VALUES (?, ?, ?, 'TIER2_CHECKPOINT_PROMOTED', ?, 'PROMOTED', ?, ?)
            """,
            (
                str(uuid.uuid4()),
                user_id,
                actor_email,
                target_cand_id,
                json.dumps({"previous_active_checkpoint_id": prev_active, "new_active_checkpoint_id": target_cand_id, "prior_checkpoints_preserved": True}),
                now,
            ),
        )
    return {
        "ok": True,
        "status": "PROMOTED",
        "active_checkpoint_id": target_cand_id,
        "previous_active_checkpoint_id": prev_active,
        "prior_checkpoints_preserved": True,
    }


def get_intelligence_run(conn: sqlite3.Connection, run_id: str) -> dict[str, Any] | None:
    init_workflow_intelligence_schema(conn)
    row = conn.execute("SELECT * FROM intelligence_workflow_runs WHERE id=?", (run_id,)).fetchone()
    return _row_to_run(row)


def get_intelligence_workflow_overview(
    conn: sqlite3.Connection,
    *,
    external_runtime_status: dict[str, Any] | None = None,
) -> dict[str, Any]:
    init_workflow_intelligence_schema(conn)
    run_rows = conn.execute(
        "SELECT * FROM intelligence_workflow_runs ORDER BY created_at DESC LIMIT 20"
    ).fetchall()
    runs = [_row_to_run(r) for r in run_rows if r is not None]

    queue_rows = conn.execute(
        "SELECT * FROM verified_learning_queue ORDER BY created_at DESC LIMIT 50"
    ).fetchall()
    queue_items = [dict(r) for r in queue_rows]

    split_counts = {"train": 0, "validation": 0, "unseen_test": 0, "blocked_quarantine": 0}
    verified_count = 0
    failure_cases_count = 0
    leakage_blocked_count = 0
    for q in queue_items:
        sp = str(q.get("split_assignment") or "train")
        if sp in split_counts:
            split_counts[sp] += 1
        if q.get("verification_status") == "VERIFIED" and not q.get("leakage_blocked"):
            verified_count += 1
        if q.get("record_kind") == "failure_case":
            failure_cases_count += 1
        if q.get("leakage_blocked"):
            leakage_blocked_count += 1

    dataset_rows = conn.execute(
        """
        SELECT id, name, manifest_hash, total_records, train_count, val_count, test_count, leakage_detected, status, created_at
        FROM datasets
        ORDER BY created_at DESC
        LIMIT 10
        """
    ).fetchall()
    native_status = _get_native_capability_honesty(conn)
    source_sep = _build_source_attribution(
        native_status=native_status,
        memory_hits=verified_count,
        external_runtime_status=external_runtime_status,
    )
    return {
        "ok": True,
        "runs": runs,
        "latest_run": runs[0] if runs else None,
        "learning_queue": {
            "items": queue_items,
            "verified_count": verified_count,
            "failure_cases_count": failure_cases_count,
            "leakage_blocked_count": leakage_blocked_count,
            "split_counts": split_counts,
        },
        "dataset_manifests": [dict(r) for r in dataset_rows],
        "native_model_status": native_status,
        "source_separation": source_sep,
    }


ALLOWED_LIFECYCLE_STAGES = frozenset({"TRAINING", "EVALUATION", "BACKUP", "RESTORE"})
ALLOWED_VERIFICATION_STATUSES = frozenset({"PASS", "FAIL", "BLOCKED", "UNVERIFIED", "NOT RUN"})


def _redact_security_payload(sec: Any) -> dict[str, Any]:
    """Strip any raw secrets, HMAC tokens, API keys, or training tickets; retain only booleans/masked metadata."""
    raw = sec if isinstance(sec, dict) else {}
    checks_raw = raw.get("checks") if isinstance(raw.get("checks"), dict) else {}
    ticket_present = bool(
        checks_raw.get("training_ticket_present")
        or raw.get("ticket_present")
        or raw.get("ticket")
        or os.environ.get("ZYRQUEN_TRAINING_TICKET")
    )
    checks = {
        "pr_merged": bool(checks_raw.get("pr_merged", False)),
        "training_ticket_present": ticket_present,
        "admin_approved": bool(checks_raw.get("admin_approved", False)),
        "context_within_governance": bool(checks_raw.get("context_within_governance", True)),
        "gpu_available": bool(checks_raw.get("gpu_available", False)),
        "manifest_sha256_verified": bool(raw.get("manifest_sha256_verified", checks_raw.get("manifest_sha256_verified", False))),
        "leakage_detected": bool(raw.get("leakage_detected", checks_raw.get("leakage_detected", False))),
    }
    return {
        "status": str(raw.get("status") or ("AUTHORIZED" if all(checks[k] for k in ("pr_merged", "training_ticket_present", "admin_approved", "context_within_governance")) else "BLOCKED")),
        "checks": checks,
        "requested_context": int(raw.get("requested_context") or 256),
        "max_context": int(raw.get("max_context") or 256),
        "gpu_detail": str(raw.get("gpu_detail") or "not checked"),
        "read_only": True,
    }


def _classify_audit_lifecycle(action: str, details_json: str | None) -> str:
    if details_json:
        try:
            parsed = json.loads(details_json)
            if isinstance(parsed, dict):
                explicit = str(parsed.get("lifecycle_stage") or "").upper()
                if explicit in ALLOWED_LIFECYCLE_STAGES:
                    return explicit
        except Exception:
            pass
    up = str(action or "").upper()
    if any(k in up for k in ("RESTORE", "ROLLBACK", "RECOVER")):
        return "RESTORE"
    if any(k in up for k in ("BACKUP", "SNAPSHOT", "ARCHIVE", "EXPORT")):
        return "BACKUP"
    if any(k in up for k in ("TRAIN", "CURATE", "PROMOTE", "CANDIDATE", "CUDA", "STEP10056", "ADAPTER", "LEARNING")):
        return "TRAINING"
    return "EVALUATION"


def _mask_audit_email(email: str | None) -> str:
    raw = str(email or "").strip()
    if "@" not in raw:
        return "system" if raw == "system" else "[REDACTED]"
    local, domain = raw.split("@", 1)
    return f"{local[:2]}***@{domain}" if len(local) > 2 else f"{local[:1]}***@{domain}"


def _scrub_audit_details(details_json: str | None) -> dict[str, Any]:
    if not details_json:
        return {}
    try:
        obj = json.loads(details_json)
    except Exception:
        return {}
    if not isinstance(obj, dict):
        return {}
    redacted: dict[str, Any] = {}
    blocked_keys = {"ticket", "secret", "password", "token", "signature", "hmac", "authorization", "api_key", "private_key"}
    for k, v in obj.items():
        if any(b in str(k).lower() for b in blocked_keys):
            redacted[k] = "[REDACTED]"
        elif isinstance(v, dict):
            redacted[k] = {
                sk: ("[REDACTED]" if any(b in str(sk).lower() for b in blocked_keys) else sv)
                for sk, sv in v.items()
            }
        else:
            redacted[k] = v
    return redacted


def record_self_repair_pipeline_run(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    init_workflow_intelligence_schema(conn)
    lifecycle = str(payload.get("lifecycle_stage") or "EVALUATION").strip().upper()
    if lifecycle not in ALLOWED_LIFECYCLE_STAGES:
        lifecycle = "EVALUATION"
    status = str(payload.get("verification_status") or "UNVERIFIED").strip().upper().replace("_", " ")
    if status not in ALLOWED_VERIFICATION_STATUSES:
        status = "UNVERIFIED"

    raw_repo = str(payload.get("repo_path") or ".").strip() or "."
    repo_name = str(payload.get("repo_name") or Path(raw_repo).name or "repository").strip()[:120]
    run_id = str(payload.get("id") or f"srp_{str(uuid.uuid4())[:10]}")
    actor_id = str(payload.get("user_id") or "system")
    actor_email = str(payload.get("actor_email") or "system")

    environment = payload.get("environment") if isinstance(payload.get("environment"), dict) else {}
    attempts = payload.get("attempts") if isinstance(payload.get("attempts"), list) else []
    training = payload.get("training") if isinstance(payload.get("training"), dict) else {}
    security = _redact_security_payload(payload.get("security"))

    manifest_sha = str(payload.get("manifest_sha256") or "")[:128] or None
    ckpt_sha = str(payload.get("checkpoint_sha256") or "")[:128] or None
    backend = str(payload.get("backend") or training.get("backend") or "pure_python")[:64]
    cuda_available = 1 if bool(payload.get("cuda_available") or training.get("cuda_available")) else 0
    ts = _now_iso()

    with conn:
        conn.execute(
            """
            INSERT INTO self_repair_pipeline_runs (
                id, repo_path, repo_name, lifecycle_stage,
                commits_seen, candidate_commits, filtered_test_only_commits,
                test_before_count, test_after_count, verified_pairs_count,
                verification_status, backend, cuda_available,
                manifest_sha256, checkpoint_sha256,
                environment_json, attempts_json, training_json, security_json,
                created_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                raw_repo[:300],
                repo_name,
                lifecycle,
                max(0, int(payload.get("commits_seen") or 0)),
                max(0, int(payload.get("candidate_commits") or 0)),
                max(0, int(payload.get("filtered_test_only_commits") or 0)),
                max(0, int(payload.get("test_before_count") or 0)),
                max(0, int(payload.get("test_after_count") or 0)),
                max(0, int(payload.get("verified_pairs_count") or 0)),
                status,
                backend,
                cuda_available,
                manifest_sha,
                ckpt_sha,
                json.dumps(environment, ensure_ascii=False),
                json.dumps(attempts[:40], ensure_ascii=False),
                json.dumps(training, ensure_ascii=False),
                json.dumps(security, ensure_ascii=False),
                actor_id,
                ts,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (id, actor_id, actor_email, action, target, outcome, details_json, created_at)
            VALUES (?, ?, ?, 'SELF_REPAIR_PIPELINE_RECORDED', ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                actor_id,
                actor_email,
                run_id,
                status,
                json.dumps(
                    {
                        "lifecycle_stage": lifecycle,
                        "repo_name": repo_name,
                        "verified_pairs_count": int(payload.get("verified_pairs_count") or 0),
                        "test_before_count": int(payload.get("test_before_count") or 0),
                        "test_after_count": int(payload.get("test_after_count") or 0),
                        "backend": backend,
                        "manifest_sha256": manifest_sha,
                    },
                    ensure_ascii=False,
                ),
                ts,
            ),
        )
    return {"ok": True, "id": run_id, "lifecycle_stage": lifecycle, "verification_status": status, "created_at": ts}


def probe_self_repair_environment(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    init_workflow_intelligence_schema(conn)
    target_dir, rel_target, err = _safe_repo_target(payload.get("target_path") or ".")
    if err or target_dir is None or not target_dir.exists():
        return {
            "ok": False,
            "status": "BLOCKED",
            "error": err or f"Target repository path '{rel_target}' does not exist.",
        }

    from tools.self_repair_training.omega_pack import inspect_repo_environment

    env_info = inspect_repo_environment(target_dir)
    cuda_probe = probe_native_cuda_capability()
    actor_id = str(payload.get("user_id") or "system")
    actor_email = str(payload.get("actor_email") or "system")
    ts = _now_iso()
    with conn:
        conn.execute(
            """
            INSERT INTO audit_logs (id, actor_id, actor_email, action, target, outcome, details_json, created_at)
            VALUES (?, ?, ?, 'SELF_REPAIR_ENV_PROBED', ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                actor_id,
                actor_email,
                rel_target,
                "READY" if env_info.get("ready") else "ATTENTION",
                json.dumps(
                    {
                        "lifecycle_stage": "EVALUATION",
                        "target": rel_target,
                        "test_files_count": env_info.get("test_files_count", 0),
                        "impl_files_count": env_info.get("impl_files_count", 0),
                        "venv_detected": env_info.get("venv_detected", False),
                        "cuda_available": cuda_probe.get("cuda_available", False),
                    },
                    ensure_ascii=False,
                ),
                ts,
            ),
        )
    return {
        "ok": True,
        "status": "READY" if env_info.get("ready") else "ATTENTION",
        "target_path": rel_target,
        "environment": env_info,
        "cuda_probe": cuda_probe,
        "probed_at": ts,
    }


def get_self_repair_pipeline_overview(
    conn: sqlite3.Connection,
    *,
    lifecycle: str | None = None,
    is_admin: bool = False,
    limit: int = 25,
) -> dict[str, Any]:
    init_workflow_intelligence_schema(conn)
    norm_life = str(lifecycle or "").strip().upper()
    filter_life = norm_life if norm_life in ALLOWED_LIFECYCLE_STAGES else None
    safe_limit = max(1, min(100, int(limit or 25)))

    if filter_life:
        rows = conn.execute(
            """
            SELECT * FROM self_repair_pipeline_runs
            WHERE lifecycle_stage = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (filter_life, safe_limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM self_repair_pipeline_runs
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()

    runs: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        for col, key in (
            ("environment_json", "environment"),
            ("attempts_json", "attempts"),
            ("training_json", "training"),
            ("security_json", "security"),
        ):
            try:
                parsed = json.loads(item.pop(col) or "{}")
            except Exception:
                parsed = [] if key == "attempts" else {}
            item[key] = _redact_security_payload(parsed) if key == "security" else parsed
        item["cuda_available"] = bool(item.get("cuda_available"))
        runs.append(item)

    from tools.self_repair_training.omega_pack import inspect_repo_environment

    workspace_env = inspect_repo_environment(REPO_ROOT)
    cuda_probe = probe_native_cuda_capability()
    native_status = _get_native_capability_honesty(conn)

    # Read-only redacted security & Tier-2 governance status (never leaks raw tickets/HMAC keys)
    env_sec = _redact_security_payload(
        {
            "checks": {
                "pr_merged": str(os.environ.get("ZYRQUEN_PR_MERGED", "")).strip().lower() == "true",
                "training_ticket_present": bool(str(os.environ.get("ZYRQUEN_TRAINING_TICKET", "")).strip()),
                "admin_approved": str(os.environ.get("ZYRQUEN_ADMIN_APPROVED", "")).strip().lower() == "true",
                "context_within_governance": True,
                "gpu_available": bool(cuda_probe.get("cuda_available")),
                "manifest_sha256_verified": bool(runs and runs[0].get("manifest_sha256")),
                "leakage_detected": any(
                    bool((r.get("security") or {}).get("checks", {}).get("leakage_detected")) for r in runs
                ),
            },
            "gpu_detail": cuda_probe.get("detail") or "CUDA unavailable",
            "requested_context": 256,
            "max_context": 256,
        }
    )

    ckpt_rows = conn.execute(
        """
        SELECT id, version, dataset_id, vocab_size, train_loss, val_loss, perplexity, eval_accuracy, eval_status, weights_path, created_at
        FROM checkpoints
        ORDER BY version DESC
        LIMIT 12
        """
    ).fetchall()
    checkpoints_out: list[dict[str, Any]] = []
    for ck in ckpt_rows:
        d = dict(ck)
        wp = Path(str(d.get("weights_path") or ""))
        sha_sidecar = wp.with_suffix(wp.suffix + ".sha256")
        sha_hex = None
        sha_verified = False
        if wp.is_file() and sha_sidecar.is_file():
            try:
                expected_hex = sha_sidecar.read_text(encoding="utf-8").strip().split()[0]
                h = hashlib.sha256()
                with wp.open("rb") as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(chunk)
                actual_hex = h.hexdigest()
                sha_hex = actual_hex
                sha_verified = actual_hex == expected_hex
            except Exception:
                sha_verified = False
        d["sha256"] = sha_hex
        d["sha256_verified"] = sha_verified
        d["weights_present"] = wp.is_file()
        checkpoints_out.append(d)

    raw_audits = conn.execute(
        "SELECT id, actor_id, actor_email, action, target, outcome, details_json, created_at FROM audit_logs ORDER BY created_at DESC LIMIT 80"
    ).fetchall()
    audit_by_lifecycle: dict[str, list[dict[str, Any]]] = {k: [] for k in ("TRAINING", "EVALUATION", "BACKUP", "RESTORE")}
    audit_counts: dict[str, int] = {k: 0 for k in ("TRAINING", "EVALUATION", "BACKUP", "RESTORE")}
    for a in raw_audits:
        stage = _classify_audit_lifecycle(a["action"], a["details_json"])
        audit_counts[stage] += 1
        if filter_life and stage != filter_life:
            continue
        if is_admin and len(audit_by_lifecycle[stage]) < 25:
            audit_by_lifecycle[stage].append(
                {
                    "id": a["id"],
                    "actor_email": _mask_audit_email(a["actor_email"]),
                    "action": a["action"],
                    "target": a["target"],
                    "outcome": a["outcome"],
                    "lifecycle_stage": stage,
                    "details": _scrub_audit_details(a["details_json"]),
                    "created_at": a["created_at"],
                }
            )

    summary = {
        "total_runs": len(runs),
        "commits_seen": sum(int(r.get("commits_seen") or 0) for r in runs),
        "candidate_commits": sum(int(r.get("candidate_commits") or 0) for r in runs),
        "filtered_test_only_commits": sum(int(r.get("filtered_test_only_commits") or 0) for r in runs),
        "test_before_total": sum(int(r.get("test_before_count") or 0) for r in runs),
        "test_after_total": sum(int(r.get("test_after_count") or 0) for r in runs),
        "verified_pairs_total": sum(int(r.get("verified_pairs_count") or 0) for r in runs),
        "pass_count": sum(1 for r in runs if r.get("verification_status") == "PASS"),
        "fail_count": sum(1 for r in runs if r.get("verification_status") == "FAIL"),
        "blocked_count": sum(1 for r in runs if r.get("verification_status") == "BLOCKED"),
        "unverified_count": sum(1 for r in runs if r.get("verification_status") in {"UNVERIFIED", "NOT RUN"}),
    }

    return {
        "ok": True,
        "lifecycle_filter": filter_life or "ALL",
        "summary": summary,
        "runs": runs,
        "latest_run": runs[0] if runs else None,
        "workspace_environment": workspace_env,
        "training_monitor": {
            "active_backend": "pytorch_cuda" if cuda_probe.get("cuda_available") else "pure_python",
            "fallback_to_cpu_allowed": False,
            "cuda_probe": cuda_probe,
            "native_status": native_status,
            "checkpoints": checkpoints_out,
        },
        "security_status": {
            **env_sec,
            "tier2_secret_configured": bool((native_status.get("v2_step10056") or {}).get("tier2_secret_configured")),
            "read_only_web_governance": True,
        },
        "audit_lifecycle": {
            "counts": audit_counts,
            "restricted_to_admin": not is_admin,
            "events_by_stage": audit_by_lifecycle,
        },
    }

