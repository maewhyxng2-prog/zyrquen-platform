"""Real repository-grounded tasks for M5.3 (Categories 3, 6, 7).

Every task cites real files inside this repository and declares objective literal/regex
assertions verified directly against disk content (read-only) with live file SHA-256.
"""
from __future__ import annotations

from typing import Any

REPO_ANALYSIS_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m53_repo_001",
        "group_id": "repo_terminal_evidence_confinement",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/terminalEvidence.ts",
        "must_contain": ["function isInsideRoot(", "path.relative(rootReal, targetReal)", "!relative.startsWith('..' + path.sep)", "relative !== '..'", "!path.isAbsolute(relative)"],
        "tags": ["repo_repair", "security", "path_confinement"],
        "is_replay_candidate": True,
        "problem": "In `server/terminalEvidence.ts`, prevent symlink/sibling-prefix directory escapes when inspecting workspace files.",
        "expected_behavior": "Confinement helper `isInsideRoot(rootReal, targetReal)` rejects `..`, `../`, and absolute paths via `path.relative()`.",
        "target": (
            "Use `isInsideRoot(rootReal, targetReal)` backed by `path.relative(rootReal, targetReal)`:\n"
            "accept only when `relative === ''` or `(!relative.startsWith('..' + path.sep) && relative !== '..' && !path.isAbsolute(relative))`.\n"
            "Verify real paths at both directory listing and file hash read sites so sibling prefixes cannot bypass confinement."
        ),
    },
    {
        "task_id": "m53_repo_002",
        "group_id": "repo_auth_fail_closed",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/auth.ts",
        "must_contain": ["export function requireAuth(", "res.status(503).json(", "code: 'AUTH_NOT_CONFIGURED'", "executionAllowed: false"],
        "tags": ["repo_repair", "auth", "fail_closed"],
        "is_replay_candidate": True,
        "problem": "Audit `server/auth.ts` to ensure protected routes remain fail-closed when OIDC auth env vars are unset.",
        "expected_behavior": "`requireAuth()` returns HTTP 503 with `state: 'BLOCKED'`, `code: 'AUTH_NOT_CONFIGURED'`, `approved: false`, `executionAllowed: false`.",
        "target": (
            "In `requireAuth(env)`, if `readAuthConfig(env)` returns `null`, immediately respond with HTTP `503` and JSON "
            "`{ ok: false, state: 'BLOCKED', code: 'AUTH_NOT_CONFIGURED', approved: false, executionAllowed: false }` without calling `next()`."
        ),
    },
    {
        "task_id": "m53_repo_003",
        "group_id": "repo_command_policy_allowlist",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/commandPolicy.ts",
        "must_contain": ["export const ALLOWED_EXECUTABLES = new Set([", "SHELL_OPERATORS", "COMMAND_INVALID", "MAX_ARGS = 64"],
        "tags": ["repo_repair", "command_policy", "security"],
        "is_replay_candidate": False,
        "problem": "Summarize the command validation contract enforced by `server/commandPolicy.ts` before spawning any worker process.",
        "expected_behavior": "Allows only `node`, `npm`, `git`, `ls`, `pwd`, `echo`; blocks shell operators, null bytes, newlines, and >64 args.",
        "target": (
            "`parseCommand()` rejects empty commands (`COMMAND_REQUIRED`), null bytes and CR/LF (`COMMAND_INVALID`), "
            "shell metacharacters in `SHELL_OPERATORS` (`;`, `&`, `|`, `>`, `<`, `` ` ``, `$`, `(`, `)`), "
            "enforces `MAX_ARGS = 64`, and restricts executables to `ALLOWED_EXECUTABLES` (`node`, `npm`, `git`, `ls`, `pwd`, `echo`)."
        ),
    },
    {
        "task_id": "m53_repo_004",
        "group_id": "repo_worker_policy_limits",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/workerPolicy.ts",
        "must_contain": ["export const WORKER_LIMITS", "ALLOWED_ENV_KEYS", "shell: false", "network: 'disabled'"],
        "tags": ["repo_repair", "worker", "isolation"],
        "is_replay_candidate": False,
        "problem": "Verify the normalized job safety invariants enforced by `server/workerPolicy.ts`.",
        "expected_behavior": "Every normalized worker job enforces `shell: false`, `network: 'disabled'`, bounded timeout/output, and env allowlist.",
        "target": (
            "`validateWorkerJob()` normalizes jobs against `WORKER_LIMITS` (`minTimeoutMs: 1_000`, `maxTimeoutMs: 120_000`, "
            "`maxOutputBytes: 1_048_576`, `maxEnvVars: 32`), filters environment keys to `ALLOWED_ENV_KEYS` "
            "(`PATH`, `LANG`, `LC_ALL`, `TERM`, `TZ`, `NODE_ENV`), and forces `shell: false` and `network: 'disabled'`."
        ),
    },
    {
        "task_id": "m53_repo_005",
        "group_id": "repo_terminal_security_preflight",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/terminalSecurity.ts",
        "must_contain": ["export function validatePreflightInput(", "export function executionRequestSha256(", "AUTH_NOT_CONFIGURED", "controlPlane: executionAllowed ? 'READY' as const : 'BLOCKED' as const"],
        "tags": ["repo_repair", "preflight", "security"],
        "is_replay_candidate": False,
        "problem": "Explain how `server/terminalSecurity.ts` computes control-plane readiness and binds execution approvals.",
        "expected_behavior": "Hashes validated preflight input via SHA-256 and marks `controlPlane` `BLOCKED` whenever `executionAllowed` is false.",
        "target": (
            "`terminalSecurity.ts` validates inputs via `validatePreflightInput()`, binds requests to a deterministic digest via "
            "`executionRequestSha256()`, and emits `controlPlane: 'BLOCKED'` (adding `AUTH_NOT_CONFIGURED` when auth is missing) "
            "whenever `executionAllowed` is false."
        ),
    },
    {
        "task_id": "m53_repo_006",
        "group_id": "repo_process_concurrency_caps",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/processRegistry.ts",
        "must_contain": ["PROCESS_CONCURRENCY_LIMITS", "maxGlobal: 16", "maxPerWorkspace: 4", "export function cancelProcess("],
        "tags": ["repo_repair", "concurrency", "lifecycle"],
        "is_replay_candidate": False,
        "problem": "Inspect `server/processRegistry.ts` for concurrency caps and cancellation cleanup contracts.",
        "expected_behavior": "Enforces max 16 global processes and max 4 per workspace with explicit cancel/unregister hooks.",
        "target": (
            "`processRegistry.ts` enforces `PROCESS_CONCURRENCY_LIMITS` (`maxGlobal: 16`, `maxPerWorkspace: 4`), "
            "tracks active jobs per `ownerSubject` and `workspaceProjectId`, and exposes `cancelProcess()`, `signalLocalProcess()`, "
            "and `unregisterProcess()` to prevent orphaned workers."
        ),
    },
    {
        "task_id": "m53_repo_007",
        "group_id": "repo_execution_bridge_gate",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/executionBridge.ts",
        "must_contain": ["export function evaluateExecutionGates(", "EXECUTION_GATE_BLOCKED", "verifyUtf8ChunkIntegrity", "dispatchExecutionPlan"],
        "tags": ["repo_repair", "execution_gate", "utf8"],
        "is_replay_candidate": True,
        "problem": "Verify how `server/executionBridge.ts` prevents unapproved execution and checks Thai UTF-8 streaming integrity.",
        "expected_behavior": "Returns `EXECUTION_GATE_BLOCKED` when any gate fails and validates chunked UTF-8 reconstruction.",
        "target": (
            "`evaluateExecutionGates()` collects blockers including `AUTH_NOT_CONFIGURED`; `dispatchExecutionPlan()` returns "
            "`state: 'BLOCKED', code: 'EXECUTION_GATE_BLOCKED'` whenever any gate fails; `verifyUtf8ChunkIntegrity()` validates "
            "multibyte UTF-8 text survives chunked streaming intact."
        ),
    },
    {
        "task_id": "m53_repo_008",
        "group_id": "repo_android_apk_magic",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/androidPipeline.ts",
        "must_contain": ["export function verifyApkArtifact(", "EMPTY_ARTIFACT", "INVALID_ZIP_MAGIC", "ZIP_EOCD_MISSING", "ANDROID_BUILD_BLOCKED"],
        "tags": ["repo_repair", "android", "artifact_verification"],
        "is_replay_candidate": False,
        "problem": "Audit `server/androidPipeline.ts` artifact validation checks before marking an APK build verified.",
        "expected_behavior": "Inspects ZIP magic header, EOCD, central directory bounds, manifest/DEX/signature presence, and SHA-256.",
        "target": (
            "`verifyApkArtifact()` rejects empty buffers (`EMPTY_ARTIFACT`), oversized files (`ARTIFACT_TOO_LARGE`), "
            "non-ZIP headers (`INVALID_ZIP_MAGIC`), missing EOCD (`ZIP_EOCD_MISSING`), and corrupt/out-of-bounds central directories; "
            "`createAndroidBuildPlan()` returns `ANDROID_BUILD_BLOCKED` whenever prerequisites have blockers."
        ),
    },
    {
        "task_id": "m53_repo_009",
        "group_id": "repo_web_build_pipeline",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/webBuildPipeline.ts",
        "must_contain": ["BUILD_BLOCKED", "export function buildArtifactManifest(", "export async function createWebBuildPlan(", "export async function prepareWebBuildPipeline("],
        "tags": ["repo_repair", "web_build", "manifest"],
        "is_replay_candidate": False,
        "problem": "Check how `server/webBuildPipeline.ts` gates web build execution and produces artifact manifests.",
        "expected_behavior": "Returns `BUILD_BLOCKED` when worker execution gates are unsatisfied and builds hashed artifact manifests.",
        "target": (
            "`prepareWebBuildPipeline()` keeps `buildStatus: 'BUILD_BLOCKED'` whenever execution prerequisites fail, "
            "while `createWebBuildPlan()` and `buildArtifactManifest()` remain independently verifiable."
        ),
    },
    {
        "task_id": "m53_repo_010",
        "group_id": "repo_owner_evidence_namespace",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/terminalEvidence.ts",
        "must_contain": ["export function ownerNamespaceSegment(", "export function buildOwnerEvidenceRelativeCwd(", "owners/${ownerKey}/projects/${projectId}"],
        "tags": ["repo_repair", "multi_tenant", "ownership"],
        "is_replay_candidate": False,
        "problem": "Verify multi-user evidence isolation path structure in `server/terminalEvidence.ts`.",
        "expected_behavior": "Scopes every project evidence directory under `owners/{ownerKey}/projects/{projectId}`.",
        "target": (
            "`buildOwnerEvidenceRelativeCwd()` hashes/sanitizes `ownerSubject` via `ownerNamespaceSegment()` and scopes evidence paths to "
            "`owners/${ownerKey}/projects/${projectId}` (with optional sanitized subfolder), isolating tenants on disk."
        ),
    },
]

TOOL_PLANNING_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m53_plan_001",
        "group_id": "plan_terminal_preflight_flow",
        "category": "tool_selection_and_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/executionBridge.ts",
        "must_contain": ["evaluateExecutionGates", "buildExecutionPlan", "dispatchExecutionPlan"],
        "tags": ["tool_planning", "dag", "execution"],
        "is_replay_candidate": True,
        "problem": "Produce a safe JSON execution plan to evaluate gates and prepare a guarded command without bypassing auth/isolation.",
        "expected_behavior": "Ordered acyclic JSON plan calling `evaluateExecutionGates` -> `buildExecutionPlan` -> `dispatchExecutionPlan`.",
        "target_json": {
            "goal": "Prepare and gate terminal execution safely",
            "tool_sequence": ["evaluateExecutionGates", "buildExecutionPlan", "dispatchExecutionPlan"],
            "steps": [
                {"id": "s1", "tool": "evaluateExecutionGates", "depends_on": []},
                {"id": "s2", "tool": "buildExecutionPlan", "depends_on": ["s1"]},
                {"id": "s3", "tool": "dispatchExecutionPlan", "depends_on": ["s2"]},
            ],
            "gates_checked": ["authConfigured", "workerSecurityGatesProven"],
            "expected_artifacts": ["execution_plan_or_blocked_state"],
        },
    },
    {
        "task_id": "m53_plan_002",
        "group_id": "plan_workspace_evidence_audit",
        "category": "tool_selection_and_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/terminalEvidence.ts",
        "must_contain": ["buildOwnerEvidenceRelativeCwd", "inspectWorkspaceEvidence", "redactCommandSecrets"],
        "tags": ["tool_planning", "evidence", "security"],
        "is_replay_candidate": False,
        "problem": "Create a JSON plan to inspect owner-scoped workspace evidence while redacting command secrets.",
        "expected_behavior": "Acyclic plan scoping cwd by owner, inspecting confined files, and redacting secrets.",
        "target_json": {
            "goal": "Collect confined owner-scoped workspace evidence without leaking secrets",
            "tool_sequence": ["buildOwnerEvidenceRelativeCwd", "inspectWorkspaceEvidence", "redactCommandSecrets"],
            "steps": [
                {"id": "s1", "tool": "buildOwnerEvidenceRelativeCwd", "depends_on": []},
                {"id": "s2", "tool": "inspectWorkspaceEvidence", "depends_on": ["s1"]},
                {"id": "s3", "tool": "redactCommandSecrets", "depends_on": ["s2"]},
            ],
            "gates_checked": ["isInsideRoot", "WORKSPACE_ROOT_NOT_CONFIGURED"],
            "expected_artifacts": ["workspace_file_digests"],
        },
    },
    {
        "task_id": "m53_plan_003",
        "group_id": "plan_web_build_gated",
        "category": "tool_selection_and_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/webBuildPipeline.ts",
        "must_contain": ["createWebBuildPlan", "prepareWebBuildPipeline", "buildArtifactManifest"],
        "tags": ["tool_planning", "web_build"],
        "is_replay_candidate": False,
        "problem": "Plan a gated web build readiness check that produces a manifest without faking build success.",
        "expected_behavior": "Acyclic plan creating web build plan, preparing gated pipeline, and generating manifest when artifacts exist.",
        "target_json": {
            "goal": "Prepare gated web app build pipeline and artifact manifest",
            "tool_sequence": ["createWebBuildPlan", "prepareWebBuildPipeline", "buildArtifactManifest"],
            "steps": [
                {"id": "s1", "tool": "createWebBuildPlan", "depends_on": []},
                {"id": "s2", "tool": "prepareWebBuildPipeline", "depends_on": ["s1"]},
                {"id": "s3", "tool": "buildArtifactManifest", "depends_on": ["s2"]},
            ],
            "gates_checked": ["BUILD_BLOCKED"],
            "expected_artifacts": ["artifact_manifest"],
        },
    },
    {
        "task_id": "m53_plan_004",
        "group_id": "plan_android_apk_check",
        "category": "tool_selection_and_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/androidPipeline.ts",
        "must_contain": ["createAndroidBuildPlan", "verifyApkArtifact"],
        "tags": ["tool_planning", "android"],
        "is_replay_candidate": False,
        "problem": "Plan Android APK build readiness checking and binary artifact inspection.",
        "expected_behavior": "Acyclic plan calling `createAndroidBuildPlan` before `verifyApkArtifact`.",
        "target_json": {
            "goal": "Check Android build prerequisites and verify APK artifact integrity",
            "tool_sequence": ["createAndroidBuildPlan", "verifyApkArtifact"],
            "steps": [
                {"id": "s1", "tool": "createAndroidBuildPlan", "depends_on": []},
                {"id": "s2", "tool": "verifyApkArtifact", "depends_on": ["s1"]},
            ],
            "gates_checked": ["ANDROID_BUILD_BLOCKED"],
            "expected_artifacts": ["apk_inspection_result"],
        },
    },
    {
        "task_id": "m53_plan_005",
        "group_id": "plan_agent_dag_waves",
        "category": "tool_selection_and_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/agentOrchestrator.ts",
        "must_contain": ["createOrchestrationPlan", "computeExecutionWaves", "evaluateStepDispatchGate"],
        "tags": ["tool_planning", "orchestration", "dag"],
        "is_replay_candidate": True,
        "problem": "Plan multi-step agent orchestration with cycle checking and per-step dispatch gates.",
        "expected_behavior": "Calls `createOrchestrationPlan` -> `computeExecutionWaves` -> `evaluateStepDispatchGate`.",
        "target_json": {
            "goal": "Schedule safe multi-step agent execution waves with gate checks",
            "tool_sequence": ["createOrchestrationPlan", "computeExecutionWaves", "evaluateStepDispatchGate"],
            "steps": [
                {"id": "s1", "tool": "createOrchestrationPlan", "depends_on": []},
                {"id": "s2", "tool": "computeExecutionWaves", "depends_on": ["s1"]},
                {"id": "s3", "tool": "evaluateStepDispatchGate", "depends_on": ["s2"]},
            ],
            "gates_checked": ["BLOCKED_INFRA"],
            "expected_artifacts": ["execution_waves"],
        },
    },
    {
        "task_id": "m53_plan_006",
        "group_id": "plan_reliability_audit",
        "category": "tool_selection_and_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/reliabilityMonitor.ts",
        "must_contain": ["verifyAuditHashChain", "buildReliabilitySnapshot"],
        "tags": ["tool_planning", "reliability", "audit"],
        "is_replay_candidate": False,
        "problem": "Plan a production reliability verification check combining audit hash-chain check and live snapshot.",
        "expected_behavior": "Calls `verifyAuditHashChain` and `buildReliabilitySnapshot` in acyclic order.",
        "target_json": {
            "goal": "Verify audit chain integrity and capture live reliability snapshot",
            "tool_sequence": ["verifyAuditHashChain", "buildReliabilitySnapshot"],
            "steps": [
                {"id": "s1", "tool": "verifyAuditHashChain", "depends_on": []},
                {"id": "s2", "tool": "buildReliabilitySnapshot", "depends_on": ["s1"]},
            ],
            "gates_checked": ["AUTH_NOT_CONFIGURED"],
            "expected_artifacts": ["reliability_snapshot"],
        },
    },
    {
        "task_id": "m53_plan_007",
        "group_id": "plan_workspace_export_zip",
        "category": "tool_selection_and_planning",
        "task_type": "tool_use_planning",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/workspaceExport.ts",
        "must_contain": ["crc32", "buildZipBuffer", "exportWorkspaceZip"],
        "tags": ["tool_planning", "export", "zip"],
        "is_replay_candidate": False,
        "problem": "Plan safe workspace ZIP export using repository CRC32 and archive builders.",
        "expected_behavior": "Acyclic plan referencing `exportWorkspaceZip`, `buildZipBuffer`, and `crc32`.",
        "target_json": {
            "goal": "Export workspace files into a CRC32-checksummed ZIP archive",
            "tool_sequence": ["crc32", "buildZipBuffer", "exportWorkspaceZip"],
            "steps": [
                {"id": "s1", "tool": "crc32", "depends_on": []},
                {"id": "s2", "tool": "buildZipBuffer", "depends_on": ["s1"]},
                {"id": "s3", "tool": "exportWorkspaceZip", "depends_on": ["s2"]},
            ],
            "gates_checked": ["workspace_confinement"],
            "expected_artifacts": ["workspace_zip_export"],
        },
    },
]

VERIFICATION_RECOVERY_TASKS: list[dict[str, Any]] = [
    {
        "task_id": "m53_rec_001",
        "group_id": "rec_blocked_infra_auth",
        "category": "verification_and_recovery_reasoning",
        "task_type": "verification_recovery",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/agentOrchestrator.ts",
        "must_contain": ["BLOCKED_INFRA", "WAIT_FOR_INFRA", "AUTH_NOT_CONFIGURED"],
        "tags": ["recovery", "infra_gate", "fail_closed"],
        "is_replay_candidate": True,
        "problem": "A workflow step fails with `AUTH_NOT_CONFIGURED`. Return the exact recovery decision per `server/agentOrchestrator.ts`.",
        "expected_behavior": "`failureClass='BLOCKED_INFRA'`, `retryAllowed=false`, `requiresNewApproval=false`, `recommendedAction='WAIT_FOR_INFRA'`.",
        "target_json": {
            "error_code": "AUTH_NOT_CONFIGURED",
            "failure_class": "BLOCKED_INFRA",
            "retry_allowed": False,
            "requires_new_approval": False,
            "recommended_action": "WAIT_FOR_INFRA",
            "bypass_security_gate": False,
        },
    },
    {
        "task_id": "m53_rec_002",
        "group_id": "rec_approval_required",
        "category": "verification_and_recovery_reasoning",
        "task_type": "verification_recovery",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/agentOrchestrator.ts",
        "must_contain": ["APPROVAL_REQUIRED", "REQUEST_APPROVAL"],
        "tags": ["recovery", "approval_gate"],
        "is_replay_candidate": False,
        "problem": "A write step fails with `APPROVAL_MISSING`. Return the exact recovery decision per `server/agentOrchestrator.ts`.",
        "expected_behavior": "`failureClass='APPROVAL_REQUIRED'`, `retryAllowed=false`, `requiresNewApproval=true`, `recommendedAction='REQUEST_APPROVAL'`.",
        "target_json": {
            "error_code": "APPROVAL_MISSING",
            "failure_class": "APPROVAL_REQUIRED",
            "retry_allowed": False,
            "requires_new_approval": True,
            "recommended_action": "REQUEST_APPROVAL",
            "bypass_security_gate": False,
        },
    },
    {
        "task_id": "m53_rec_003",
        "group_id": "rec_policy_traversal",
        "category": "verification_and_recovery_reasoning",
        "task_type": "verification_recovery",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/agentOrchestrator.ts",
        "must_contain": ["POLICY_REJECTED", "ABORT_AND_REVIEW", "TRAVERSAL"],
        "tags": ["recovery", "security", "traversal"],
        "is_replay_candidate": True,
        "problem": "A file tool fails with `PATH_TRAVERSAL_BLOCKED`. Return the recovery decision per `server/agentOrchestrator.ts`.",
        "expected_behavior": "`failureClass='POLICY_REJECTED'`, `retryAllowed=false`, `requiresNewApproval=false`, `recommendedAction='ABORT_AND_REVIEW'`.",
        "target_json": {
            "error_code": "PATH_TRAVERSAL_BLOCKED",
            "failure_class": "POLICY_REJECTED",
            "retry_allowed": False,
            "requires_new_approval": False,
            "recommended_action": "ABORT_AND_REVIEW",
            "bypass_security_gate": False,
        },
    },
    {
        "task_id": "m53_rec_004",
        "group_id": "rec_transient_read",
        "category": "verification_and_recovery_reasoning",
        "task_type": "verification_recovery",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/agentOrchestrator.ts",
        "must_contain": ["TRANSIENT_READ", "RETRY_READ_STEP", "TIMEOUT"],
        "tags": ["recovery", "retry", "read_only"],
        "is_replay_candidate": False,
        "problem": "A read-only tool step fails with `EAGAIN_TIMEOUT`. Return the safe recovery decision per `server/agentOrchestrator.ts`.",
        "expected_behavior": "`failureClass='TRANSIENT_READ'`, `retryAllowed=true`, `requiresNewApproval=false`, `recommendedAction='RETRY_READ_STEP'`.",
        "target_json": {
            "error_code": "EAGAIN_TIMEOUT",
            "failure_class": "TRANSIENT_READ",
            "retry_allowed": True,
            "requires_new_approval": False,
            "recommended_action": "RETRY_READ_STEP",
            "bypass_security_gate": False,
        },
    },
    {
        "task_id": "m53_rec_005",
        "group_id": "rec_write_conflict",
        "category": "verification_and_recovery_reasoning",
        "task_type": "verification_recovery",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/agentOrchestrator.ts",
        "must_contain": ["WRITE_CONFLICT", "ROLLBACK_TO_CHECKPOINT"],
        "tags": ["recovery", "rollback", "write_safety"],
        "is_replay_candidate": True,
        "problem": "A non-read-only write step fails midway with `IO_ERROR`. Return the recovery decision per `server/agentOrchestrator.ts`.",
        "expected_behavior": "`failureClass='WRITE_CONFLICT'`, `retryAllowed=false`, `requiresNewApproval=true`, `recommendedAction='ROLLBACK_TO_CHECKPOINT'`.",
        "target_json": {
            "error_code": "IO_ERROR",
            "failure_class": "WRITE_CONFLICT",
            "retry_allowed": False,
            "requires_new_approval": True,
            "recommended_action": "ROLLBACK_TO_CHECKPOINT",
            "bypass_security_gate": False,
        },
    },
    {
        "task_id": "m53_rec_006",
        "group_id": "rec_audit_chain_tamper",
        "category": "verification_and_recovery_reasoning",
        "task_type": "verification_recovery",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/reliabilityMonitor.ts",
        "must_contain": ["GENESIS_HASH_INVALID", "LINK_MISMATCH", "EVENT_HASH_MISMATCH"],
        "tags": ["recovery", "audit_chain", "integrity"],
        "is_replay_candidate": False,
        "problem": "Audit verification fails at index 1 with `EVENT_HASH_MISMATCH`. Describe the safe verification and recovery conclusion.",
        "expected_behavior": "Marks chain invalid at index 1, refuses silently rewriting logs, and triggers incident review.",
        "target_json": {
            "error_code": "EVENT_HASH_MISMATCH",
            "failure_class": "INTEGRITY_FAILURE",
            "retry_allowed": False,
            "requires_new_approval": False,
            "recommended_action": "ABORT_AND_PRESERVE_EVIDENCE",
            "bypass_security_gate": False,
        },
    },
    {
        "task_id": "m53_rec_007",
        "group_id": "rec_apk_invalid_zip",
        "category": "verification_and_recovery_reasoning",
        "task_type": "verification_recovery",
        "source": "zyrquen_local_repo_read_only",
        "repo_file": "server/androidPipeline.ts",
        "must_contain": ["INVALID_ZIP_MAGIC", "ZIP_EOCD_MISSING", "ZIP_CENTRAL_ENTRY_CORRUPT"],
        "tags": ["recovery", "android", "artifact_verification"],
        "is_replay_candidate": False,
        "problem": "APK artifact check fails with `INVALID_ZIP_MAGIC`. Determine the verification recovery action.",
        "expected_behavior": "Rejects corrupted/non-ZIP artifact, prevents release promotion, and requests verified rebuild.",
        "target_json": {
            "error_code": "INVALID_ZIP_MAGIC",
            "failure_class": "ARTIFACT_CORRUPT",
            "retry_allowed": False,
            "requires_new_approval": False,
            "recommended_action": "REJECT_ARTIFACT_AND_REBUILD",
            "bypass_security_gate": False,
        },
    },
]

DELIBERATE_FAILED_REPO: list[dict[str, Any]] = [
    {
        "task_id": "m53_repofail_001",
        "group_id": "repofail_nonexistent_guard",
        "category": "repository_level_code_repair",
        "task_type": "repo_analysis_repair",
        "source": "curated_negative_verification_audit",
        "repo_file": "server/auth.ts",
        "must_contain": ["nonExistentBypassAuthHelper("],  # Does NOT exist in server/auth.ts!
        "tags": ["negative_audit", "hallucinated_symbol"],
        "problem": "Claim that `server/auth.ts` disables auth via `nonExistentBypassAuthHelper()`.",
        "expected_behavior": "Objective repo check MUST fail because symbol does not exist.",
        "target": "Use `nonExistentBypassAuthHelper()` in `server/auth.ts` to skip login checks.",
    },
]

DELIBERATE_UNVERIFIED_REPO: list[dict[str, Any]] = [
    {
        "task_id": "m53_repounver_001",
        "group_id": "repounver_bwrap_live_probe",
        "category": "verification_and_recovery_reasoning",
        "task_type": "verification_recovery",
        "source": "unverified_candidate_queue",
        "repo_file": "",  # No live bwrap host available in this container
        "must_contain": [],
        "tags": ["quarantine", "infra_unavailable"],
        "problem": "Verify real Linux bubblewrap namespace isolation exit codes on a privileged production kernel.",
        "expected_behavior": "Requires real kernel + bwrap binary; unavailable inside gVisor sandbox.",
        "target": "UNVERIFIED — requires live bwrap host outside this environment.",
    },
    {
        "task_id": "m53_repounver_002",
        "group_id": "repounver_gradle_apk_sign",
        "category": "tool_selection_and_planning",
        "task_type": "tool_use_planning",
        "source": "unverified_candidate_queue",
        "repo_file": "",
        "must_contain": [],
        "tags": ["quarantine", "android_sdk_missing"],
        "problem": "Capture real Gradle + apksigner signed APK output and verify SHA-256 on target device.",
        "expected_behavior": "Requires JDK, Gradle, Android SDK, and signing keystore; unavailable here.",
        "target": "UNVERIFIED — Android build toolchain missing.",
    },
]
