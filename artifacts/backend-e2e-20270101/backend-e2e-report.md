# ZYRQUEN Backend E2E Report

Date: 2027-01-01
Evidence source: Operator-reported
Raw evidence received: false

## Gate summary

| Gate | Result |
|---|---|
| OIDC authentication | PASS_REPORTED |
| PostgreSQL persistence | PASS_REPORTED |
| Audit hash-chain verification | PASS_REPORTED |
| Workspace/Worker policy + resource limits | PASS_REPORTED |
| Worker isolation (bubblewrap namespaces/proc mount) | BLOCKED_REPORTED |

Summary: 4/5 gates PASS_REPORTED; 1/5 BLOCKED_REPORTED.

## Execution safety

- HTTP status: 409
- Code: EXECUTION_DISABLED
- approvalVerified: false
- executionAllowed: false

Execution remains disabled. No approval bypass is permitted.

## Limitations

Results above are operator-reported and have not been independently verified from raw logs.
Worker isolation remains blocked by host/container restrictions.
Training: NOT_RUN
Deployment: NOT_AUTHORIZED

## Termux ApprovalGate proof (2027-01-01)

Raw sanitized logs attached: prove-login.sanitized.txt,
gate-full-cycle.sanitized.txt, gate-negatives.sanitized.txt.

| Check | Result |
|---|---|
| OIDC login, admin role | PASS, /api/auth/me isAdmin:true, admin-check adminVerified:true |
| No token | PASS, 401 BEARER_TOKEN_REQUIRED |
| Workspace CRUD proof | PASS, WORKSPACE_PROOF_PASS |
| Session create | PASS, 201 ACTIVE |
| Execute without approval | PASS, 409 EXECUTION_DISABLED, approvalVerified:false, APPROVAL_NOT_FOUND |
| Preflight commandSha256 | PASS, 200 VALIDATED_SHAPE_ONLY |
| Admin approval | PASS, 201 APPROVED |
| Execute with approval | PASS, 409 EXECUTION_DISABLED, approvalVerified:true, executionAllowed:false |
| Execute repeat while blocked | PASS, approvalVerified:true, approval not consumed |
| Changed command after approval | PASS, approvalVerified:false |
| Changed workspace on execute | PASS, approvalVerified:false |
| Cross-workspace approval | PASS, 409 WORKSPACE_SCOPE_MISMATCH |
| Unknown-session approval | PASS, 409 SESSION_NOT_FOUND_OR_INACTIVE |
| Audit hash chain | PASS, valid:true, events:4 |
| Worker isolation | BLOCKED, backend none, namespaces not proven |
| Resource limits | BLOCKED_NOT_PROVEN, prlimit present, limits not proven |

DB counts after negatives: terminal_sessions=2, terminal_approvals=2,
terminal_audit=4, workspace_projects=0.
Audit head: 7dafff13f92b3f2f356650c1222425a6dbdec0d4098efe92a5555c1fcd47db9c

Execution remains disabled. No approval bypass is permitted.
Training: NOT_RUN
Deployment: NOT_AUTHORIZED
