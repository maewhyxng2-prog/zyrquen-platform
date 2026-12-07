# Incident Response Runbook

## Classification

- Express HTTP / SPA serving failure (`server.ts`)
- Python Native Worker unavailable (`HTTP 503` / `PYTHON_BACKEND_UNAVAILABLE`)
- SQLite WAL / `ZYRQUEN_DATA_DIR` persistence or locking failure
- Native model checkpoint/evaluation anomaly
- Authentication / rate-limit / Tier-2 governance failure
- Backup/recovery failure or suspected credential exposure

## Immediate actions

1. เก็บ logs และ timestamps จาก Express (`server.ts`), Workflow Logs (`/api/v1/workflows/logs`) และ Audit Trail
2. ตรวจสอบ `GET /api/health` และ `GET /api/platform/manifest` เพื่อแยกปัญหา Express vs Python Worker (`nativeCore: "ready"` vs `"offline"`)
3. ยืนยันสถานะไฟล์ฐานข้อมูลใต้ `ZYRQUEN_DATA_DIR` (ห้ามสลับไปใช้ mock/fallback ด้วยการตั้ง `ZYRQUEN_NODE_FALLBACK=1`)
4. จำกัด traffic หรือ isolate endpoint ที่มีปัญหาหากพบความผิดปกติซ้ำ
5. หยุดงาน background / training ชั่วคราวหากทรัพยากร CPU/RAM/disk เต็ม
6. Escalate เหตุขัดข้องระดับ database/native model ไปยังผู้ดูแลระบบ

## Security incidents

เพิกถอน access/API tokens ผ่าน backend, rotate secrets (`ZYRQUEN_SESSION_SECRET`, `ZYRQUEN_APPROVAL_SECRET`) ด้วยกระบวนการที่ได้รับอนุมัติ
ห้ามแก้โค้ดเพื่อข้าม security checks หรือ Fail-Closed 503 และห้าม paste secret/token ลงใน ticket

## Recovery

ปฏิบัติตาม `docs/operations/BACKUP_RECOVERY_RUNBOOK.md`, ตรวจ SHA-256 และ RestoreProof evidence ก่อนประกาศ recovered
