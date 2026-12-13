# V6 early evidence (ย้ายมาจากรากโปรเจกต์)

ไฟล์เหล่านี้ย้ายมาตามเดิม เนื้อหาไม่ถูกแก้ (ตรวจ SHA-256 ก่อนย้าย)

- `v6_training_approval.json` เป็นบันทึกการอนุมัติตัวเอง (creator self-approval) **ไม่ใช่ Tier-2 HMAC ticket** และใช้อนุญาตการฝึกไม่ได้
  การฝึกต้องผ่าน `python_core/training_gate.py` ด้วย HMAC ticket `training.execute` ที่ใช้ครั้งเดียวและผูกกับ scope
- `verified_*.json` เป็นตัวอย่างจริงจาก bottlepy/bottle (4 รายการ) ไม่ใช่ชุดข้อมูลสำหรับฝึกขนาดจริง
