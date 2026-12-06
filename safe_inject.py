import re

filepath = "tests/test_v10d_tier2_governance_runtime.py"
with open(filepath, "r", encoding="utf-8") as f:
    content = f.read()

# หาเฉพาะการเรียกใช้ที่ไม่มี self. หรือ def นำหน้า
content = re.sub(r'(?<!def )(?<!self\.)\b_create_pending\(', 'self._create_pending(', content)

helper = """
    def _create_pending(self, store, governance, ttl_minutes=120):
        from apps.core.workflow.models import WorkflowStepSpec
        
        step = WorkflowStepSpec(
            step_key="execute_v10d_training", 
            handler_key="v10d.train_execute", 
            description="Test-only gated step", 
            tier="tier2_approval"
        )
        
        run, created = store.create_run(
            workflow_key="training.v10d_closure_run",
            workflow_version="1.0.0",
            trigger_type="manual",
            trigger_payload={"test_only": True},
            steps=[step.to_dict()],
            requested_by_user_id="requester-test"
        )
        
        if not created:
            raise AssertionError("Test workflow run unexpectedly deduplicated")
            
        approval = governance.ensure_pending_approval(
            run_id=run["id"],
            step=step,
            requested_by_user_id="requester-test",
            ttl_minutes=ttl_minutes
        )
        return run, approval
"""
# แทรก Helper ไว้บนสุดของคลาส (ก่อน test_ ตัวแรก)
insert_point = content.find("    def test_")
if insert_point != -1:
    content = content[:insert_point] + helper + "\n" + content[insert_point:]

with open(filepath, "w", encoding="utf-8") as f:
    f.write(content)
print("✅ Test helper injected safely.")
