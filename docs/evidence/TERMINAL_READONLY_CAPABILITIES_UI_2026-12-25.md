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
  - Git blob SHA: `26d30d37a310f8e7a54851ca6c2c7079fe6842f4`
- `src/test/terminal_workbench.test.tsx`
  - Git blob SHA: `cf1241455f5f56b8ba86b4bd131f6bb5ca91b978`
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
