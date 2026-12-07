# Configuration Reference

## Active runtime (`server.ts` + `python_core/worker.py`)

- `PORT`: พอร์ต HTTP ของ Express (ค่าเริ่มต้น `3000`, bind `0.0.0.0`)
- `NODE_ENV`: ตั้งเป็น `production` เมื่อเสิร์ฟ `dist/` ที่ build แล้ว
- `ZYRQUEN_ENV`: `unit_test`, `test`, `development`, หรือ `production`
- `APP_URL`: Public HTTPS origin ของบริการ (ใช้กับ OAuth callbacks และการสร้างลิงก์)
- `ZYRQUEN_DATA_DIR`: ไดเรกทอรีถาวรสำหรับ SQLite WAL, Audit logs, Sandbox workspaces และ RestoreProof artifacts
- `ZYRQUEN_WORKFLOW_DB_PATH`: พาธฐานข้อมูล SQLite ของ Workflow Engine (optional, ค่าเริ่มต้นอยู่ใต้ `ZYRQUEN_DATA_DIR`)
- `ZYRQUEN_SESSION_SECRET`: Secret ความยาว/เอนโทรปีสูงสำหรับลงนาม session tokens
- `ZYRQUEN_APPROVAL_SECRET`: Secret สำหรับตรวจลายเซ็น Tier-2 single-use HMAC governance tickets

## Fail-closed & native-only guardrails

- `ZYRQUEN_NODE_FALLBACK`: ต้องไม่ตั้งเป็น `1`/`true` (ระบบปฏิเสธ fallback ด้วย `HTTP 503 PYTHON_BACKEND_UNAVAILABLE`)
- `ZYRQUEN_ENABLE_EXTERNAL_RUNTIME`: ต้องคงเป็น `false`/unset ในโหมด Native-Only (`DISABLED_BY_DEFAULT`)
- `GEMINI_API_KEY`: ว่างไว้โดยค่าเริ่มต้น (ไม่มีการใช้ external model ควบคุมหลัก)

## Security & access control

- `ZYRQUEN_ADMIN_PASSCODE`: Passcode สำหรับ claim admin ครั้งแรก
- `ZYRQUEN_ADMIN_USER_IDS`: รายชื่อ user IDs ที่อนุญาตสิทธิ์ admin
- `ZYRQUEN_TRAINING_ADMIN_EMAILS`: allowlist อีเมล admin สำหรับจัดการ training gates
- `ZYRQUEN_CORS_ALLOW_ORIGINS`: exact origins คั่นด้วย comma (optional)
- `ZYRQUEN_TRUSTED_PROXY_IPS`: exact proxy IPs/CIDR (optional)

## Native model & dataset paths

- `ZYRQUEN_MODEL_PATH`
- `ZYRQUEN_TOKENIZER_PATH`
- `ZYRQUEN_DATASET_DIR` / `ZYRQUEN_DATASET_ROOT`
- `ZYRQUEN_TRAINING_ROOT`
- `ZYRQUEN_MODEL_REGISTRY_ROOT`

## Legacy / optional database guard keys

ตัวแปร `DATABASE_URL`, `POSTGRES_*`, `ZYRQUEN_*_DATABASE_*` และ `JWT_SECRET_KEY` ใน `.env.example` คงไว้เพื่อความเข้ากันได้ย้อนหลังกับชุดทดสอบ/โมดูลเก่าเท่านั้น (Active Runtime ใช้ SQLite WAL ใต้ `ZYRQUEN_DATA_DIR`)
