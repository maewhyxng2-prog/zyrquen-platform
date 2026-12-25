# Terminal UI and Sandbox Preview/Apply Evidence

Date: 2026-12-25
Repository: `maewhyxng2-prog/zyrquen-platform`
Branch: `feat/chat-first-terminal-agent-ui-20261225`

## UI-only scope

Changes are confined to the Terminal presentation layer and its UI tests. No backend handlers, API routes, Worker, model/checkpoint, training, approval policy, or permission policy were modified.

The Terminal exposes the existing read-only Development capabilities:
- `development.symbol_search`
- `development.contract_validate`
- `development.dependency_inventory`
- `development.dependency_compatibility`
- `development.test_discovery`
- `development.config_audit`
- `development.diff_inspect`
- `development.migration_analyzer`
- `development.error_diagnosis`
- `development.frontend_a11y_audit`

## Sandbox preview and apply flow

The UI now exposes three existing sandbox capabilities:
- `development.code_patch_apply`: JSON file edits -> dry-run syntax validation and unified diff -> explicit Apply.
- `development.project_scaffold`: choose module name/template/overwrite policy -> dry-run preview -> explicit Apply.
- `development.refactor_engine`: choose Python file and old/new symbol -> AST dry-run and diff -> explicit Apply.

Apply is only offered when the backend response confirms `dry_run=true` and either `applied=false` or `created=false`. Apply reuses the exact preview input and changes only `dry_run` to false. Pending Apply is invalidated when the workspace, action, or relevant edit inputs change, or when output is cleared.

The real Build/Lint/Test runner has no dry-run mode in its existing input contract. The UI therefore shows a separate explicit confirmation before running it; it is not represented as a dry-run.

The existing direct sandbox file-write action remains behind its prior confirmation and was not changed to claim dry-run support, because its backend handler does not implement a dry-run parameter.

## Files read back from GitHub

- `src/components/TerminalWorkbench.tsx`
  - Previous Git blob SHA: `26d30d37a310f8e7a54851ca6c2c7079fe6842f4`\n  - Latest apply-verification guard is in commit `f84a23c6acff533d8afc2c2abd8fcc11440a21c5`.
- `src/test/terminal_workbench.test.tsx`
  - Previous Git blob SHA: `cf1241455f5f56b8ba86b4bd131f6bb5ca91b978`\n  - Latest regression coverage commit: `841ddc987dd5fc9373d6fbb94e9f59422ff6e9ee`.
  - Added tests for preview-before-apply, refusing Apply without backend dry-run confirmation, and explicit Build confirmation.
- This evidence document was updated after source changes and read back.

## Verification status

- Source readback from the target branch: PASS
- Capability IDs and request shapes checked against the existing backend registration/handlers: PASS (source inspection)
- UI tests authored: YES
- Vitest / TypeScript / ESLint / production build executed in this session: NO
- GitHub Actions run for this feature branch commit: NOT FOUND

Runtime and UI test status therefore remains **UNVERIFIED**, not PASS.

## Boundary

No backend source changes, push to `main`, merge, pull request, or deployment was performed.

## Apply result verification hardening

A follow-up UI-only guard was added after source review found that a successful HTTP/API envelope could still report `applied=false` (or omit the mutation confirmation) while the UI displayed a normal completed result.

- For Patch and Refactor Apply, the UI now requires backend output `applied === true`.
- For Scaffold Apply, the UI now requires backend output `created === true`.
- If the API envelope is successful but the mutation flag is not confirmed, the UI records `APPLY_UNVERIFIED`, marks the operation as not verified, and tells the operator to inspect the workspace before retrying. It does not claim success.
- Added a regression test for an Apply response with `applied=false`.

Latest source/test changes:
- `src/components/TerminalWorkbench.tsx`: commit `f84a23c6acff533d8afc2c2abd8fcc11440a21c5`
- `src/test/terminal_workbench.test.tsx`: commit `f4f2d5658603ef052cc67deafad2dcada5045a79`

The regression test is authored but has not been executed in this session. Vitest / TypeScript / ESLint / production build remain **UNVERIFIED**. This guard is UI-only; no backend source, API contract, Sandbox implementation, or permission policy was changed.

## Chat command and approval routing regression coverage

Added UI-layer regression cases for:
- Engineering command intent phrases routed to Tool Center.
- Ordinary conversational messages not classified as engineering commands.
- Exact approval/rejection phrases recognized as decisions.
- Embedded approval wording (for example, "ช่วยอนุมัติคำขอ") not treated as a standalone authorization.
- Command reports keeping already-executed steps distinct from pending approval invocations.

Test source updated in `src/test/terminal_workbench.test.tsx`; commit:
`841ddc987dd5fc9373d6fbb94e9f59422ff6e9ee`.

These tests are authored only. They have not been executed in this session; Vitest, TypeScript, ESLint, and production build remain **UNVERIFIED**.

## CI trigger repair

Source inspection found the dedicated Terminal Agent CI workflow still targeted the retired branch `feat/android-terminal-workbench-20261224`, so pushes to the active feature branch could not trigger it. The workflow was updated to target `feat/chat-first-terminal-agent-ui-20261225` for push and pull_request events and to use Node.js 24.12.0, matching the repository's `.nvmrc` and package engine requirement.

Workflow change commit: `b0966ac3dad942de7626ff449c23052fef211e88`.

This changes CI workflow configuration only; no application backend/runtime code or security policy changed. A run is not yet confirmed and test/build outcomes remain **UNVERIFIED** until GitHub Actions reports them.


## First CI execution and strict typecheck repair

GitHub Actions run `51760465218` executed on commit `cff002ae2aba4780807f3e60b2186d752b39a46e`. Checkout, Node setup, and `npm ci` succeeded. TypeScript then reported five strict-null/type errors:
- Three nullable `user` role accesses in the Chat command approval/report UI.
- One optional `skipped_candidates` length access in the Engineering execution card.
- One chat-command test fixture missing required `invocation_id`.

UI/test-only fixes were committed on the feature branch. Dependency install also reported that the resolved jsdom toolchain requires Node 24.15.0 or newer in the Node 24 line; `.nvmrc` and the dedicated CI workflow are being aligned to 24.15.0. The failed run did not execute Lint, Unit tests, or Production build. A fresh CI run is required before any PASS claim.


## CI run 51760735522 — executed results

- Node.js 24.15.0 setup and `npm ci`: PASS.
- TypeScript typecheck: PASS after the strict-null/optional-field/test-fixture fixes.
- ESLint/typecheck lint job: PASS.
- Unit tests: FAIL — 4 failing tests, 142 passing (25 files, 146 tests).
  - Two failures were stale UI assertions and one command-report text assertion; these UI/test assertions were corrected in the next feature-branch commits.
  - One full-stack `intelligence_workflow_e2e.test.ts` failed because the existing Intelligence Workflow backend returned run status `FAIL` where the test requires `PASS`. This is an observed backend behavior and is not modified under the current UI-only scope.
- Production build: SKIPPED by the original fail-fast workflow after unit-test failure. The workflow is being adjusted to run the production build even when tests fail, while preserving the failed job result.

## CI rerun 51761051799 — regression recheck

- Typecheck: PASS.
- Lint: PASS.
- Unit tests: FAIL — 2 failing tests, 144 passing (25 files, 146 tests).
  - The chat-command report assertion, Sandbox Build confirmation assertion, and Terminal Apply response regression now pass.
  - Remaining failures: HomeView test was still using a stale accessible label (corrected to the current `Chat Tool Orchestration Status` label); the same backend Intelligence Workflow E2E remains `FAIL` at `src/test/intelligence_workflow_e2e.test.ts:97`.
- Production build was skipped in this run because the workflow was still fail-fast. The next workflow revision uses `if: always()` on the build step so build evidence can be collected independently.


## CI run 51761334613 — latest verified status

Commit: `366f4fa7fe10091944723dcc33bb1a29b905e8fc`.
- Node.js 24.15.0 + locked dependency install: PASS.
- Typecheck: PASS.
- Lint: PASS.
- Unit tests: FAIL — 1 failed, 145 passed (25 files / 146 tests). The only remaining failure is the full-stack Intelligence Workflow E2E at `src/test/intelligence_workflow_e2e.test.ts:97`, where the backend returned `run.status=FAIL` instead of the expected `PASS`.
- Production build: PASS (Vite production build completed in 3.24s). Build warnings remain for a >500 kB JS chunk and an ineffective dynamic import; no build error occurred.

The production build now runs even when unit tests fail. A diagnostic-only assertion message was added to expose the verification/cycle/source-attribution payload on the next E2E failure. No backend runtime or approval policy changes were made.


## CI run 51761612755 — diagnostic root cause

Commit under test: `2b09cf77585f3c82856412d9e789f6977a843610`.
- Typecheck: PASS.
- Lint: PASS.
- Unit tests: FAIL — 1 failed, 145 passed (25 files / 146 tests).
- Production build: PASS.

The diagnostic assertion exposed the exact remaining backend verification failure:
- Evidence integrity: FAIL, 12 of 13 evidence items verified.
- Mismatched item: `Multi-Step Plan & Root Cause Analysis`.
- Blocker: `evidence_integrity: FAIL`.
- Workflow VERIFY stage correctly reports FAIL; the run must not be labeled PASS.
- Syntax, AST policy, Python type annotation coverage (51/51), isolated unit probe, integration contract (3/3), regression baseline, and runtime checks all reported PASS in the same run.

This is an evidence SHA-256 consistency defect in the existing Intelligence Workflow backend. It is outside the current UI-only change authorization and remains intentionally unmodified. The test assertion now prints the verification payload so the exact failing evidence is visible instead of only showing a generic status mismatch.


## Conversation-scoped pending approval recovery

The volatile single-list approval reference was replaced with per-conversation `sessionStorage` persistence:
- Pending invocation IDs are stored under a conversation-specific key and survive same-tab page reloads.
- Approvals in one conversation cannot consume another conversation's pending invocation list.
- Multiple pending invocations in the same conversation are retained and de-duplicated.
- Empty or malformed storage fails closed; a standalone approve/reject phrase with no linked pending invocation is reported as unlinked and is not sent to the normal chat model or approval endpoint.
- Backend Admin role checks and the existing decision endpoint remain authoritative. Storage contains invocation references only, not credentials or approval secrets.

Added helper tests for same-tab recovery, conversation isolation, clearing completed requests, malformed data, and invalid entries.

## CI run 51761960122 — approval recovery regression

Commit under test: `47edfc61e0fb228c3dfc349204806824c8f02b61`.
- Typecheck: PASS.
- Lint: PASS.
- Unit tests: FAIL — 1 failed, 148 passed (25 files / 149 tests). All UI, command, and approval-recovery tests passed; the sole failure remains the backend Intelligence Workflow E2E evidence-integrity mismatch documented above.
- Production build: PASS.

No backend handler, approval policy, role policy, or API contract was changed.


## CI run 51762247011 — pending-approval persistence verification

Commit under test: `e2c8141d9c0ec128dda5e60d9997cd694f0f2d5d`.
- Typecheck: PASS.
- Lint: PASS.
- Unit tests: FAIL — 1 failed, 148 passed (25 files / 149 tests). The added conversation-scoped approval storage tests passed. The only failure remains the existing backend E2E assertion.
- Production build: PASS.
- Diagnostic confirms the same backend evidence-integrity blocker: 12/13 items verified; mismatch `Multi-Step Plan & Root Cause Analysis`; VERIFY stage `FAIL`; blocker `evidence_integrity: FAIL`.

The UI approval recovery work is therefore typechecked, linted, unit-tested, and build-verified; the overall CI remains red only because the backend E2E requires a verified evidence hash that the backend currently does not produce consistently.


## Branch scope audit against main

At the current audit, the feature branch is 73 commits ahead of `main` and the compare view lists 34 changed files. In addition to the UI/test/CI/evidence files touched in this UI-only work stream, the branch already contains pre-existing differences outside the current UI-only authorization, including `python_core/intelligence_workflow.py`, `python_core/tool_center/*`, `server.ts`, `python_core/db_bridge.py`, `src/types.ts`, package manifests, and other workflows/examples. These differences were not introduced or modified by the current UI-only changes. Because the branch as a whole is not a UI-only diff, it must not be merged or deployed under the current scope. No PR, merge, or deployment was created.


## Isolated UI-scope CI gate

Added a dedicated `ui-scope` GitHub Actions job while preserving the existing full-suite `verify` job unchanged. The new job runs locked dependency installation, TypeScript typecheck, lint, the three UI/command regression test files (`chat_command.test.ts`, `chat_first_ui.test.tsx`, `terminal_workbench.test.tsx`), and production build. This gives the authorized UI-only work an independently visible verification result without suppressing or weakening the full-suite backend E2E failure. The full suite remains required and its known evidence-integrity failure remains visible.

Workflow change commit: `c795bf207265985919e2896e31beb0efba9f7410`. UI-scope run result is pending at the time of this record; do not treat it as passed until Actions reports completion.


## Live verification evidence interval refresh

Added an opt-in interval control to the Evidence Center UI:
- Intervals: Off (default), 15 seconds, 30 seconds, 1 minute, or 5 minutes.
- Each refresh reads the existing Intelligence Workflow overview, Developer Dataset Registry, and Tool Registry endpoints.
- For the first 20 datasets returned by the live registry, it also calls the existing dataset verification endpoint to refresh the server-reported content/manifest SHA-256 and disk-verification result. If more than 20 datasets exist, the UI reports that the verification pass was capped rather than implying every dataset was checked.
- Polling pauses while the browser document is hidden, stops when the Evidence Center unmounts or the interval is set to Off, and prevents overlapping refresh cycles.
- A manual Refresh now action remains available. Partial/all-source errors are surfaced; a dataset whose verification request fails or is outside the per-cycle cap is explicitly marked `verified: false` / UNVERIFIED rather than retaining a stale PASS.
- This is read-only polling; it does not launch a workflow, change evidence files, claim a verification outcome, or modify backend/API/security behavior. The backend remains the authority for verification results.

Regression coverage added in `src/test/repository_repair_evidence_polling.test.tsx` and included in the isolated `ui-scope` CI test command. Tests are authored; execution status remains **PENDING CI** until the workflow reports completion.
