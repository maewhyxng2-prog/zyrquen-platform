# Terminal Read-Only Development Capability UI Evidence

Date: 2026-12-25
Repository: `maewhyxng2-prog/zyrquen-platform`
Branch: `feat/chat-first-terminal-agent-ui-20261225`

## Scope

UI-only integration in `src/components/TerminalWorkbench.tsx`. No backend handlers, API routes, worker, model, checkpoint, training, approval policy, or permission policy were modified.

The Terminal UI now exposes these existing read-only Development capabilities through the existing authenticated `POST /api/tool-center/execute` endpoint:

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

The existing Git status, architecture inspection, and sandbox file/build actions remain available. Read-only capabilities are labelled READ ONLY. Contract JSON is parsed before submission; symbol search requires a non-empty query; error diagnosis requires input text.

## Changed files and readback

- `src/components/TerminalWorkbench.tsx`
  - Git blob SHA: `41ba6dafe7854490638c048e1128ed66f7cf1a72`
  - Read back from the target branch after the update.
- `src/test/terminal_workbench.test.tsx`
  - Git blob SHA: `db997e616bb3156f86658b74ee900407bb776ad8`
  - Added UI tests for symbol search, empty-query blocking, contract validation, and error diagnosis.
  - Read back from the target branch after the update.

## Verification status

- Source readback: PASS
- Existing API route contract inspected: PASS (the UI continues to call the existing endpoint and request shape)
- UI tests authored: YES
- Vitest / TypeScript / ESLint / production build executed in this session: NO
- GitHub Actions run for this feature branch commit: NOT FOUND

The repository CI workflow currently triggers on pushes to `main` and pull requests; this feature-branch commit did not produce a matching CI run. Therefore runtime/UI test status remains **UNVERIFIED**, not PASS.

## Boundary

No merge to `main`, deployment, backend change, or policy change was performed.
