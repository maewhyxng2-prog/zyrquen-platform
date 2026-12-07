# Known Limitations and Unverified Capabilities

## Current technical & verification boundaries

1. **GitHub Checkout CI vs Local Workspace:** การตรวจใน Workspace ยืนยัน Build/Tests ในเครื่อง (`npm ci`, `lint`, `vitest`, `verify:prod`) แต่ต้องยืนยัน GitHub Actions บน Target Commit `HEAD` ใน GitHub Repository จริงก่อนนำผลไปอ้างอิง
2. **Cloud Production Infrastructure:** ยังไม่มีการ Provision Cloud Runtime, Public HTTPS/TLS, Persistent Volume สำหรับ `ZYRQUEN_DATA_DIR`, Production Secret Manager, Monitoring/Alerting หรือ Off-host Backup Schedule
3. **Native Model Weights & Evaluation:** Repository มี Research/Resume Checkpoint (`resume_10056/CHECKPOINT_10056/v2_exp_from10026_step10056.json.gz`, สถานะ `VERIFIED_FILES_ONLY_NOT_STARTED`) แต่**ยังไม่มี Production-Approved Model Weights** และ Unseen Execution Rate ของ checkpoint ดังกล่าวยังอยู่ที่ `0%`

## Retired legacy subsystems (`apps/web` / `apps/api`)

- **Legacy Next.js (`apps/web/`):** ไม่มีอยู่และถูกปลดระวางจาก active deploy path แล้ว (workflow `nextjs.yml` แยกเป็น `workflow_dispatch` เท่านั้น)
- **Legacy FastAPI / PostgreSQL / Alembic (`apps/api/main.py`):** ไม่มี entrypoint หรือ FastAPI runtime dependencies ในสภาพแวดล้อมหลัก; เส้นทางหลักใช้ Express (`server.ts`) + Python 3.11 Native Worker (`python_core/worker.py`) + SQLite WAL (`ZYRQUEN_DATA_DIR`) และตรวจสอบความพร้อมผ่าน `/api/health` (คงไว้เฉพาะ `apps/core/workflow/*` สำหรับ unit tests ของ Tier-2 Governance Core)

## Not configured in repository

- Prometheus/OpenTelemetry metrics collector endpoint
- External centralized log aggregation
- Automated off-host backup storage/schedules
- External alert delivery channels
- Provisioned cloud deployment (`Production Release: NOT APPROVED`)

## Explicitly not performed

- Cloud infrastructure provisioning or live production database access
- Paid external LLM fallback (disabled by default; Native-Only Policy enforced)
- Production backup/restore execution
- Model training, checkpoint promotion, or unseen benchmark re-run as part of maintenance audits
- Automated `git commit`, `git push`, PR merge, or container publishing without Tier-2 HMAC governance approval
