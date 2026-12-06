import re
filepath = "tests/test_v10d_tier2_governance_runtime.py"
with open(filepath, "r", encoding="utf-8") as f:
    content = f.read()

# ลบ Helper เก่าที่เราแทรกไปเมื่อกี้ (ถ้ามี)
content = re.sub(r"    def _create_pending\(.*?(?=    def test_|$)", "", content, flags=re.DOTALL)

# แทรก Helper ใหม่ที่รับ self
helper_code = """
    def _create_pending(self, store, governance, ttl_minutes=120):
        from apps.core.workflow.models import WorkflowStepSpec
        step = WorkflowStepSpec(step_key="execute_v10d_training", handler_key="v10d.train_execute", description="Test", tier="tier2_approval")
        run, _ = store.create_run(workflow_key="training.v10d_closure_run", workflow_version="1.0.0", trigger_type="manual", trigger_payload={"test_only": True}, steps=[step.to_dict()], requested_by_user_id="requester-test")
        approval = governance.ensure_pending_approval(run_id=run, step=step, requested_by_user_id="requester-test", ttl_seconds=ttl_minutes * 60)
        return run, approval
"""
insert_point = content.find("    def test_")
if insert_point != -1:
    content = content[:insert_point] + helper_code + "\n" + content[insert_point:]

# แก้การเรียกใช้ _create_pending ให้เป็น self._create_pending
content = content.replace("approval = _create_pending(", "approval = self._create_pending(")
content = content.replace("run, approval = _create_pending(", "run, approval = self._create_pending(")
content = content.replace("_create_pending(", "self._create_pending(") # ดักไว้เผื่อมีแบบอื่น

with open(filepath, "w", encoding="utf-8") as f:
    f.write(content)
print("✅ Fixed create_run signature and self._create_pending calls.")
