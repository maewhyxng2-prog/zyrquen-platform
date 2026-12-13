import re

filepath = "tests/test_v10d_tier2_governance_runtime.py"
with open(filepath, "r", encoding="utf-8") as f:
    content = f.read()

# 1. แทรก Helper ที่ถูกต้อง (รับ self) เข้าไปในคลาส
helper_code = '''
    def _create_pending(self, store, governance, ttl_minutes=120):
        from apps.core.workflow.models import WorkflowStepSpec
        from types import SimpleNamespace
        
        step = WorkflowStepSpec(
            step_key="execute_v10d_training", 
            handler_key="v10d.train_execute", 
            description="Test-only gated step", 
            tier="tier2_approval"
        )
        
        run, _ = store.create_run(
            workflow_key="training.v10d_closure_run",
            workflow_version="1.0.0",
            trigger_type="manual",
            trigger_payload={"test_only": True},
            steps=[step.to_dict()],
            requested_by_user_id="requester-test"
        )
        
        approval = governance.ensure_pending_approval(
            run_id=run,
            step=step,
            requested_by_user_id="requester-test",
            ttl_seconds=ttl_minutes * 60 
        )
        return run, approval
'''
# แทรก Helper ก่อนฟังก์ชัน test_ แรก
insert_point = content.find("    def test_")
if insert_point != -1:
    content = content[:insert_point] + helper_code + "\n" + content[insert_point:]

# 2. เปลี่ยนการเรียก _create_pending(...) ให้เป็น self._create_pending(...)
# (แก้เฉพาะตอนที่มันเรียกแบบไม่มี self นำหน้า)
content = re.sub(r'(?<!self\.)\b_create_pending\(', 'self._create_pending(', content)

with open(filepath, "w", encoding="utf-8") as f:
    f.write(content)
print("✅ Test file fixed safely.")
