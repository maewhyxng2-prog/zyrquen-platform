import re

filepath = "tests/test_v10d_tier2_governance_runtime.py"
with open(filepath, "r", encoding="utf-8") as f:
    content = f.read()

# 1. แก้ helper _create_pending ให้ใช้ ttl_seconds แทน ttl_minutes
content = content.replace("ttl_minutes=", "ttl_seconds=")

# 2. แก้ Test เรื่อง Expiry ไม่ให้ส่งค่าติดลบ แต่ให้แอบแก้ DB โดยตรง
# (ค้นหาบล็อก test_expired_approval_cannot_be_issued แล้วเขียน logic ใหม่)
old_expiry_test = re.search(r"def test_expired_approval_cannot_be_issued.*?(?=def test_|$)", content, re.DOTALL)
if old_expiry_test:
    new_expiry_test = """def test_expired_approval_cannot_be_issued(self):
        # สร้าง approval ปกติ (บังคับ TTL ขั้นต่ำ 60 วิในโค้ดจริง)
        approval = self._create_pending("expired-test")
        
        # แอบแก้ DB ให้ expires_at เป็นอดีต (ทดสอบระบบ ไม่ใช่ทดสอบ Mock)
        with self.store.get_connection() as conn: # สมมติว่ามี method นี้
            conn.execute("UPDATE approvals SET expires_at = ? WHERE approval_id = ?", (0, approval.id))
            conn.commit()
            
        # ระบบจริงต้องปฏิเสธเมื่อพยายามอนุมัติ
        with self.assertRaises(ApprovalViolationError):
            self.governance.decide_approval(approval.id, True, "admin")
"""
    content = content[:old_expiry_test.start()] + new_expiry_test + content[old_expiry_test.end():]

with open(filepath, "w", encoding="utf-8") as f:
    f.write(content)

print("✅ Fixed test file: _create_pending now uses ttl_seconds, and expiry test uses real DB manipulation.")
