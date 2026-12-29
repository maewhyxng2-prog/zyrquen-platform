# จัดการรายรับรายจ่าย

สร้างจากตัวสร้างแอป deterministic ของ ZYRQUEN App Builder (`planSource: deterministic_template`, `isAiGenerated: false`)

- ข้อมูลหลัก (Entity): `CashflowEntry` (รายการรายรับ-รายจ่าย)
- จำนวนฟิลด์: 6 (type:select, title:text, category:select, amount:number, entryDate:date, note:text)
- Web Build: React + Vite + TypeScript (ต้องรันผ่าน Worker ที่ผ่านประตูความปลอดภัย)
- Android APK: วาง `capacitor.config.ts` ไว้รองรับขั้นตอนถัดไป (ต้องมี Java + Android SDK + Gradle บน Worker จริง)
- ความปลอดภัย: ไม่มี Secret ฝังในโค้ด ใช้เฉพาะ dependency ใน allowlist
