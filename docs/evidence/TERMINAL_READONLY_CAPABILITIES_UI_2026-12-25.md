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
