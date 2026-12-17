# ZYRQUEN Ω∞ — Workflow & Capability Gap Audit

- **Audit date:** 2026-12-18
- **Repository:** `maewhyxng2-prog/zyrquen-platform`
- **Audited baseline:** `0aae67c242069a521414635a9c45a9ca7f2199e1` (`main`)
- **Audit type:** Read-only source and CI configuration review
- **Changes in this audit:** Documentation only; no runtime code, dependencies, model weights, datasets, or checkpoints changed.
- **Runtime verification:** NOT RUN during this audit.

## Executive decision

Do not install LangGraph, OpenHands, or SWE-agent as a second agent controller yet. ZYRQUEN already contains a native repository-repair path, a Python dependency graph, patch verification, approval controls, and rollback behavior. Adding another controller now risks duplicate planning, execution, state, and approval paths.

The highest-value gaps are:

1. **OS-level execution isolation:** the current Python runner is restricted and resource-limited, but it is not a hostile-code security boundary.
2. **Multi-language repository understanding:** the current dependency graph parses Python with the built-in AST; it does not yet provide equivalent JavaScript/TypeScript syntax graphs.
3. **Workflow architecture reconciliation:** the repository has a real repair workflow and a partial workflow-core package, while several tests and documents refer to a Central Workflow Orchestrator module that is absent from the audited tree.
4. **Independent real-world evaluation:** add benchmark evaluation before claiming improved repair capability; keep benchmark results separate from model loss and deterministic tool success.

## 1. Existing capabilities verified in source

| Capability | Evidence in audited tree | Audit status |
|---|---|---|
| Python repository dependency graph | `python_core/repo_depgraph.py` | IMPLEMENTED — Python AST/import graph |
| Dependency graph used in repair paths | `python_core/intelligence_workflow.py` imports and calls `build_dependency_graph` in both isolated and repository repair paths; evidence is attached to workflow output | IMPLEMENTED |
| Dependency graph tests | `tests/test_repo_depgraph.py`, `tests/test_repo_depgraph_workflow_integration.py`, `tests/test_repo_depgraph_workflow_wiring.py` | PRESENT — execution not run in this audit |
| Multi-file repair and verification | `python_core/intelligence_workflow.py`, `python_core/tool_center/software_engineering.py`, `python_core/tests/test_repo_repair_workflow.py` | IMPLEMENTED IN SOURCE |
| Patch policy and test execution | `python_core/tool_center/sandbox.py`, `app_builder.py` | IMPLEMENTED — restricted Python execution |
| Snapshot, diff, rollback | `python_core/tool_center/app_builder.py`, `software_engineering.py` | IMPLEMENTED IN SOURCE |
| Tier-2 approval primitives | `apps/core/workflow/governance.py` | IMPLEMENTED |
| Workflow data contracts and SQLite store | `apps/core/workflow/models.py`, `store.py` | IMPLEMENTED |
| Central workflow orchestrator in `apps/core/workflow/` | No `orchestrator.py`, `registry.py`, `dag.py`, `recovery.py`, or handler modules exist in the audited tree | NOT PRESENT AT THAT PATH |
| Multi-language syntax/dependency graph | No Tree-sitter integration found in the audited paths | NOT PRESENT |
| Bubblewrap / OS namespace sandbox integration | No Bubblewrap invocation found in the audited source | NOT PRESENT |

### Important scope note

The dependency graph is not merely a proposal: `python_core/intelligence_workflow.py` imports `build_dependency_graph` and calls it in both repository-repair paths. `repo_depgraph.py` is Python-AST based, bounded by a default maximum of 500 files and 1,000,000 bytes per file. This is a Python dependency graph, not yet a complete multi-language semantic repository graph.

## 2. Execution isolation: correct security boundary

The current `python_core/tool_center/sandbox.py` runner uses several useful controls:

- Python isolated mode (`-I`).
- A fresh temporary working directory / temporary copy of workspace files.
- A reduced environment.
- Static AST policy checks before execution.
- Wall-clock timeouts and best-effort POSIX resource limits (CPU, address space, file size).

However, the inspected runner does **not** establish an OS-level boundary using user/mount/network namespaces, seccomp, Bubblewrap, nsjail, or a container runtime. AST restrictions are not a substitute for OS isolation against adversarial code. The current `sandbox_isolated` result field must therefore be read as the runner's existing application-level isolation indicator, not proof of a hardened host-security boundary.

### Recommended implementation

Add an optional Linux OS-sandbox backend only after its threat model and CI behavior are defined:

1. Evaluate Bubblewrap (`bwrap`) for user, mount, PID, IPC, UTS, and network namespace isolation.
2. Mount only the runtime libraries required by the selected interpreter; expose the workspace as the only writable project path.
3. Keep host secrets, repository credentials, Drive mounts, and model/checkpoint directories outside the sandbox namespace.
4. Apply CPU, memory, process-count, file-size, disk, and wall-clock limits.
5. Fail closed when hardened mode is explicitly required but unavailable; never silently downgrade to the current runner.
6. Add adversarial tests for filesystem escape, symlinks, network access, process spawning, resource exhaustion, and timeout cleanup.
7. Run the security suite in a Linux CI environment that actually supports the required namespaces. A mocked command-construction test alone is not runtime proof.

Do not make Bubblewrap a mandatory dependency for all platforms until Colab, local Linux, and CI compatibility are measured.

## 3. Repository understanding: next extension

Current `python_core/repo_depgraph.py` parses Python using the standard-library AST. Preserve it as the Python path and add a separate parser adapter for additional languages.

Recommended next step: evaluate Tree-sitter for JavaScript and TypeScript first, then define normalized graph nodes/edges for:

- files and modules;
- imports/exports;
- functions, classes, and symbols;
- call/reference relationships where reliably resolvable;
- parse errors, excluded files, and graph completeness.

Do not label unresolved references as resolved. A partial or truncated graph must remain explicitly incomplete and must not authorize a risky patch by itself.

## 4. Workflow architecture: reconcile before adding a framework

The audited tree has:

- A repair workflow in `python_core/intelligence_workflow.py`.
- Dependency graph integration in both repair paths.
- Approval and rollback behavior around repository changes.
- `apps/core/workflow/models.py`, `governance.py`, and `store.py`.

But `apps/core/workflow/__init__.py` exports only the governance and store surface. The audited tree does not contain `apps/core/workflow/orchestrator.py`, even though multiple tests and tools import `CentralWorkflowOrchestrator` from that package or module. The existing `tests/test_workflow_engine.py` therefore cannot be treated as proof of a currently runnable central engine without reconciling those imports and the missing module.

The current `.github/workflows/ci.yml` main CI job runs web checks and a limited Python verification command; it does not run the complete repository workflow-engine test collection. The latest inspected main CI run for the audited commit was run #277 and concluded `success`, but that does not prove every test file in the repository passes.

### Decision

- Do not add LangGraph as a parallel orchestrator.
- First decide whether the intended Central Workflow Engine is to be restored at `apps/core/workflow/orchestrator.py` or whether its stale tests and proposals should be retired/rebased onto the existing native repair workflow.
- Make that decision explicit, then add the selected test suite to CI.
- Keep one owner for workflow state, approvals, retries, cancellation, and audit evidence.

## 5. Evaluation and training sources

| Project | Recommended role | Not recommended role |
|---|---|---|
| SWE-bench Verified | External evaluation set for real repository issue repair | Not a training score or proof by itself |
| SWE-smith | Candidate task-generation source after provenance, deduplication, and leakage review | Do not ingest generated tasks blindly |
| Tree-sitter | Multi-language parsing adapter | Not a reasoning engine |
| Bubblewrap | Linux OS isolation backend | Not a model capability |
| LangGraph / OpenHands / SWE-agent | Study design patterns selectively | Do not install as a second controller or replace the native model |

Training remains separate from workflow/tool improvements. Do not update model weights because a tool integration was added. Any later training must use approved training-only examples, keep validation/unseen data isolated, and report end-to-end capability separately from training loss.

## 6. Implementation order

1. **Security boundary:** design and test an optional Bubblewrap backend with explicit fail-closed behavior.
2. **Multi-language graph:** add Tree-sitter adapters for JavaScript/TypeScript while preserving Python AST behavior.
3. **Workflow reconciliation:** resolve the missing Central Workflow Engine module vs. orphaned imports/tests.
4. **CI coverage:** run the selected Python repair, dependency-graph, sandbox, and workflow tests in CI.
5. **Real-world evaluation:** establish a reproducible SWE-bench Verified evaluation protocol and report resolved instances with patch/test evidence.
6. **Training:** only after evaluation identifies a model-specific weakness that tools and deterministic workflow cannot address.

## 7. Evidence limits

This audit is a source/configuration inspection at the stated commit. It does not claim that the listed code was executed, that Bubblewrap or Tree-sitter was installed, that a benchmark was run, or that the Native Model gained a capability. The only CI result referenced is the GitHub Actions run associated with the audited main commit; its scope is limited to the jobs defined in the current workflow file.
