import os
import hashlib
import json

print("--- 🕵️‍♂️ Safe Authentication Debug ---")

# 1. ตรวจสอบคีย์ใน Environment Variable
key = os.getenv("ZYRQUEN_API_KEY")
if not key:
    print("❌ MISSING: ไม่มี ZYRQUEN_API_KEY ใน Environment")
    exit(1)

print(f"1. Length of Env Key: {len(key)} ตัวอักษร")
print(f"2. First 8 chars: {key[:8]}...")
print(f"3. Has trailing space?: {key != key.strip()}") # เช็คว่ามีช่องว่างหัวท้ายไหม

env_hash = hashlib.sha256(key.encode()).hexdigest()
print(f"4. Hash of Env Key: {env_hash[:16]}... (ตัดมาโชว์ 16 ตัว)")

# 2. ตรวจสอบ Database
try:
    with open("evidence/keys_db.json", "r") as f:
        db = json.load(f)
    
    print(f"\n5. Keys in Database: {len(db)} คีย์")
    for i, k in enumerate(db.keys(), 1):
        print(f"   - DB Hash {i}: {k[:16]}...")
        
    # 3. เทียบผล
    print("\n--- สรุปผล ---")
    if env_hash in db:
        print("✅ MATCH: คีย์ใน Env ตรงกับใน Database (ถ้า Gateway ยัง 403 อาจเป็นเพราะ Gateway รันโค้ดเวอร์ชันเก่า)")
    else:
        print("❌ MISMATCH: คีย์ใน Env ไม่ตรงกับใน Database")
        
        # เช็กว่าถ้า strip() แล้วตรงไหม (สาเหตุยอดฮิต: ช่องว่าง)
        stripped_hash = hashlib.sha256(key.strip().encode()).hexdigest()
        if stripped_hash in db:
            print("💡 พบสาเหตุ! คีย์ของคุณมี 'ช่องว่างหรือขึ้นบรรทัดใหม่' ซ่อนอยู่ (ให้ใช้ .strip() ตอนตั้งค่า)")
            
except Exception as e:
    print(f"❌ Error reading DB: {e}")
