# จัดการสินค้าในร้านค้า

สร้างจากตัวสร้างแอป deterministic ของ ZYRQUEN App Builder (`planSource: deterministic_template`, `isAiGenerated: false`)

- ข้อมูลหลัก (Entity): `ProductItem` (สินค้า)
- จำนวนฟิลด์: 7 (sku:text, name:text, category:select, price:number, stock:number, restockDate:date, available:boolean)
- Web Build: React + Vite + TypeScript (ต้องรันผ่าน Worker ที่ผ่านประตูความปลอดภัย)
- Android APK: วาง `capacitor.config.ts` ไว้รองรับขั้นตอนถัดไป (ต้องมี Java + Android SDK + Gradle บน Worker จริง)
- ความปลอดภัย: ไม่มี Secret ฝังในโค้ด ใช้เฉพาะ dependency ใน allowlist
