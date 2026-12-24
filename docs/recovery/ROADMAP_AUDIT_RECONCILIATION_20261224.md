# ZYRQUEN Roadmap Audit Reconciliation — 2026-12-24

## Scope and provenance

- Repository: `maewhyxng2-prog/zyrquen-platform`
- Audited baseline: `main` at `cff7298a0caa4834230ba91745d7305988667842`
- Working branch: `feat/roadmap-full-repair-20261224`
- Working revision at this report snapshot: `9edb2f28a93d058c10e6bcd6d50dd85e0c9b3807`
- This is a source and CI reconciliation, not a production runtime certification.

## Corrected architecture interpretation

### Workflow execution

The absence of `apps/core/workflow/orchestrator.py` is not sufficient evidence that the active platform has no orchestrator.

The active Tool Center execution path is implemented under `python_core/tool_center/`:
- `orchestrator.py` exports `select_tools_for_goal` and `execute_orchestrated_plan`.
- `registry.py` provides `ToolCenterRegistry` and `get_tool_center_registry`.
- `recovery.py` provides orchestration schema initialization, error classification, and recovery recommendations.
- `python_core/tool_center/__init__.py` exports these capabilities.

By contrast, `apps/core/workflow/` currently contains workflow data contracts, Tier-2 governance, and SQLite persistence. Its `__init__.py` explicitly says the former orchestrator/DAG/registry package was intentionally not restored.

**Decision:** do not recreate a second central orchestrator under `apps/core/workflow/`. Reconcile any remaining imports or tests against the active Python Tool Center contracts first.

## Security and sandbox findings

- `python_core/tool_center/sandbox.py` supports `restricted` and `hardened` modes.
- `python_core/tool_center/bubblewrap.py` builds the Linux Bubblewrap namespace command.
- Hardened mode checks Linux and Bubblewrap availability and refuses to fall back to restricted mode when unavailable.
- The status bridge currently reports `restricted` as the default mode; hardened mode is explicitly selectable. Do not describe every execution as OS-isolated.
- The CI hardened-sandbox job on this branch passed all 7 tests, including fail-closed behavior and namespace boundary checks.

**Decision:** preserve the existing fail-closed implementation. Do not replace it or claim that the platform globally defaults to OS-level isolation. Review each execution call site before changing defaults.

## Repository dependency graph

- `python_core/repo_depgraph.py` parses Python with the standard-library AST.
- No JavaScript/TypeScript parser adapter or Tree-sitter dependency is installed yet.
- A fail-closed interim safeguard now inventories `.js`, `.jsx`, `.ts`, `.tsx`, `.mjs`, `.cjs`, `.mts`, and `.cts` files and marks mixed-language graphs `complete=false`. The existing candidate preparation path consequently returns `FALLBACK_INCOMPLETE_GRAPH` rather than treating Python-only edges as a complete mixed-language graph.
- This safeguard is not JavaScript/TypeScript dependency extraction. Import/export parsing, relative and package module resolution, aliases, and cross-language edges remain outstanding.

**Next technical work:** add and validate a Tree-sitter JavaScript/TypeScript adapter while retaining the Python AST path. Keep unresolved references and unsupported syntax explicit; do not claim graph completeness until every in-scope source language is parsed or deliberately excluded with a documented policy.

## CI failures identified and corrected on the working branch

1. React lint violations from synchronous effect-state updates in:
   - `src/components/Model800MStatusCard.tsx`
   - `src/components/MoreMenuSheet.tsx`

   Loading state is now derived from request completion and token/health state. Menu reset is performed by explicit close actions.

2. `/api/tool-center` returned HTTP 500 because a local import of `get_tool_center_registry` inside `db_bridge.handle_action` shadowed the module-level import throughout the function. The redundant local import was removed; no authorization or execution policy was changed.

3. The workflow-logs E2E test depended on a regular user created by another test. It now registers an isolated fixture for its own run.

## CI evidence snapshot

On working revision `9edb2f28a93d058c10e6bcd6d50dd85e0c9b3807`:

- ZYRQUEN CI Summary: PASS.
- Web lint, TypeScript, and Vitest: PASS.
- Vitest: 23 files, 105 tests passed.
- API Tests workflow: PASS; its web E2E job passed 10/10 tests, production Vite build completed, and production-readiness smoke test completed.
- Linux Bubblewrap Isolation: PASS, 7/7 tests.
- Maintainer Policy / Native-Only: PASS.
- Security Audit: PASS, including dependency review, dependency vulnerability audit, Python static security check, and CodeQL checks.
- Python Native Core job: PASS.
- Python application pytest shards 0 and 3: PASS (66 and 91 tests respectively).
- Python application shards 1 and 2 were still running at the time of this report snapshot; no overall Python application result is claimed here.

The separate Repository Repair Regression workflow includes root-level dependency-graph tests, but it was not part of the completed CI set recorded above. Those tests must be run and verified before claiming the dependency-graph workstream is fully validated.

## Explicit non-goals and release status

- No model training or checkpoint changes were made.
- Frozen v7/v8 and locked v11/v12 were not changed.
- Approval policies and Tier-2 gates were not weakened or bypassed.
- `main` was not changed.
- No production deployment occurred.
- Production release remains NOT APPROVED pending the repository's required external sign-off, governance approval, and verified model artifacts.


## Legacy V10/V10-D workflow reconciliation

A deeper reference search found legacy scripts and root-level tests that still import removed modules such as:
- `apps.core.workflow.orchestrator.CentralWorkflowOrchestrator`
- `apps.core.workflow.resource_guard.WorkflowResourceGuard`
- `apps.core.workflow.autonomous_training_loop`
- `apps.core.workflow.param_budget`

Examples include `tools/train_nagi_v10.py`, `tools/close_v10d.py`, `tools/preflight_v10d.py`, `tests/test_v10d_cross_process_resume.py`, and `tests/test_workflow_param_budget.py`.

These files do not prove that the active Python Tool Center orchestrator is missing; they prove that a separate legacy V10 execution/test path is no longer reconciled with the current `apps/core/workflow/` package. The old path must not be restored as a second controller or used to start training without its own approved recovery plan and gates.

### Legacy approval helper disabled

`tools/training/approve_v10.py` previously embedded a development HMAC secret and attempted to approve a pending Tier-2 record directly from a local script. It has now been replaced with an explicit fail-closed stub:
- exits with code 3 and a `BLOCKED` message;
- contains no embedded approval secret;
- does not import an orchestrator or call `decide_approval`;
- creates no workflow database or approval side effect.

A regression test was added at `python_core/tests/test_legacy_v10_approval_helper.py`. Its CI result is pending on the latest branch head.

**Decision:** retain V10/V10-D execution as BLOCKED/UNVERIFIED until the legacy contracts are reconciled under a separate approved scope. Do not use this workstream to unlock V10-D or v11/v12 training.
