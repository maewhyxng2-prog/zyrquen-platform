# 09 — Security, Tier-2 HMAC Authorization & Network Isolation

- **Document ID:** `ZYRQUEN-CT-09`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Extends:** `apps/core/workflow/governance.py`, `apps/api/security.py`, `apps/api/operations.py`, `infra/cloudflare/api-gateway/src/index.mjs`
- **Depends On:** `01_SYSTEM_REQUIREMENTS.md`, `02_TRAINING_PLAN_SCHEMA.md`, `04_WORKER_PROTOCOL.md`

---

## 1. Identity, Authentication & RBAC

| Actor | Auth Mechanism | Allowed Scope |
|---|---|---|
| **Standard Authenticated User** | JWT HS256 (30 min TTL, `jti` checked against `RevokedToken`) | Read-only status (`GET /v1/datasets/status`, `GET /v1/models/registry`, Native Inference) |
| **Training Admin (`admin` + `ZYRQUEN_TRAINING_ADMIN_EMAILS`)** | JWT HS256 + Admin RBAC + Training Allowlist | Trigger training plans, issue Tier-2 approval decisions, send `PAUSE/RESUME/STOP/CKPT_NOW`, approve/reject model promotions & rollbacks |
| **Cloud GPU Worker** | Scoped HMAC-Signed Worker Token (`worker_id`, `lease_id`, `exp`) over TLS 1.3 | Outbound-only calls to `/v1/workers/*`, `/v1/training/jobs/{job_id}/telemetry|logs|checkpoints|complete` |
| **Cloudflare Gateway (`api-gateway`)** | Public HTTPS Edge → Origin TLS (`ZYRQUEN_API_ORIGIN`) | Reverse proxy to Control Plane only; zero access to GPU provider keys, DB credentials, or model weights |

---

## 2. Tier-2 Single-Use HMAC-SHA256 Approval Gate

Reusing and hardening `apps/core/workflow/governance.py::WorkflowGovernance`:
1. **Fail-Closed Startup Secret:** `ZYRQUEN_APPROVAL_SECRET` (`>= 32` characters) MUST be configured in Control Plane environment. Missing or weak secret blocks all Tier-2 operations (`503 Service Unavailable`). Never expose the secret in API responses or logs.
2. **Scope Binding:** Every Tier-2 signature binds cryptographically to:
   `HMAC_SHA256(key=ZYRQUEN_APPROVAL_SECRET, msg="{approval_id}|{job_or_run_id}|{step_key}|{action_type}|{scope}|{expires_at_iso}")`
   where for Cloud Training, `scope` MUST include `plan_sha256` and `max_budget_usd`.
3. **Single-Use Atomic Consumption:** Inside the DB transaction launching `PROVISIONING`, `START_TRAINING`, `PROMOTE`, or `ROLLBACK`:
   - Verify `status == 'approved'`, `expires_at > NOW()`, `consumed_at IS NULL`, and recompute HMAC signature match (`hmac.compare_digest`).
   - Atomically set `status = 'consumed'`, `consumed_at = NOW()`. Any replay attempt fails with `403 ApprovalViolationError`.
4. **Zero Self-Approval Flags:** CLI or API flags attempting automatic/self-asserted admin approval remain permanently banned.

---

## 3. Network Boundary & Tunnel Architecture

- **Cloudflare = Control Plane Edge Only:**
  - `infra/cloudflare/api-gateway/src/index.mjs` proxies HTTPS traffic exclusively to the FastAPI Control Plane origin (`ZYRQUEN_API_ORIGIN`).
  - No training computation, no long-lived GPU sockets, and no raw storage buckets are exposed through Cloudflare Worker code.
- **GPU Worker = Outbound-Only Tunnel:**
  - GPU Workers establish outbound TLS 1.3 connections to Control Plane.
  - GPU Workers never listen on public TCP ports (`0.0.0.0`) and never accept inbound direct requests from mobile clients.
  - Egress policy on GPU Worker allows **only** Control Plane API + designated Artifact Storage endpoint; outbound connections to `api.openai.com`, `api.anthropic.com`, `generativelanguage.googleapis.com`, `huggingface.co`, or unknown external domains are blocked at both firewall/egress and Python AST policy layers.

---

## 4. Audit Logging & Secret Redaction

- All authentication events, Tier-2 approval requests/decisions/consumptions, worker registrations, lease expirations, fencing rejections, resource limit stops, and model promotions append to `workflow_audit_logs` (protected by SQLite/PostgreSQL append-only immutability triggers).
- All log lines and error messages pass `apps/api/operations.py::redact_sensitive_text` before persistence or streaming to Mobile/Web clients.
- `torch.load(..., weights_only=True)` is mandatory everywhere (`allow_unsafe_pickle` permanently forbidden).
