# Backup & Recovery Runbook

## สถานะ

- **not_configured**: automated off-host backup storage, schedule และ encrypted remote retention
- **not_executed**: production backup/restore บนสภาพแวดล้อมจริง
- **available module**: `python_core/restoreproof_backend/` สำหรับทดสอบการกู้คืนและตรวจ SHA-256 ของ backup artifacts ในสภาพแวดล้อมทดสอบ

## RPO/RTO

RPO และ RTO เป็น operational targets ที่ผู้รับผิดชอบกำหนด ไม่ใช่ guarantee
ต้องกำหนดเป้าหมายและทดสอบกู้คืนจริงกับ `ZYRQUEN_DATA_DIR` ก่อนประกาศความพร้อมใช้งาน

## Database & workspace backup (`ZYRQUEN_DATA_DIR`)

ดำเนินการเฉพาะโดย operator ที่ได้รับอนุญาต บน Volume ที่เก็บ SQLite WAL, Workflow DB และ Sandbox Workspaces:

```bash
sqlite3 "$ZYRQUEN_DATA_DIR/zyrquen.db" ".backup 'zyrquen_backup.db'"
sha256sum zyrquen_backup.db > zyrquen_backup.db.sha256
```

*(หมายเหตุ: กรณีใช้ PostgreSQL แยกในสภาพแวดล้อมเฉพาะ ให้ใช้ `pg_dump --format=custom --no-owner --no-acl` แทน และห้ามอ่านหรือพิมพ์ `.env`)*

## Integrity verification

ตรวจสอบ checksum ของไฟล์สำรองก่อนกู้คืนทุกครั้ง:

```bash
sha256sum -c zyrquen_backup.db.sha256
```

## Restore

1. หยุด write traffic และหยุด `server.ts` ชั่วคราว
2. ยืนยันเป้าหมาย `ZYRQUEN_DATA_DIR` และตรวจสอบ SHA-256 ของไฟล์สำรอง
3. ทดสอบ restore ลง isolated directory / RestoreProof sandbox ก่อน
4. ตรวจ schema, SQLite integrity (`PRAGMA integrity_check;`) และ `GET /api/health`
5. ขอ dual approval ก่อนนำข้อมูลกลับขึ้นระบบจริง
6. บันทึกเวลาเริ่มต้นและสิ้นสุดจริงเพื่อวัด RTO
