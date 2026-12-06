import re

filepath = "tests/test_v10d_tier2_governance_runtime.py"
with open(filepath, "r", encoding="utf-8") as f:
    content = f.read()

# ลบ Helper เก่าออกก่อน (ถ้ามี)
content = re.sub(r"    def _create_pending\(.*?(?=    def test_|$)", "", content, flags=re.DOTALL)

# สร้าง Helper ใหม่ที่ใช้ Store และ Governance จริง
helper_code = """
    def _create_pending(self, store, governance, ttl_minutes=120):
        from apps.core.workflow.models import WorkflowStepSpec
        from types import SimpleNamespace
        
        step = WorkflowStepSpec(
            step_key="execute_v10d_training", 
            handler_key="v10d.train_execute", 
            description="Test-only gated step", 
            tier="tier2_approval"
        )
        
        # เรียกใช้ Store จริง
        run, _ = store.create_run(
            workflow_key="training.v10d_closure_run",
            workflow_version="1.0.0",
            trigger_type="manual",
            trigger_payload={"test_only": True},
            steps=[step.to_dict()],
            requested_by_user_id="requester-test"
        )
        
        # เรียกใช้ Governance จริง (ส่ง ttl_seconds ตาม API จริง)
        approval = governance.ensure_pending_approval(
            run_id=run,
            step=step,
            requested_by_user_id="requester-test",
            ttl_seconds=ttl_minutes * 60 # แปลงนาทีเป็นวินาที
        )
        return run, approval
"""
    # แทรก Helper ใหม่ต่อท้าย setUp
    insert_point = content.find("    def test_")
    if insert_point != -1:
        content = content[:insert_point] + helper_code + "\n" + content[insert_point:]

with open(filepath, "w", encoding="utf-8") as f:
    f.write(content)
print("✅ Injected Real _create_pending Helper")
