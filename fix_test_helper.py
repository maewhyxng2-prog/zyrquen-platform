import re

filepath = "tests/test_v10d_tier2_governance_runtime.py"
with open(filepath, "r", encoding="utf-8") as f:
    content = f.read()

# แทรก Helper _create_pending เข้าไปในคลาส TestV10DTier2GovernanceRuntime
# (ถ้ายังไม่มี)
if "_create_pending" not in content:
    helper_code = """
    def _create_pending(self, req_id, ttl_seconds=60):
        # Helper สำหรับสร้าง Approval ใน Store จริง
        from apps.core.workflow.governance import WorkflowGovernance
        gov = WorkflowGovernance(self.store, SECRET)
        return gov.ensure_pending_approval(
            run_id="run-" + req_id,
            step=SimpleNamespace(step_key="step-1"),
            requested_by_user_id="tester",
            ttl_seconds=ttl_seconds
        )
"""
    # หาจุดแทรก (หลังฟังก์ชัน setUp)
    insert_point = content.find("def test_")
    if insert_point != -1:
        content = content[:insert_point] + helper_code + "\n" + content[insert_point:]

with open(filepath, "w", encoding="utf-8") as f:
    f.write(content)
print("✅ Fixed Test Helper")
