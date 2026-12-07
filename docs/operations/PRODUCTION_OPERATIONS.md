# คู่มือปฏิบัติการ Production Operations

เอกสารนี้อธิบายการปฏิบัติงานตามสถาปัตยกรรมจริงใน repository; **ไม่ใช่การรับรองว่าได้ deploy หรือผ่านการอนุมัติ Production**

## ขอบเขตและสถานะ

- **Active Runtime Stack**: `Vite + React SPA (dist/) -> Express (server.ts, port 3000) -> Python 3.11 Native Worker (python_core/worker.py) -> SQLite WAL (ZYRQUEN_DATA_DIR)`
- **Fail-Closed Policy**: ไม่มี Node.js in-memory fallback (`server_fallback.ts` ถูกลบแล้ว); เมื่อ Python worker ไม่พร้อม API ตอบ `HTTP 503`
- **Container Packaging**: กำหนด Immutable Image ผ่าน `./Dockerfile` และ Single-Host Stack ผ่าน `./docker-compose.yml`
- **Not configured**: ระบบ metrics collector ภายนอก, off-host backup storage/schedule และ external alert delivery
- **Pending Release Gates**: Cloud infrastructure provisioning, Public HTTPS/TLS, Production Secret Manager, External sign-off และ Tier-2 Governance Approval

## Service lifecycle

1. Express (`server.ts`) เสิร์ฟ static bundle จาก `dist/` และจัดการ IPC กับ `python_core/worker.py` (พร้อม `db_bridge.py` และ SQLite WAL)
2. หาก `python_core/worker.py` ไม่พร้อมใช้งานระหว่างสตาร์ทหรือระหว่างให้บริการ Express จะยังคงปฏิเสธ API ด้วย `HTTP 503` (`PYTHON_BACKEND_UNAVAILABLE`) แบบ Fail-Closed
3. ปิดบริการด้วย `SIGTERM` เพื่อให้ Express และ Python worker ปิด SQLite WAL cleanly

## Operational routine

1. ตรวจ `GET /api/health` (`ok === true`, `nativeCore === "ready"`) และ `GET /api/platform/manifest`
2. ตรวจ Execution/Orchestration Logs ผ่าน `GET /api/v1/workflows/logs` และ Audit Trail
3. ตรวจพื้นที่และสิทธิ์ของ Persistent Volume ที่ `ZYRQUEN_DATA_DIR` โดยไม่พิมพ์ secret ลง logs
4. ยืนยัน `npm run verify:ci-repro` และ `npm run verify:prod` บน commit เป้าหมายก่อนสร้าง immutable container image (`docker compose build`)

## ความรับผิดชอบที่แยกต่างหาก

- GitHub Actions CI เป็นการตรวจสอบระดับโค้ด/การประกอบแพ็กเกจ ไม่ใช่ Production Runtime
- Docker Compose เป็นชุดสำหรับทดสอบ/รันแบบ Single-Host เท่านั้น
- Production deployment และ Public release ต้องได้รับ External Sign-off และ Tier-2 single-use HMAC governance approval ก่อนเสมอ
