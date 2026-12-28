# ZYRQUEN Agent Platform

ZYRQUEN is an AI agent platform for building software, managing projects,
analyzing code, and executing approved work. It is not only a chatbot.

## Layers

1. Control Panel: web UI for projects, terminal status, settings, diffs,
   approvals, and evidence.
2. Agent Core: planner, tool registry, task state, patch proposal, test
   selection, and result reporting.
3. Workspace: projects, files, activities, resources, and preferences stored
   per authenticated owner.
4. Execution Sandbox: isolated worker with CPU, memory, time, filesystem,
   and network limits.
5. Model Runtime: native model inference and training evaluation with
   checkpoint identity and measured capability evidence.

## Execution gates

Agent execution stays disabled until all gates pass with real evidence:

- AUTH: OIDC login with PKCE and server-side token verification.
- PERSISTENCE: live PostgreSQL CRUD with owner isolation.
- ISOLATED_WORKER: code runs outside the web server process.
- RESOURCE_LIMITS: enforced time, CPU, memory, filesystem, and network caps.
- APPROVAL: human approval and audit log for consequential actions.

## Capability honesty

UI, contracts, parsers, and tests are not agent capability. A capability is
declared only after an end-to-end run produces verifiable evidence: input,
plan, tool calls, diff, test output, approval record, and final artifact.

## Target workflow

User states a goal. ZYRQUEN analyzes the workspace, plans, creates or edits
files, runs tests in the sandbox, shows the diff, requests approval, and
delivers a working project with evidence.
