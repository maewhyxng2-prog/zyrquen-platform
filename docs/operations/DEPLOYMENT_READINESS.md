# Deployment Readiness Checklist

รายการนี้เป็น checklist ตรวจสอบก่อนเปิดใช้งานจริง **ไม่ใช่คำรับรองการอนุมัติ Production** (`Production Release: NOT APPROVED`)

> **Active Runtime Topology:** `Vite + React SPA (dist/) -> Express (server.ts, port 3000) -> Python 3.11 Native Worker (python_core/worker.py) -> SQLite WAL (ZYRQUEN_DATA_DIR)`
> *(Legacy `apps/web` Next.js, `apps/api` FastAPI, PostgreSQL/Alembic และ `/livez`/`/readyz` ถูกปลดระวางจากเส้นทาง Deploy หลักแล้ว)*

## Pre-deployment

- [ ] กำหนด `NODE_ENV=production` และ `ZYRQUEN_ENV=production`
- [ ] กำหนด `ZYRQUEN_SESSION_SECRET` และ `ZYRQUEN_APPROVAL_SECRET` จาก Secret Manager โดยไม่บันทึกลง source
- [ ] กำหนด `APP_URL` เป็น Public HTTPS origin และบังคับ HTTPS/TLS ผ่าน Ingress หรือ Cloud Load Balancer
- [ ] กำหนด `ZYRQUEN_DATA_DIR` บน Persistent Volume สำหรับ SQLite WAL, Workflow DB (`ZYRQUEN_WORKFLOW_DB_PATH`), Audit logs และ Sandbox workspaces
- [ ] คง `ZYRQUEN_ENABLE_EXTERNAL_RUNTIME=false` และห้ามตั้ง `ZYRQUEN_NODE_FALLBACK=1` (ระบบต้อง Fail-Closed ด้วย HTTP 503 เมื่อ Python worker ไม่พร้อม)
- [ ] สร้าง Immutable Container Image ด้วย `./Dockerfile` (`npm ci`, `npm run build`, `compileall python_core`)
- [ ] ตรวจ HTTP Health/Readiness ผ่าน `GET /api/health` (`200` + `nativeCore: "ready"`) และ `GET /api/platform/manifest` และยืนยัน Fail-Closed `503` เมื่อ Python worker ออฟไลน์
- [ ] รัน `npm run verify:ci-repro`, `npm run lint`, `npm test`, Python Core suites และ Tier-2 Governance tests บน Git commit เดียวกับที่จะ deploy

## Deployment evidence required

- [ ] GitHub Actions CI (`ci.yml`, `api-tests.yml`, `node.js.yml`, `security.yml`, `maintainer-audit.yml`) ผ่านครบ on target `HEAD`
- [ ] Production Container boot & health probe (`200` live + `503` fail-closed) จาก commit เป้าหมาย
- [ ] Backup & Restore verification บน `ZYRQUEN_DATA_DIR` SQLite WAL (รวม SHA-256 และ RestoreProof evidence)
- [ ] External sign-off และ Tier-2 single-use HMAC governance approval

## Rollback

หยุด traffic, รักษาข้อมูลใน `ZYRQUEN_DATA_DIR` และ rollback container image revision โดยไม่ลบ/ทำลายไฟล์ฐานข้อมูล SQLite WAL
หาก schema หรือ migration ของ SQLite ไม่เข้ากัน ให้หยุด deployment และปฏิบัติตาม Incident Response Runbook
