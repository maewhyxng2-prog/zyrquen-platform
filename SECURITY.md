# Security Policy (ZYRQUEN Ω∞)

เอกสารนี้อธิบายนโยบายด้านความปลอดภัย ขอบเขตการควบคุมที่มีอยู่จริงในโค้ดปัจจุบัน และช่องทางแจ้งช่องโหว่ของแพลตฟอร์ม **ZYRQUEN Ω∞**

---

## Supported Versions & Runtime Scope

การรายงานช่องโหว่ครอบคลุมสาขา **`main`** ของสถาปัตยกรรมหลักชุดเดียว (**One Active Runtime Path**) ที่ใช้งานอยู่ใน Repository ปัจจุบัน:

- **Web & API Gateway (`src/` + `server.ts`, port `3000`):** Vite + React SPA ให้บริการผ่าน Express พร้อมเชื่อมต่อกับ `python_core/worker.py` (`zyrquen_core.py`, `db_bridge.py`, `intelligence_workflow.py`, `repo_repair.py`, `python_core/tool_center/`, `python_core/restoreproof_backend/`).
- **Governance, Native Data & Audit Modules (`apps/`):** คงเหลือโมดูล `apps/core/workflow/` (`governance.py`, `models.py`, `store.py`), `apps/core/native/` (`dataset.py`, `dataset_v11.py`) และ `apps/api/routers/admin.py` สำหรับ Tier-2 HMAC Governance Core และ unit tests (เส้นทาง FastAPI `apps/api/main.py` และ Next.js `apps/web/` ถูกถอดออกและไม่มีอยู่ใน Repository ปัจจุบัน).
- **Pre-release branches / historical tags:** ไม่อยู่ในขอบเขตการรองรับ เว้นแต่ผู้ดูแลระบบจะระบุไว้โดยเฉพาะ

---

## Implemented Security Controls (Code-Verified)

รายการด้านล่างอ้างอิงจากโค้ดที่ทำงานอยู่จริงใน Workspace ปัจจุบัน:

### 1. Fail-Closed Backend Boundary
- `server.ts` ไม่มี Node.js in-memory fallback (`ZYRQUEN_NODE_FALLBACK=1` หรือเมื่อ Python Native Core worker ไม่พร้อม จะปฏิเสธแบบ Fail-Closed ด้วย `HTTP 503` และรหัส `PYTHON_BACKEND_UNAVAILABLE`).

### 2. Authentication, Sessions & CSRF Protection (`server.ts`, `db_bridge.py`)
- **Password Hashing:** ใช้ Node.js `crypto.scryptSync` ร่วมกับ random salt ขนาด 16 bytes ต่อบัญชี และเปรียบเทียบด้วย `crypto.timingSafeEqual`.
- **Session Tokens:** ลงนามด้วย `HMAC-SHA256` (`ZYRQUEN_SESSION_SECRET`; หากไม่ตั้งค่า จะสร้าง ephemeral CSPRNG secret ต่อรอบบูต) อายุ `24 ชั่วโมง` (`TOKEN_TTL_MS`) พร้อม `jti` สำหรับเพิกถอนโทเค็นใน SQLite (`auth_is_token_revoked` / `auth_revoke_token` บนตาราง `revoked_tokens`).
- **Cookies & CSRF:** คุกกี้ `zyrquen_session` ตั้งค่า `HttpOnly`, `Path=/`, และ `SameSite=None; Secure; Partitioned` (HTTPS) หรือ `SameSite=Lax` (HTTP); คำขอประเภท mutation (`POST`/`PUT`/`PATCH`/`DELETE`) ที่ยืนยันตัวตนผ่านคุกกี้โดยไม่มี Bearer header ต้องผ่านการตรวจ `X-Requested-With` หรือ `Origin` ตรงกับ `Host` (`x-forwarded-host` / `host`).
- **Bootstrap Admin Claim:** การตั้งผู้ดูแลคนแรก (`/api/auth/claim-admin`) รองรับการล็อกด้วย `ZYRQUEN_ADMIN_PASSCODE` ผ่าน `crypto.timingSafeEqual` และปิดรับทันทีหลังมีผู้ดูแลคนแรกแล้ว (`HTTP 409`).

### 3. OAuth 2.0 & Credential Encryption (`server.ts`)
- รองรับ Google และ GitHub OAuth 2.0 โดยใช้ **PKCE** (`code_challenge` แบบ `SHA-256`) ร่วมกับ OAuth `state` nonce ที่มีอายุ `10 นาที` และลงนามด้วย `HMAC-SHA256`.
- OAuth client secrets ที่บันทึกผ่าน Admin UI เข้ารหัสด้วย **AES-256-GCM** (`v1.<iv>.<tag>.<ciphertext>`) โดยคีย์มาจาก `ZYRQUEN_SESSION_SECRET` / `ZYRQUEN_APPROVAL_SECRET` หรือไฟล์ `.oauth_master_key` (`0600`) ใต้ `ZYRQUEN_DATA_DIR`.
- การ Override endpoint สำหรับการทดสอบ (`ZYRQUEN_*_AUTH_URL` / `TOKEN_URL` / `USER*_URL`) เปิดใช้เฉพาะเมื่อ `(NODE_ENV === 'test' || VITEST)` และตั้ง `ZYRQUEN_OAUTH_ALLOW_TEST_ENDPOINTS=1` เท่านั้น.

### 4. Tier-2 HMAC Approval Gate & Append-Only Audit (`apps/core/workflow/`, `intelligence_workflow.py`, `v2_resume_bridge.py`, `server.ts`)
- **Admin RBAC & Explicit Authorization:** การดำเนินการระดับ Tier-2 ทั้งการฝึก/โปรโมต Checkpoint (`/api/intelligence-workflow/learning/train`, `/promote`), การแก้ไข Repository ต้นฉบับ และการ Resume Step 10056 ต้องผ่านผู้ดูแลระบบ (`requireAdmin` / `role == "admin"`) และการยืนยันสิทธิ์ `TIER2_AUTHORIZATION_REQUIRED` เมื่อขาดการยืนยัน.
- **Step 10056 Resume Gate (`v2_resume_bridge.py`):** บังคับต้องตั้งค่า `ZYRQUEN_APPROVAL_SECRET` ความยาวอย่างน้อย `16` ตัวอักษร มิฉะนั้นปฏิเสธแบบ Fail-Closed ด้วย `TIER2_APPROVAL_SECRET_NOT_CONFIGURED`.
- **Repository Patch HMAC Ticket (`intelligence_workflow.py` + `apps/core/workflow/governance.py`):** ลงนาม `HMAC-SHA256` ผูกกับ `approval_id | run_id | step_key | action_type | scope | expires_at` และใช้ได้ครั้งเดียว (`consume_approval`); ใช้ `ZYRQUEN_APPROVAL_SECRET` (`>= 16` ตัวอักษร) เป็นหลัก หรือ fallback เป็นคีย์ CSPRNG ที่บันทึกแบบ `0600` ใน `DATA_DIR/.tier2_repo_approval_secret` หากไม่ได้ตั้งค่า env และตรวจสอบ `diff_sha256` รวมถึง base file `SHA-256` stale-check ก่อนเขียนไฟล์จริง (ปฏิเสธด้วย `TIER2_HMAC_APPROVAL_VIOLATION` เมื่อไม่ตรงหรือหมดอายุ/ถูกใช้แล้ว).
- **Append-Only Audit (`apps/core/workflow/store.py`):** ตาราง `workflow_audit_logs` ใน `workflow_governance.db` ป้องกันการแก้ไขหรือลบย้อนหลังด้วย SQLite triggers (`trg_wf_audit_no_update`, `trg_wf_audit_no_delete`).

### 5. Isolated Sandbox, Repository Containment & Server-Side Integrity (`repo_repair.py`, `tool_center/sandbox.py`, `tool_center/policy.py`, `intelligence_workflow.py`)
- **Path & Repository Confinement:** ปฏิเสธ path ว่าง, null byte, broken symlink, directory ระบบ (`/etc`, `/proc`, `/sys`, `/dev`, `/boot`, `/bin`, `/sbin`, `/usr`, `/root`, `/lib`, `/lib64`), การหลุดออกนอก root (`../`, `\`, symlink escape), และห้ามแก้ไข `.git`, `.github`, `node_modules`, `data`, `checkpoints`, `model_registry`, `datasets`, `__pycache__`, ไฟล์ `package-lock.json` / `bun.lock` (`PROTECTED_NAMES`) รวมถึงไฟล์ `.gz`, `.pt`, `.pth`, `.ckpt`, `.safetensors`, `.db`, `.sqlite`, `.sqlite3`, `.pem`, `.key`.
- **Isolated Workspace & Auto-Rollback:** การวิเคราะห์และทดลองแพตช์รันใน Temporary Isolated Workspace เท่านั้น; ค่า `SHA-256` ของ Diff และ Regression Baseline Manifest คำนวณฝั่งเซิร์ฟเวอร์จากไบต์จริงโดย **ปฏิเสธ/ไม่เชื่อถือ hash จากฝั่ง client**; หากผลตรวจหรือ Regression Gate ไม่ผ่านหลังอนุมัติ ระบบจะ rollback กลับสภาพเดิมทันที และ **ไม่ commit หรือ push อัตโนมัติ**.
- **Python Sandbox (`python -I`):** รันโค้ดโดยตัด environment variables, จำกัดทรัพยากร OS (`RLIMIT_CPU`, `RLIMIT_FSIZE`, `RLIMIT_AS`), และตรวจ AST Policy (`tool_center/policy.py` และ `tool_center/sandbox.py`) ปฏิเสธโมดูล/คำสั่งอันตราย (`subprocess`, `os`, `socket`, `eval`, `exec`, `compile`, `open`, `__import__`, ฯลฯ) รวมถึงห้ามนำเข้า External AI SDKs (`openai`, `anthropic`, `google.genai`, `google.generativeai`, `groq`, `together`, `mistralai`, ฯลฯ) ซึ่งตรวจซ้ำใน CI workflow (`.github/workflows/ci.yml`).

### 6. Optional External Advisory & Deployment Edge Note
- **External Runtime Adapter:** ปิดเป็นค่าเริ่มต้น (`ZYRQUEN_ENABLE_EXTERNAL_RUNTIME` ไม่เปิดใช้งาน), อนุญาตเฉพาะ URL แบบ `https://`, ไม่ถูกเรียกอัตโนมัติ, ไม่ใช้เป็น fallback, และแยกออกจากการประเมิน/Ground Truth/Verified Learning.
- **Reverse Proxy / Production Edge:** ปัจจุบัน `server.ts` ใช้ `app.set('trust proxy', 1)` และยังไม่มี Express middleware สำหรับ Rate Limiting, CORS allowlist หรือ HTTP security headers (`Content-Security-Policy`, `X-Frame-Options` ฯลฯ) ในตัวแอปโดยตรง; การเปิดใช้งานบน Production จึงควรตั้งค่า TLS, Ingress Rate Limiting, CORS และ Security Headers ที่ระดับ Reverse Proxy / Cloud Run ร่วมกับการกำหนด `ZYRQUEN_SESSION_SECRET`, `ZYRQUEN_APPROVAL_SECRET` และ `ZYRQUEN_ADMIN_PASSCODE` ให้ครบถ้วน.

---

## Reporting a Vulnerability

Please report suspected vulnerabilities privately. Do not open a public GitHub issue for a vulnerability or disclose sensitive details before the issue has been addressed.

Use one of these channels:

1. Open a private vulnerability report through GitHub Security Advisories for this repository, if private vulnerability reporting is enabled.
2. If that channel is unavailable, contact the repository maintainers through the repository's GitHub profile and request a private reporting channel.

Include as much of the following information as is available:

- A description of the affected component and the expected and actual behavior.
- Reproduction steps or a minimal proof of concept.
- The commit, branch, or deployment affected.
- Relevant logs, configuration, or screenshots.
- Whether the report involves secret exposure, authentication, authorization, Tier-2 HMAC governance bypass, sandbox containment, repository path traversal, or evidence/manifest integrity.

Do not include credentials, API keys, `.oauth_master_key`, `.tier2_repo_approval_secret`, `ZYRQUEN_SESSION_SECRET`, `ZYRQUEN_APPROVAL_SECRET`, personal data, or unrelated sensitive information in a report.

## Response Process

Maintainers will acknowledge the report, validate it, and determine an appropriate severity and remediation plan. Timelines depend on impact and available evidence; no automatic security guarantee or service-level agreement is implied by this policy.

For confirmed vulnerabilities, maintainers may coordinate a private fix, create a security advisory, and publish an advisory and mitigation steps after the fix is available.

## Safe-Handling Expectations

When investigating a vulnerability:

- Use only the minimum data and access necessary to reproduce it.
- Do not modify production data or disrupt availability.
- Do not access accounts, systems, or secrets that do not belong to you.
- Do not test path traversal, sandbox escapes, injection, or authentication bypass against systems outside the repository's authorized environments.

## Known Project Boundaries

- Security controls described in ZYRQUEN documentation are not proof of independent security sign-off (`External Sign-off: PENDING`, `Production Release: NOT APPROVED`).
- Checkpoint artifacts (เช่น `resume_10056/CHECKPOINT_10056/v2_exp_from10026_step10056.json.gz`, SHA-256 `54b9ef82807272a996591a54f7fb71f22bab3ee9472237a11a1631591a54f7fb71f`, สถานะ `VERIFIED_FILES_ONLY_NOT_STARTED`) และสถานะการพัฒนาโมเดล (`V10-D BLOCKED`, `v11`/`v12` `BLUEPRINT ONLY — LOCKED`) ไม่ใช่ Production-Approved Model Weights.
- Do not report or treat the absence of trained model weights, an intentionally blocked runtime (`HTTP 503` Fail-Closed), unconfigured optional secrets (`ZYRQUEN_APPROVAL_SECRET`, `RESEND_API_KEY`, OAuth credentials), or a documented `NOT RUN` / `PENDING` / `BLOCKED` / `ABSENT` status as a vulnerability by itself.

