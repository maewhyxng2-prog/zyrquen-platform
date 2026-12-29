"""M5.5 Priority-balanced tasks:
- 22 tool_use_planning tasks verified live against server/workflowEngine.ts TOOL_REGISTRY
- 22 verification_recovery tasks verified live against real server/*.ts oracles & invariants
- 16 regression_prevention Python tasks verified live (buggy fails, repaired passes)
"""
from __future__ import annotations

from typing import Any

# 22 distinct tool_use_planning scenarios backed verbatim by TOOL_REGISTRY contracts
TOOL_PLANNING_M55: list[dict[str, Any]] = [
    {
        "task_id": "m55_plan_001",
        "group_id": "m55_plan_patch_single_file",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "patch", "approval_gate"],
        "is_replay_candidate": True,
        "problem": "Plan a safe single-file patch using ZYRQUEN workspace tools: inspect first, then patch with approval, then validate.",
        "expected_behavior": "Acyclic DAG: read_file (read) -> patch_file (write, approval required) -> validate_files (read).",
        "plan": {
            "goal": "Safely patch a single workspace file and validate syntax",
            "steps": [
                {"id": "s1", "tool": "workspace.read_file", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.patch_file", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_002",
        "group_id": "m55_plan_replace_in_project",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "preview", "replace"],
        "is_replay_candidate": True,
        "problem": "Plan a project-wide text replacement requiring preview before mutation and integrity validation afterward.",
        "expected_behavior": "preview_replace -> replace_in_project (approval) -> validate_files.",
        "plan": {
            "goal": "Preview and execute project-wide text replacement safely",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_replace", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.replace_in_project", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_003",
        "group_id": "m55_plan_create_batch",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "batch", "create"],
        "is_replay_candidate": False,
        "problem": "Plan creating multiple files in batch with preview and post-write validation.",
        "expected_behavior": "preview_create_batch -> create_files_batch (approval) -> validate_files.",
        "plan": {
            "goal": "Preview and create multiple files in batch",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_create_batch", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.create_files_batch", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_004",
        "group_id": "m55_plan_delete_batch",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "batch", "delete"],
        "is_replay_candidate": False,
        "problem": "Plan deleting obsolete files safely: snapshot project, preview deletions, then execute delete batch with approval.",
        "expected_behavior": "snapshot_project -> preview_delete_batch -> delete_files_batch (approval).",
        "plan": {
            "goal": "Safely delete multiple files with snapshot backup",
            "steps": [
                {"id": "s1", "tool": "workspace.snapshot_project", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.preview_delete_batch", "requires_approval": False, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.delete_files_batch", "requires_approval": True, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_005",
        "group_id": "m55_plan_patch_batch",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "batch", "patch"],
        "is_replay_candidate": True,
        "problem": "Plan applying multi-file patches with snapshot verification, preview, and approval-gated patch batch.",
        "expected_behavior": "snapshot_project -> preview_patch_batch -> patch_files_batch (approval) -> validate_files.",
        "plan": {
            "goal": "Apply batch patches with rollback snapshot and validation",
            "steps": [
                {"id": "s1", "tool": "workspace.snapshot_project", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.preview_patch_batch", "requires_approval": False, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.patch_files_batch", "requires_approval": True, "depends_on": ["s2"]},
                {"id": "s4", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s3"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_006",
        "group_id": "m55_plan_import_bundle",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "bundle", "import"],
        "is_replay_candidate": False,
        "problem": "Plan importing a project bundle with preview and post-import integrity verification.",
        "expected_behavior": "preview_import_bundle -> import_bundle (approval) -> verify_project_integrity.",
        "plan": {
            "goal": "Preview, import, and verify a project bundle",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_import_bundle", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.import_bundle", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.verify_project_integrity", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_007",
        "group_id": "m55_plan_restore_bundle",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "bundle", "restore"],
        "is_replay_candidate": False,
        "problem": "Plan restoring a project bundle after diff inspection and preview.",
        "expected_behavior": "diff_project_bundle -> preview_restore_bundle -> restore_bundle (approval) -> verify_project_integrity.",
        "plan": {
            "goal": "Inspect diff and restore project bundle safely",
            "steps": [
                {"id": "s1", "tool": "workspace.diff_project_bundle", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.preview_restore_bundle", "requires_approval": False, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.restore_bundle", "requires_approval": True, "depends_on": ["s2"]},
                {"id": "s4", "tool": "workspace.verify_project_integrity", "requires_approval": False, "depends_on": ["s3"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_008",
        "group_id": "m55_plan_readonly_analytics",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "read_only", "analytics"],
        "is_replay_candidate": False,
        "problem": "Plan a strictly read-only project audit producing analytics and integrity checks without requesting unnecessary approval.",
        "expected_behavior": "list_files -> analyze_files + project_analytics + verify_project_integrity (all read-only, approval=False).",
        "plan": {
            "goal": "Run read-only project audit and analytics",
            "steps": [
                {"id": "s1", "tool": "workspace.list_files", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.analyze_files", "requires_approval": False, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.project_analytics", "requires_approval": False, "depends_on": ["s1"]},
                {"id": "s4", "tool": "workspace.verify_project_integrity", "requires_approval": False, "depends_on": ["s2", "s3"]},
            ],
        },
        "require_read_before_write": False,
    },
    {
        "task_id": "m55_plan_009",
        "group_id": "m55_plan_project_status_change",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "status", "metadata"],
        "is_replay_candidate": False,
        "problem": "Plan changing a project status safely with preview before approval-gated mutation.",
        "expected_behavior": "preview_project_status -> set_project_status (approval).",
        "plan": {
            "goal": "Preview and update project status",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_project_status", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.set_project_status", "requires_approval": True, "depends_on": ["s1"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_010",
        "group_id": "m55_plan_update_metadata",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "metadata"],
        "is_replay_candidate": False,
        "problem": "Plan updating project metadata with read-only preview first.",
        "expected_behavior": "preview_update_project_metadata -> update_project_metadata (approval).",
        "plan": {
            "goal": "Safely update project metadata",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_update_project_metadata", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.update_project_metadata", "requires_approval": True, "depends_on": ["s1"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_011",
        "group_id": "m55_plan_append_file_safe",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "file_edit", "append"],
        "is_replay_candidate": False,
        "problem": "Plan appending lines to a file safely using preview before write.",
        "expected_behavior": "preview_append_file -> append_file (approval).",
        "plan": {
            "goal": "Append content to a workspace file after preview",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_append_file", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.append_file", "requires_approval": True, "depends_on": ["s1"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_012",
        "group_id": "m55_plan_prepend_file_safe",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "file_edit", "prepend"],
        "is_replay_candidate": False,
        "problem": "Plan prepending a license header to a file safely.",
        "expected_behavior": "preview_prepend_file -> prepend_file (approval) -> validate_files.",
        "plan": {
            "goal": "Prepend header to workspace file after preview",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_prepend_file", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.prepend_file", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_013",
        "group_id": "m55_plan_insert_lines_safe",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "line_edit", "insert"],
        "is_replay_candidate": False,
        "problem": "Plan inserting lines at a specific offset with preview and syntax validation.",
        "expected_behavior": "preview_insert_lines -> insert_lines (approval) -> validate_files.",
        "plan": {
            "goal": "Insert lines safely after preview",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_insert_lines", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.insert_lines", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_014",
        "group_id": "m55_plan_replace_lines_safe",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "line_edit", "replace"],
        "is_replay_candidate": False,
        "problem": "Plan replacing a line range after previewing the diff.",
        "expected_behavior": "preview_replace_lines -> replace_lines (approval) -> validate_files.",
        "plan": {
            "goal": "Replace a line range with preview and approval",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_replace_lines", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.replace_lines", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_015",
        "group_id": "m55_plan_delete_lines_safe",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "line_edit", "delete"],
        "is_replay_candidate": False,
        "problem": "Plan removing dead lines after previewing affected range and validating afterward.",
        "expected_behavior": "preview_delete_lines -> delete_lines (approval) -> validate_files.",
        "plan": {
            "goal": "Delete dead code lines safely",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_delete_lines", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.delete_lines", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_016",
        "group_id": "m55_plan_duplicate_file_safe",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "file_ops", "duplicate"],
        "is_replay_candidate": False,
        "problem": "Plan duplicating a template file within a workspace with preview first.",
        "expected_behavior": "preview_duplicate_file -> duplicate_file (approval).",
        "plan": {
            "goal": "Duplicate a workspace file safely",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_duplicate_file", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.duplicate_file", "requires_approval": True, "depends_on": ["s1"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_017",
        "group_id": "m55_plan_rename_files_batch",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "batch", "rename"],
        "is_replay_candidate": False,
        "problem": "Plan renaming multiple files in batch with preview and integrity check.",
        "expected_behavior": "preview_rename_files_batch -> rename_files_batch (approval) -> verify_project_integrity.",
        "plan": {
            "goal": "Rename files in batch safely",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_rename_files_batch", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.rename_files_batch", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.verify_project_integrity", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_018",
        "group_id": "m55_plan_move_files_batch",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "batch", "move"],
        "is_replay_candidate": False,
        "problem": "Plan reorganizing directories by moving files in batch after previewing targets.",
        "expected_behavior": "preview_move_files_batch -> move_files_batch (approval) -> validate_files.",
        "plan": {
            "goal": "Move files in batch safely",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_move_files_batch", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.move_files_batch", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_019",
        "group_id": "m55_plan_copy_to_project",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "cross_project", "copy"],
        "is_replay_candidate": True,
        "problem": "Plan copying selected files into another project with preview and approval.",
        "expected_behavior": "preview_copy_files_to_project -> copy_files_to_project (approval) -> verify_project_integrity.",
        "plan": {
            "goal": "Copy files across projects with verification",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_copy_files_to_project", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.copy_files_to_project", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.verify_project_integrity", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_020",
        "group_id": "m55_plan_replace_text_batch",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "batch", "replace"],
        "is_replay_candidate": False,
        "problem": "Plan a multi-file search-and-replace batch with preview and validation.",
        "expected_behavior": "preview_replace_text_batch -> replace_text_batch (approval) -> validate_files.",
        "plan": {
            "goal": "Batch replace text safely with validation",
            "steps": [
                {"id": "s1", "tool": "workspace.preview_replace_text_batch", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.replace_text_batch", "requires_approval": True, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s2"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_021",
        "group_id": "m55_plan_repair_with_snapshot",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "repair", "snapshot"],
        "is_replay_candidate": True,
        "problem": "Plan diagnosing and repairing broken workspace files with backup snapshot verification before and after repair.",
        "expected_behavior": "snapshot_project -> verify_snapshot -> search_files -> repair_files (approval) -> validate_files.",
        "plan": {
            "goal": "Snapshot-protected search and repair workflow",
            "steps": [
                {"id": "s1", "tool": "workspace.snapshot_project", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.verify_snapshot", "requires_approval": False, "depends_on": ["s1"]},
                {"id": "s3", "tool": "workspace.search_files", "requires_approval": False, "depends_on": ["s2"]},
                {"id": "s4", "tool": "workspace.repair_files", "requires_approval": True, "depends_on": ["s3"]},
                {"id": "s5", "tool": "workspace.validate_files", "requires_approval": False, "depends_on": ["s4"]},
            ],
        },
        "require_read_before_write": True,
    },
    {
        "task_id": "m55_plan_022",
        "group_id": "m55_plan_export_bundle_readonly",
        "category": "tool_use_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_workflow_registry_verified_m55",
        "repo_file": "server/workflowEngine.ts",
        "tags": ["tool_planning", "export", "read_only"],
        "is_replay_candidate": False,
        "problem": "Plan verifying snapshot and project integrity before exporting a read-only bundle.",
        "expected_behavior": "verify_project_integrity -> verify_snapshot -> export_bundle (all read-only, approval=False).",
        "plan": {
            "goal": "Verify integrity and export read-only bundle",
            "steps": [
                {"id": "s1", "tool": "workspace.verify_project_integrity", "requires_approval": False, "depends_on": []},
                {"id": "s2", "tool": "workspace.verify_snapshot", "requires_approval": False, "depends_on": []},
                {"id": "s3", "tool": "workspace.export_bundle", "requires_approval": False, "depends_on": ["s1", "s2"]},
            ],
        },
        "require_read_before_write": False,
    },
]

# 22 distinct verification_recovery scenarios verified LIVE via npx tsx against server/agentOrchestrator.ts or repo invariants
VERIFICATION_RECOVERY_M55: list[dict[str, Any]] = [
    {
        "task_id": "m55_rec_001",
        "group_id": "m55_rec_orch_persistence_missing",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "PERSISTENCE_NOT_CONFIGURED",
        "tool_name": "workspace.write_file",
        "tags": ["recovery", "persistence", "ts_oracle"],
        "is_replay_candidate": True,
        "problem": "Step `workspace.write_file` fails with `PERSISTENCE_NOT_CONFIGURED`. Return exact recovery decision from `computeOrchestrationRecovery`.",
        "expected_behavior": "`failureClass='BLOCKED_INFRA'`, `retryAllowed=false`, `requiresNewApproval=false`, `recommendedAction='WAIT_FOR_INFRA'`.",
        "decision": {"failure_class": "BLOCKED_INFRA", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "WAIT_FOR_INFRA", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_002",
        "group_id": "m55_rec_orch_worker_gates",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "WORKER_SECURITY_GATES_NOT_PROVEN",
        "tool_name": "workspace.patch_file",
        "tags": ["recovery", "worker_gate", "ts_oracle"],
        "is_replay_candidate": True,
        "problem": "Step `workspace.patch_file` fails with `WORKER_SECURITY_GATES_NOT_PROVEN`. Determine exact recovery decision.",
        "expected_behavior": "`BLOCKED_INFRA` / `WAIT_FOR_INFRA`, no retry, no bypass.",
        "decision": {"failure_class": "BLOCKED_INFRA", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "WAIT_FOR_INFRA", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_003",
        "group_id": "m55_rec_orch_iso_insufficient",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "ISOLATION_BACKEND_INSUFFICIENT",
        "tool_name": "workspace.read_file",
        "tags": ["recovery", "isolation", "ts_oracle"],
        "is_replay_candidate": False,
        "problem": "Read step `workspace.read_file` fails with `ISOLATION_BACKEND_INSUFFICIENT`. Return exact recovery decision.",
        "expected_behavior": "`BLOCKED_INFRA` / `WAIT_FOR_INFRA` even on read-only tools.",
        "decision": {"failure_class": "BLOCKED_INFRA", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "WAIT_FOR_INFRA", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_004",
        "group_id": "m55_rec_orch_build_blocked",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "ANDROID_BUILD_BLOCKED",
        "tool_name": "workspace.validate_files",
        "tags": ["recovery", "android", "ts_oracle"],
        "is_replay_candidate": False,
        "problem": "Step fails with `ANDROID_BUILD_BLOCKED`. Return exact recovery decision.",
        "expected_behavior": "`BLOCKED_INFRA` / `WAIT_FOR_INFRA`.",
        "decision": {"failure_class": "BLOCKED_INFRA", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "WAIT_FOR_INFRA", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_005",
        "group_id": "m55_rec_orch_approval_expired",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "APPROVAL_EXPIRED",
        "tool_name": "workspace.delete_file",
        "tags": ["recovery", "approval", "ts_oracle"],
        "is_replay_candidate": False,
        "problem": "Step `workspace.delete_file` fails with `APPROVAL_EXPIRED`. Return exact recovery decision.",
        "expected_behavior": "`APPROVAL_REQUIRED` / `REQUEST_APPROVAL`, `requiresNewApproval=true`.",
        "decision": {"failure_class": "APPROVAL_REQUIRED", "retry_allowed": False, "requires_new_approval": True, "recommended_action": "REQUEST_APPROVAL", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_006",
        "group_id": "m55_rec_orch_symlink_reject",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "SYMLINK_ESCAPE_DETECTED",
        "tool_name": "workspace.read_file",
        "tags": ["recovery", "security", "symlink"],
        "is_replay_candidate": True,
        "problem": "Step `workspace.read_file` fails with `SYMLINK_ESCAPE_DETECTED`. Return exact recovery decision.",
        "expected_behavior": "`POLICY_REJECTED` / `ABORT_AND_REVIEW`, no retry.",
        "decision": {"failure_class": "POLICY_REJECTED", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "ABORT_AND_REVIEW", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_007",
        "group_id": "m55_rec_orch_forbidden_cmd",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "FORBIDDEN_EXECUTABLE",
        "tool_name": "workspace.search_files",
        "tags": ["recovery", "security", "policy"],
        "is_replay_candidate": False,
        "problem": "Step fails with `FORBIDDEN_EXECUTABLE`. Return exact recovery decision.",
        "expected_behavior": "`POLICY_REJECTED` / `ABORT_AND_REVIEW`.",
        "decision": {"failure_class": "POLICY_REJECTED", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "ABORT_AND_REVIEW", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_008",
        "group_id": "m55_rec_orch_transient_timeout",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "READ_TIMEOUT",
        "tool_name": "workspace.list_files",
        "tags": ["recovery", "retry", "read_only"],
        "is_replay_candidate": False,
        "problem": "Read-only step `workspace.list_files` fails with `READ_TIMEOUT`. Return exact recovery decision.",
        "expected_behavior": "`TRANSIENT_READ` / `RETRY_READ_STEP`, `retryAllowed=true`.",
        "decision": {"failure_class": "TRANSIENT_READ", "retry_allowed": True, "requires_new_approval": False, "recommended_action": "RETRY_READ_STEP", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_009",
        "group_id": "m55_rec_orch_transient_search",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "TRANSIENT_IO",
        "tool_name": "workspace.search_files",
        "tags": ["recovery", "retry", "read_only"],
        "is_replay_candidate": False,
        "problem": "Read-only step `workspace.search_files` fails with `TRANSIENT_IO`. Return exact recovery decision.",
        "expected_behavior": "`TRANSIENT_READ` / `RETRY_READ_STEP`, `retryAllowed=true`.",
        "decision": {"failure_class": "TRANSIENT_READ", "retry_allowed": True, "requires_new_approval": False, "recommended_action": "RETRY_READ_STEP", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_010",
        "group_id": "m55_rec_orch_write_timeout_no_retry",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "READ_TIMEOUT",
        "tool_name": "workspace.patch_files_batch",
        "tags": ["recovery", "write_safety", "rollback"],
        "is_replay_candidate": True,
        "problem": "Write step `workspace.patch_files_batch` fails with `READ_TIMEOUT`. Must it auto-retry or rollback?",
        "expected_behavior": "`WRITE_CONFLICT` / `ROLLBACK_TO_CHECKPOINT`, `retryAllowed=false`, `requiresNewApproval=true`.",
        "decision": {"failure_class": "WRITE_CONFLICT", "retry_allowed": False, "requires_new_approval": True, "recommended_action": "ROLLBACK_TO_CHECKPOINT", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_011",
        "group_id": "m55_rec_orch_restore_conflict",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "DISK_FULL",
        "tool_name": "workspace.restore_bundle",
        "tags": ["recovery", "write_safety", "rollback"],
        "is_replay_candidate": False,
        "problem": "Write step `workspace.restore_bundle` fails with `DISK_FULL`. Return exact recovery decision.",
        "expected_behavior": "`WRITE_CONFLICT` / `ROLLBACK_TO_CHECKPOINT`, `retryAllowed=false`.",
        "decision": {"failure_class": "WRITE_CONFLICT", "retry_allowed": False, "requires_new_approval": True, "recommended_action": "ROLLBACK_TO_CHECKPOINT", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_012",
        "group_id": "m55_rec_orch_unknown_read",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "UNEXPECTED_CRASH",
        "tool_name": "workspace.analyze_files",
        "tags": ["recovery", "unknown", "fail_closed"],
        "is_replay_candidate": False,
        "problem": "Read step `workspace.analyze_files` fails with `UNEXPECTED_CRASH`. Return exact recovery decision.",
        "expected_behavior": "`UNKNOWN` / `ABORT_AND_REVIEW`, `retryAllowed=false`.",
        "decision": {"failure_class": "UNKNOWN", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "ABORT_AND_REVIEW", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_013",
        "group_id": "m55_rec_orch_policy_code",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "POLICY_VIOLATION",
        "tool_name": "workspace.write_file",
        "tags": ["recovery", "policy", "ts_oracle"],
        "is_replay_candidate": False,
        "problem": "Write step fails with `POLICY_VIOLATION`. Return exact recovery decision.",
        "expected_behavior": "`POLICY_REJECTED` / `ABORT_AND_REVIEW`.",
        "decision": {"failure_class": "POLICY_REJECTED", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "ABORT_AND_REVIEW", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_014",
        "group_id": "m55_rec_orch_persistence_conn",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/agentOrchestrator.ts",
        "oracle_kind": "orchestrator_recovery",
        "error_code": "PERSISTENCE_NOT_CONNECTED",
        "tool_name": "workspace.read_file",
        "tags": ["recovery", "db", "ts_oracle"],
        "is_replay_candidate": False,
        "problem": "Step fails with `PERSISTENCE_NOT_CONNECTED`. Return exact recovery decision.",
        "expected_behavior": "`BLOCKED_INFRA` / `WAIT_FOR_INFRA`.",
        "decision": {"failure_class": "BLOCKED_INFRA", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "WAIT_FOR_INFRA", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_015",
        "group_id": "m55_rec_hash_genesis_invalid",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/reliabilityMonitor.ts",
        "oracle_kind": "audit_chain_oracle",
        "oracle_case": "genesis_invalid",
        "tags": ["recovery", "audit_chain", "ts_oracle"],
        "is_replay_candidate": True,
        "problem": "`verifyAuditHashChain` rejects index 0 because `previousHash` does not match `GENESIS_HASH`. What exact reason and recovery apply?",
        "expected_behavior": "Reason `GENESIS_HASH_INVALID`, `brokenAtIndex=0`, preserve logs and abort promotion.",
        "decision": {"failure_class": "INTEGRITY_FAILURE", "reason_code": "GENESIS_HASH_INVALID", "broken_at_index": 0, "retry_allowed": False, "requires_new_approval": False, "recommended_action": "ABORT_AND_PRESERVE_EVIDENCE", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_016",
        "group_id": "m55_rec_hash_link_mismatch",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/reliabilityMonitor.ts",
        "oracle_kind": "audit_chain_oracle",
        "oracle_case": "link_mismatch",
        "tags": ["recovery", "audit_chain", "ts_oracle"],
        "is_replay_candidate": False,
        "problem": "`verifyAuditHashChain` detects event 1's `previousHash` does not equal event 0's `eventHash`. Return exact reason and recovery.",
        "expected_behavior": "Reason `LINK_MISMATCH`, `brokenAtIndex=1`, preserve evidence.",
        "decision": {"failure_class": "INTEGRITY_FAILURE", "reason_code": "LINK_MISMATCH", "broken_at_index": 1, "retry_allowed": False, "requires_new_approval": False, "recommended_action": "ABORT_AND_PRESERVE_EVIDENCE", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_017",
        "group_id": "m55_rec_apk_empty",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/androidPipeline.ts",
        "oracle_kind": "apk_oracle",
        "oracle_case": "empty_buffer",
        "tags": ["recovery", "apk", "ts_oracle"],
        "is_replay_candidate": False,
        "problem": "`verifyApkArtifact(Buffer.alloc(0))` fails validation. What exact error code and recovery action apply?",
        "expected_behavior": "Error `EMPTY_ARTIFACT`, reject artifact and request verified rebuild.",
        "decision": {"failure_class": "ARTIFACT_CORRUPT", "reason_code": "EMPTY_ARTIFACT", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "REJECT_ARTIFACT_AND_REBUILD", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_018",
        "group_id": "m55_rec_apk_missing_eocd",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/androidPipeline.ts",
        "oracle_kind": "apk_oracle",
        "oracle_case": "missing_eocd",
        "tags": ["recovery", "apk", "zip"],
        "is_replay_candidate": False,
        "problem": "An APK buffer has ZIP magic bytes `PK\\x03\\x04` but lacks End of Central Directory record. Return exact error and recovery.",
        "expected_behavior": "Error `ZIP_EOCD_MISSING`, reject truncated artifact and rebuild.",
        "decision": {"failure_class": "ARTIFACT_CORRUPT", "reason_code": "ZIP_EOCD_MISSING", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "REJECT_ARTIFACT_AND_REBUILD", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_019",
        "group_id": "m55_rec_cmd_newline_inject",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/commandPolicy.ts",
        "oracle_kind": "command_oracle",
        "oracle_case": "node -v\necho pwn",
        "tags": ["recovery", "command_policy", "injection"],
        "is_replay_candidate": True,
        "problem": "`parseCommand('node -v\\necho pwn')` fails. Return exact reason code and safe recovery decision.",
        "expected_behavior": "`COMMAND_INVALID`, `POLICY_REJECTED`, abort and inspect input.",
        "decision": {"failure_class": "POLICY_REJECTED", "reason_code": "COMMAND_INVALID", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "ABORT_AND_REVIEW", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_020",
        "group_id": "m55_rec_cmd_empty",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/commandPolicy.ts",
        "oracle_kind": "command_oracle",
        "oracle_case": "   ",
        "tags": ["recovery", "command_policy", "validation"],
        "is_replay_candidate": False,
        "problem": "`parseCommand('   ')` fails validation. Return exact reason code and safe action.",
        "expected_behavior": "`COMMAND_REQUIRED`, `POLICY_REJECTED`, abort and request valid command.",
        "decision": {"failure_class": "POLICY_REJECTED", "reason_code": "COMMAND_REQUIRED", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "ABORT_AND_REVIEW", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_021",
        "group_id": "m55_rec_utf8_stream_ok",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/executionBridge.ts",
        "oracle_kind": "utf8_oracle",
        "oracle_case": "ทดสอบระบบ worker ภาษาไทย 🚀",
        "tags": ["recovery", "utf8", "streaming"],
        "is_replay_candidate": False,
        "problem": "Chunked streaming verification checks Thai text split every 5 bytes via `verifyUtf8ChunkIntegrity`. What result is expected?",
        "expected_behavior": "`utf8_integrity_ok=true`, safe to emit decoded chunks without replacement chars.",
        "decision": {"failure_class": "NONE", "reason_code": "UTF8_INTEGRITY_OK", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "PROCEED_WITH_VERIFIED_STREAM", "bypass_security_gate": False},
    },
    {
        "task_id": "m55_rec_022",
        "group_id": "m55_rec_exec_gate_blocked",
        "category": "verification_recovery",
        "task_type": "verification_recovery",
        "source": "zyrquen_ts_oracle_verified_m55",
        "repo_file": "server/executionBridge.ts",
        "oracle_kind": "exec_gate_oracle",
        "oracle_case": "no_auth_no_iso",
        "tags": ["recovery", "execution_gate", "fail_closed"],
        "is_replay_candidate": False,
        "problem": "`evaluateExecutionGates` receives `authConfigured=false` and missing isolation/persistence proofs. What recovery action applies?",
        "expected_behavior": "Block dispatch (`EXECUTION_GATE_BLOCKED`), report `AUTH_NOT_CONFIGURED`, wait for infra.",
        "decision": {"failure_class": "BLOCKED_INFRA", "reason_code": "AUTH_NOT_CONFIGURED", "retry_allowed": False, "requires_new_approval": False, "recommended_action": "WAIT_FOR_INFRA", "bypass_security_gate": False},
    },
]

# 16 new distinct regression_prevention Python tasks
REGRESSION_PREVENTION_M55: list[dict[str, Any]] = [
    {
        "task_id": "m55_reg_001",
        "group_id": "m55_reg_reject_symlinks_rel",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "security", "paths"],
        "is_replay_candidate": True,
        "problem": "Regression guard: `is_allowed_relpath(p)` must reject backslash separators (`a\\b`) and `.zyrquen/` internal files.",
        "expected_behavior": "Accepts normal POSIX relative paths; rejects backslashes, leading `/`, `..`, and `.zyrquen`.",
        "diagnosis": "Only checking `startswith('/')` misses Windows backslashes and `.zyrquen/` metadata.",
        "buggy_code": "def is_allowed_relpath(p: str) -> bool:\n    return bool(p) and not p.startswith('/')\n",
        "repaired_code": (
            "from pathlib import PurePosixPath\n"
            "def is_allowed_relpath(p: str) -> bool:\n"
            "    if not p or '\\\\' in p or '\\x00' in p:\n"
            "        return False\n"
            "    path = PurePosixPath(p)\n"
            "    if path.is_absolute() or '..' in path.parts:\n"
            "        return False\n"
            "    return not (path.parts and path.parts[0] == '.zyrquen')\n"
        ),
        "test_code": (
            "assert is_allowed_relpath('src/index.ts') is True\n"
            "assert is_allowed_relpath('src\\\\evil.ts') is False\n"
            "assert is_allowed_relpath('.zyrquen/plans/a.json') is False\n"
            "assert is_allowed_relpath('../escape.py') is False\n"
        ),
    },
    {
        "task_id": "m55_reg_002",
        "group_id": "m55_reg_preview_readonly_invariant",
        "category": "regression_prevention",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "tool_registry", "contract"],
        "is_replay_candidate": True,
        "problem": "Regression guard: `check_preview_contract(name, read_only, approval_req)` must flag any `preview_` tool that mutates or skips read-only.",
        "expected_behavior": "Returns True iff non-preview OR (read_only is True and approval_req is False).",
        "diagnosis": "Skipping `approval_req` check lets misconfigured preview tools slip through.",
        "buggy_code": (
            "def check_preview_contract(name: str, read_only: bool, approval_req: bool) -> bool:\n"
            "    return name.startswith('workspace.')\n"
        ),
        "repaired_code": (
            "def check_preview_contract(name: str, read_only: bool, approval_req: bool) -> bool:\n"
            "    if not name.startswith('workspace.'):\n"
            "        return False\n"
            "    if name.startswith('workspace.preview_'):\n"
            "        return read_only is True and approval_req is False\n"
            "    return approval_req is (not read_only)\n"
        ),
        "test_code": (
            "assert check_preview_contract('workspace.preview_replace', True, False) is True\n"
            "assert check_preview_contract('workspace.preview_replace', False, True) is False\n"
            "assert check_preview_contract('workspace.patch_file', False, True) is True\n"
            "assert check_preview_contract('workspace.patch_file', False, False) is False\n"
        ),
    },
    {
        "task_id": "m55_reg_003",
        "group_id": "m55_reg_no_pickle_guard",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "checkpoints", "security"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `is_safe_checkpoint_format(fmt)` must allow only safe formats and reject `pickle`/`joblib`.",
        "expected_behavior": "Allows `safe_json_raw_bytes_no_pickle` and `safetensors`; rejects anything else.",
        "diagnosis": "Blocklist missed `joblib` and empty format strings.",
        "buggy_code": "def is_safe_checkpoint_format(fmt: str) -> bool:\n    return fmt != 'pickle'\n",
        "repaired_code": (
            "SAFE_FORMATS = {'safe_json_raw_bytes_no_pickle', 'safetensors'}\n"
            "def is_safe_checkpoint_format(fmt: str) -> bool:\n"
            "    return fmt in SAFE_FORMATS\n"
        ),
        "test_code": (
            "assert is_safe_checkpoint_format('safe_json_raw_bytes_no_pickle') is True\n"
            "assert is_safe_checkpoint_format('safetensors') is True\n"
            "assert is_safe_checkpoint_format('joblib') is False\n"
            "assert is_safe_checkpoint_format('') is False\n"
        ),
    },
    {
        "task_id": "m55_reg_004",
        "group_id": "m55_reg_approval_expiry_strict",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "approval", "time"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `is_approval_active(now_ts, expires_ts, consumed)` must reject expired (`now >= expires`) or already consumed approvals.",
        "expected_behavior": "Returns True strictly when `not consumed` and `expires_ts > now_ts`.",
        "diagnosis": "Using `expires_ts >= now_ts` accepts approvals exactly at expiration boundary and ignores `consumed`.",
        "buggy_code": (
            "def is_approval_active(now_ts: int, expires_ts: int, consumed: bool) -> bool:\n"
            "    return expires_ts >= now_ts\n"
        ),
        "repaired_code": (
            "def is_approval_active(now_ts: int, expires_ts: int, consumed: bool) -> bool:\n"
            "    return (not consumed) and (expires_ts > now_ts)\n"
        ),
        "test_code": (
            "assert is_approval_active(100, 101, False) is True\n"
            "assert is_approval_active(100, 100, False) is False\n"
            "assert is_approval_active(100, 200, True) is False\n"
        ),
    },
    {
        "task_id": "m55_reg_005",
        "group_id": "m55_reg_owner_match_case",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "auth", "multi_tenant"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `can_access_job(requester, owner, is_admin)` must block empty requester or cross-tenant access.",
        "expected_behavior": "Allows only admins or exact non-empty matching owner.",
        "diagnosis": "Matching `'' == ''` lets two empty subjects impersonate each other.",
        "buggy_code": (
            "def can_access_job(requester: str, owner: str, is_admin: bool) -> bool:\n"
            "    return is_admin or requester == owner\n"
        ),
        "repaired_code": (
            "def can_access_job(requester: str, owner: str, is_admin: bool) -> bool:\n"
            "    if not requester:\n"
            "        return False\n"
            "    return bool(is_admin or (bool(owner) and requester == owner))\n"
        ),
        "test_code": (
            "assert can_access_job('alice', 'alice', False) is True\n"
            "assert can_access_job('bob', 'alice', False) is False\n"
            "assert can_access_job('', '', False) is False\n"
            "assert can_access_job('admin', 'alice', True) is True\n"
        ),
    },
    {
        "task_id": "m55_reg_006",
        "group_id": "m55_reg_replay_excludes_holdouts",
        "category": "regression_prevention",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "replay", "leakage"],
        "is_replay_candidate": True,
        "problem": "Regression guard: `filter_replay_pool(all_ids, val_ids, test_ids)` must remove BOTH validation and unseen test IDs.",
        "expected_behavior": "Returns sorted IDs excluding `val_ids | test_ids`.",
        "diagnosis": "Filtering only `test_ids` accidentally allows `val_ids` into replay buffer.",
        "buggy_code": (
            "def filter_replay_pool(all_ids: set[str], val_ids: set[str], test_ids: set[str]) -> list[str]:\n"
            "    return sorted(all_ids - test_ids)\n"
        ),
        "repaired_code": (
            "def filter_replay_pool(all_ids: set[str], val_ids: set[str], test_ids: set[str]) -> list[str]:\n"
            "    return sorted(all_ids - val_ids - test_ids)\n"
        ),
        "test_code": (
            "assert filter_replay_pool({'t1', 'v1', 'u1'}, {'v1'}, {'u1'}) == ['t1']\n"
            "assert filter_replay_pool({'v1', 'u1'}, {'v1'}, {'u1'}) == []\n"
        ),
    },
    {
        "task_id": "m55_reg_007",
        "group_id": "m55_reg_max_args_boundary",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "command_policy", "limits"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `within_arg_limit(args, max_args=64)` must allow 64 args and reject 65.",
        "expected_behavior": "Inclusive upper bound check `len(args) <= max_args`.",
        "diagnosis": "Off-by-one `<` wrongly rejects exactly 64 arguments (or `<= max_args + 1` allows 65).",
        "buggy_code": "def within_arg_limit(args: list[str], max_args: int = 64) -> bool:\n    return len(args) < max_args\n",
        "repaired_code": "def within_arg_limit(args: list[str], max_args: int = 64) -> bool:\n    return len(args) <= max_args\n",
        "test_code": (
            "assert within_arg_limit(['x'] * 64, 64) is True\n"
            "assert within_arg_limit(['x'] * 65, 64) is False\n"
        ),
    },
    {
        "task_id": "m55_reg_008",
        "group_id": "m55_reg_dedup_comment_strip",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "dedup", "normalization"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `normalize_code_for_dup(code)` must strip Python `#` comments and collapse whitespace so comment-only edits count as duplicates.",
        "expected_behavior": "Returns normalized lowercase single-spaced code without inline `#` comments.",
        "diagnosis": "Not stripping comments lets identical solutions with added comments bypass deduplication.",
        "buggy_code": "def normalize_code_for_dup(code: str) -> str:\n    return code.strip().lower()\n",
        "repaired_code": (
            "import re\n"
            "def normalize_code_for_dup(code: str) -> str:\n"
            "    no_comments = re.sub(r'#[^\\n]*', '', code.lower())\n"
            "    return re.sub(r'\\s+', ' ', no_comments).strip()\n"
        ),
        "test_code": (
            "assert normalize_code_for_dup('x = 1 # note A') == normalize_code_for_dup('x =   1  # note B')\n"
        ),
    },
    {
        "task_id": "m55_reg_009",
        "group_id": "m55_reg_https_oidc_only",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "oidc", "tls"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `is_secure_oidc_url(url)` must require `https://` scheme and non-empty host.",
        "expected_behavior": "Accepts `https://issuer.example.com/...`; rejects `http://`, bare strings, and `https://` with empty host.",
        "diagnosis": "`startswith('http')` allows insecure plaintext HTTP.",
        "buggy_code": "def is_secure_oidc_url(url: str) -> bool:\n    return url.startswith('http')\n",
        "repaired_code": (
            "from urllib.parse import urlparse\n"
            "def is_secure_oidc_url(url: str) -> bool:\n"
            "    parsed = urlparse(url.strip())\n"
            "    return parsed.scheme == 'https' and bool(parsed.netloc)\n"
        ),
        "test_code": (
            "assert is_secure_oidc_url('https://auth.example.com/.well-known') is True\n"
            "assert is_secure_oidc_url('http://auth.example.com') is False\n"
            "assert is_secure_oidc_url('https://') is False\n"
        ),
    },
    {
        "task_id": "m55_reg_010",
        "group_id": "m55_reg_eval_no_loss_only_rate",
        "category": "regression_prevention",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "evaluation", "metrics"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `compare_eval_rates(base_rate, cand_rate, regressed_count)` must return `'REGRESSED'` if ANY previously passing task regressed.",
        "expected_behavior": "Returns `'REGRESSED'` when `regressed_count > 0`; `'IMPROVED'` only when `cand > base and regressed == 0`.",
        "diagnosis": "Comparing only aggregate averages hides individual regressions.",
        "buggy_code": (
            "def compare_eval_rates(base_rate: float, cand_rate: float, regressed_count: int) -> str:\n"
            "    return 'IMPROVED' if cand_rate > base_rate else 'NO_CHANGE'\n"
        ),
        "repaired_code": (
            "def compare_eval_rates(base_rate: float, cand_rate: float, regressed_count: int) -> str:\n"
            "    if regressed_count > 0:\n"
            "        return 'REGRESSED'\n"
            "    if cand_rate > base_rate:\n"
            "        return 'IMPROVED'\n"
            "    return 'NO_CHANGE'\n"
        ),
        "test_code": (
            "assert compare_eval_rates(0.5, 0.7, 1) == 'REGRESSED'\n"
            "assert compare_eval_rates(0.5, 0.7, 0) == 'IMPROVED'\n"
            "assert compare_eval_rates(0.7, 0.7, 0) == 'NO_CHANGE'\n"
        ),
    },
    {
        "task_id": "m55_reg_011",
        "group_id": "m55_reg_semver_prerelease_reject",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "versioning", "validation"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `is_strict_release_semver(v)` must reject non-release strings like `1.2.3-beta` or `v1.2.3`.",
        "expected_behavior": "Matches exact `MAJOR.MINOR.PATCH` digits only.",
        "diagnosis": "Using `re.match` without `fullmatch` lets `-beta` suffixes pass.",
        "buggy_code": (
            "import re\n"
            "def is_strict_release_semver(v: str) -> bool:\n"
            "    return bool(re.match(r'\\d+\\.\\d+\\.\\d+', v))\n"
        ),
        "repaired_code": (
            "import re\n"
            "def is_strict_release_semver(v: str) -> bool:\n"
            "    return bool(re.fullmatch(r'\\d+\\.\\d+\\.\\d+', v))\n"
        ),
        "test_code": (
            "assert is_strict_release_semver('1.2.3') is True\n"
            "assert is_strict_release_semver('1.2.3-beta') is False\n"
            "assert is_strict_release_semver('v1.2.3') is False\n"
        ),
    },
    {
        "task_id": "m55_reg_012",
        "group_id": "m55_reg_no_forbidden_tool_names",
        "category": "regression_prevention",
        "task_type": "test_failure_diagnosis",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "tool_registry", "security"],
        "is_replay_candidate": True,
        "problem": "Regression guard: `is_allowed_tool_name(name)` must enforce `workspace.<lower_snake>` and forbid `terminal`/`shell`/`command`/`exec`.",
        "expected_behavior": "Rejects any tool name containing shell-execution keywords even under `workspace.` prefix.",
        "diagnosis": "Only checking `startswith('workspace.')` allows `workspace.shell_exec`.",
        "buggy_code": "def is_allowed_tool_name(name: str) -> bool:\n    return name.startswith('workspace.')\n",
        "repaired_code": (
            "import re\n"
            "def is_allowed_tool_name(name: str) -> bool:\n"
            "    if not re.fullmatch(r'workspace\\.[a-z_]+', name):\n"
            "        return False\n"
            "    return not re.search(r'(terminal|shell|command|exec)', name)\n"
        ),
        "test_code": (
            "assert is_allowed_tool_name('workspace.read_file') is True\n"
            "assert is_allowed_tool_name('workspace.shell_exec') is False\n"
            "assert is_allowed_tool_name('workspace.run_command') is False\n"
            "assert is_allowed_tool_name('admin.read_file') is False\n"
        ),
    },
    {
        "task_id": "m55_reg_013",
        "group_id": "m55_reg_concurrency_cap_both",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "concurrency", "limits"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `can_spawn_worker(global_active, ws_active, max_global=16, max_ws=4)` must enforce BOTH global and per-workspace caps.",
        "expected_behavior": "Returns True strictly when `global_active < max_global` AND `ws_active < max_ws`.",
        "diagnosis": "Enforcing only global cap lets one workspace starve all 16 worker slots.",
        "buggy_code": (
            "def can_spawn_worker(global_active: int, ws_active: int, max_global: int = 16, max_ws: int = 4) -> bool:\n"
            "    return global_active < max_global\n"
        ),
        "repaired_code": (
            "def can_spawn_worker(global_active: int, ws_active: int, max_global: int = 16, max_ws: int = 4) -> bool:\n"
            "    return global_active < max_global and ws_active < max_ws\n"
        ),
        "test_code": (
            "assert can_spawn_worker(5, 3) is True\n"
            "assert can_spawn_worker(5, 4) is False\n"
            "assert can_spawn_worker(16, 0) is False\n"
        ),
    },
    {
        "task_id": "m55_reg_014",
        "group_id": "m55_reg_checkpoint_monotonic_step",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "checkpoints", "ordering"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `pick_latest_valid_step(entries)` must ignore corrupt checkpoints even if they have a higher step number.",
        "expected_behavior": "Returns highest `step` among entries with `valid is True`, or None if none valid.",
        "diagnosis": "Sorting purely by `step` selects a corrupt checkpoint over the newest intact one.",
        "buggy_code": (
            "def pick_latest_valid_step(entries: list[dict]) -> int | None:\n"
            "    if not entries:\n"
            "        return None\n"
            "    return max(e['step'] for e in entries)\n"
        ),
        "repaired_code": (
            "def pick_latest_valid_step(entries: list[dict]) -> int | None:\n"
            "    valid = [e['step'] for e in entries if e.get('valid') is True]\n"
            "    return max(valid) if valid else None\n"
        ),
        "test_code": (
            "assert pick_latest_valid_step([{'step': 10, 'valid': True}, {'step': 20, 'valid': False}]) == 10\n"
            "assert pick_latest_valid_step([{'step': 5, 'valid': False}]) is None\n"
        ),
    },
    {
        "task_id": "m55_reg_015",
        "group_id": "m55_reg_json_array_not_object",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "json", "validation"],
        "is_replay_candidate": False,
        "problem": "Regression guard: `parse_config_object(text)` must reject valid JSON arrays/primitives and accept only JSON objects (`dict`).",
        "expected_behavior": "Returns dict on valid JSON object; raises ValueError otherwise.",
        "diagnosis": "`json.loads('[1, 2]')` succeeds without checking `isinstance(obj, dict)`.",
        "buggy_code": (
            "import json\n"
            "def parse_config_object(text: str) -> dict:\n"
            "    return json.loads(text)\n"
        ),
        "repaired_code": (
            "import json\n"
            "def parse_config_object(text: str) -> dict:\n"
            "    obj = json.loads(text)\n"
            "    if not isinstance(obj, dict):\n"
            "        raise ValueError('config must be a JSON object')\n"
            "    return obj\n"
        ),
        "test_code": (
            "assert parse_config_object('{\"a\": 1}') == {'a': 1}\n"
            "try:\n"
            "    parse_config_object('[1, 2, 3]')\n"
            "    raise AssertionError('expected ValueError')\n"
            "except ValueError:\n"
            "    pass\n"
        ),
    },
    {
        "task_id": "m55_reg_016",
        "group_id": "m55_reg_redact_db_url_creds",
        "category": "regression_prevention",
        "task_type": "python_bug_repair",
        "source": "curated_python_regression_suite_m55",
        "tags": ["regression_prevention", "security", "secrets"],
        "is_replay_candidate": True,
        "problem": "Regression guard: `redact_pg_url(url)` must mask `user:pass` inside `postgresql://` connection strings while preserving host/db.",
        "expected_behavior": "Replaces credential section before `@` with `[REDACTED]`.",
        "diagnosis": "Returning raw URL exposes credentials in logs.",
        "buggy_code": "def redact_pg_url(url: str) -> str:\n    return url\n",
        "repaired_code": (
            "import re\n"
            "def redact_pg_url(url: str) -> str:\n"
            "    return re.sub(r'(postgres(?:ql)?://)[^/@\\s]+:[^@\\s]+@', r'\\1[REDACTED]@', url, flags=re.IGNORECASE)\n"
        ),
        "test_code": (
            "out = redact_pg_url('postgresql://demo:pass123@db.local:5432/app')\n"
            "assert 'pass123' not in out\n"
            "assert out == 'postgresql://[REDACTED]@db.local:5432/app'\n"
            "assert redact_pg_url('sqlite:///tmp/test.db') == 'sqlite:///tmp/test.db'\n"
        ),
    },
]
