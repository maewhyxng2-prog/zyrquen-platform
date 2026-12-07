# Health & Readiness Reference

> เอกสารนี้อธิบาย Health Endpoints จริงของ Active Runtime (`Express server.ts` + `Python 3.11 Native Worker`) และแทนที่ `/livez`/`/readyz` ของ FastAPI เดิมที่ปลดระวางแล้ว

## `GET /api/health`

ใช้ตรวจสอบทั้ง Express Gateway และ Python 3.11 Native Core Worker (`python_core/worker.py`) ร่วมกับ SQLite state:

- **HTTP 200 (`ok: true`, `nativeCore: "ready"`):** ทั้ง Express และ Python worker ตอบกลับพร้อมใช้งาน (`pythonVersion`, `nativeTrainingReady`, `counts`)
- **HTTP 503 (`ok: false`, `nativeCore: "offline"`):** Python worker ไม่พร้อม, เกิด error ระหว่างสื่อสาร หรือมีการตั้ง `ZYRQUEN_NODE_FALLBACK=1` (Fail-Closed Policy — ไม่สลับไปใช้ in-memory fallback)

## `GET /api/platform/manifest`

คืน Platform Metadata และสถานะ Native Core:

- **HTTP 200:** `platform: "ZYRQUEN"`, `native_core.status: "ready"`, `external_models_used: false`
- **HTTP 503:** `native_core.status: "offline"` เมื่อ Python backend ไม่พร้อม

## Fail-Closed API Behavior (`/api/*`)

เมื่อ Python worker ไม่พร้อม Endpoint ภายใต้ `/api/*` (เช่น `/api/auth/status`, `/api/home`, `/api/v1/workflows/logs`) จะปฏิเสธคำขอด้วย `HTTP 503` (`code: "PYTHON_BACKEND_UNAVAILABLE"`, `nativeCore: "offline"`) เพื่อไม่ให้ส่งข้อมูลจำลองกลับไปยังผู้ใช้

## Container Healthcheck

ทั้ง `./Dockerfile` และ `./docker-compose.yml` ใช้:

```text
GET http://127.0.0.1:3000/api/health
```
