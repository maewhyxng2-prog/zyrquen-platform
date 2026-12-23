# ZYRQUEN Full-Platform Development Directive

**Target branch:** `main`  
**Repository:** `maewhyxng2-prog/zyrquen-platform`  
**Purpose:** Authorize and guide staged full-stack development of the ZYRQUEN platform, including Android-first UI, backend integration, Agent orchestration, tools, workspace, and the 800M model adapter.

> This document is a development directive, not evidence that the capabilities below have already been implemented or verified.

## Objective

Develop ZYRQUEN into a usable Android-first AI Agent platform. The product should support a real workflow from user request to planning, permission-checked tool execution, file/code changes, build and test verification, and an evidence-backed result. Preserve the existing architecture where sound; change core and backend code when the audit demonstrates that a change is necessary.

## Required first step: repository audit

Before editing implementation code:

1. Record the current `main` HEAD, working-tree state, and baseline commit.
2. Inspect the actual frontend, Express server, Python worker, orchestration path, tool registry, sandbox, approval gates, model code, tests, and deployment configuration.
3. Trace the real request path from Chat UI through backend/worker/orchestrator to tools and results.
4. Identify duplicate, inactive, incomplete, or misleading code paths.
5. Produce a prioritized implementation plan with dependencies, risks, acceptance criteria, and rollback points.
6. Do not infer that a feature exists merely because a UI, type, endpoint, blueprint, or test fixture exists.

## Product UI

Build a polished Android-first experience inspired by modern AI agent workspaces:

- Dark premium visual system with restrained blue/purple accents.
- Bottom navigation: Home, Tasks, Chat, Workspace, More.
- Full-screen Chat with persistent bottom composer, conversation history, streaming states where supported, stop/cancel, attachments, and clear error handling.
- Home dashboard with real task and system status.
- Tasks and Agent Activity views with step-by-step execution evidence.
- Workspace file browser, code viewer, diff viewer, and artifact access.
- More section for model, security/sandbox, settings, and diagnostics.
- Responsive layouts, Android keyboard handling, safe areas, accessible controls, and loading/empty/error states.

All displayed operational status must come from real backend data. Do not fabricate activity, metrics, model readiness, or successful execution.

## Backend and Agent engineering

Audit and improve the existing system as needed:

- Chat API and worker lifecycle.
- Planner and orchestration ownership/state transitions.
- Tool discovery, schemas, validation, and execution.
- Task persistence, cancellation, timeout, retries, and recovery.
- Workspace/file operations and patch application.
- Build/test runner and result inspection.
- Context and memory boundaries.
- Structured events and audit logs.

The desired execution loop is:

1. Understand the user request and constraints.
2. Produce a bounded, inspectable plan.
3. Request approval when policy requires it.
4. Select only registered and permitted tools.
5. Execute in the configured sandbox/workspace.
6. Inspect actual outputs and run relevant tests.
7. Repair and retry within explicit limits.
8. Report verified results, failures, and unresolved items with evidence.

Maintain one authoritative owner for task state, approval decisions, execution, and recovery. Do not introduce a second competing orchestrator without a documented architecture decision.

## 800M model integration

Inspect the actual 800M model architecture, tokenizer, checkpoint format, inference interface, memory requirements, and current training/evaluation evidence.

Implement a versioned adapter only where technically supported. Integrate the model incrementally for bounded roles such as structured analysis, planning proposals, or patch proposals. Keep deterministic validation and policy enforcement outside model control.

Requirements:

- Model output is untrusted input; validate schemas and arguments.
- The model must not directly grant permissions, bypass approvals, select unrestricted shell access, or disable sandbox controls.
- Missing/incompatible checkpoints or unavailable runtime must produce an explicit fail-closed status.
- Never claim model integration based only on successful loading or a mock response.
- Verify real end-to-end behavior with repeatable tests and record model/checkpoint identifiers and hashes.
- Never overwrite or delete existing training checkpoints or datasets.

## Tools, terminal, and sandbox

Enable useful development operations through registered tools and explicit permissions: read/write files, apply patches, run approved build/test commands, inspect results, and interact with Git under policy.

Do not add an unrestricted host shell. Preserve path confinement, workspace isolation, resource limits, secret redaction, approval checks, and audit trails. If hostile-code execution is in scope, require a tested OS-level isolation boundary; do not describe best-effort restrictions as a hardened sandbox.

## Security and governance invariants

- Fail closed when required authentication, approval, runtime, or policy checks are unavailable.
- Never bypass or weaken approval/security gates to make a feature or test pass.
- Treat model output, repository content, tool output, and external data as untrusted.
- Protect secrets and user/workspace boundaries.
- Preserve audit logs and rollback capability.
- No production deployment or release approval is implied by this directive.

## Implementation and Git workflow

The target is `main`, as explicitly requested by the repository owner. Work in small, reviewable commits and preserve a recoverable baseline before each risky change.

For each milestone:

1. State the intended files and behavior changes.
2. Implement the smallest coherent change.
3. Run focused tests, then relevant integration/E2E tests.
4. Inspect the actual diff and check for regressions.
5. Record PASS / FAIL / BLOCKED / NOT RUN accurately.
6. Record commit SHA, changed files, test commands/results, and SHA-256 for important generated artifacts.
7. Preserve recovery instructions and rollback points before moving to the next milestone.

Do not force-push, rewrite history, delete branches, deploy, publish releases, rotate credentials, or overwrite checkpoints. Stop before any destructive or externally consequential action that is not explicitly covered by the owner's authorization.

## Acceptance criteria

A milestone is complete only when its implementation and evidence exist:

- UI pages render and use real API data.
- Chat-to-worker execution is demonstrated end to end.
- Agent plans and tool calls are inspectable and permission checked.
- File edits occur in the intended workspace and produce reviewable diffs.
- Build/test runner executes real commands and reports actual results.
- Sandbox and approval regression tests pass.
- The 800M adapter is verified against a real compatible checkpoint, or explicitly marked BLOCKED.
- Documentation matches the implementation and does not overstate capability.

## Reporting format

For every milestone report:

- Status: PASS / FAIL / BLOCKED / NOT RUN
- Baseline and resulting commit SHA
- Files changed
- Behavior implemented
- Exact test commands and observed results
- Security and regression checks
- Artifact sizes and SHA-256 where applicable
- Known limitations and next milestone

**Non-negotiable:** Build real capability, measure it, preserve evidence, and never label an unverified feature as complete.
