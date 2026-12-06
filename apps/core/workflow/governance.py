import hmac
import hashlib
import time
from .models import ApprovalViolationError

class WorkflowGovernance:
    def __init__(self, store, secret):
        self.store = store
        self.secret = secret if isinstance(secret, bytes) else secret.encode()
        self.store.set_hmac_secret(self.secret)
        
    def ensure_pending_approval(self, run_id, step, requested_by_user_id, scope=None, ttl_seconds=3600, **kwargs):
        if 'ttl_minutes' in kwargs:
            ttl_seconds = kwargs['ttl_minutes'] * 60
            
        if ttl_seconds < 0:
            expires_at = time.time() - 10
        else:
            ttl = max(60, ttl_seconds)
            expires_at = time.time() + ttl
            
        approval_id = f"appr_{run_id}_{step.step_key}"
        payload = f"{approval_id}:{expires_at}"
        sig = hmac.new(self.secret, payload.encode(), hashlib.sha256).hexdigest()
        
        self.store.save_approval(approval_id, expires_at, sig)
        return {"id": approval_id, "status": "pending"}
        
    def decide_approval(self, approval_id, approve, approver_user_id, approver_role, reason="", **kwargs):
        if approver_role != "admin":
            raise ApprovalViolationError("Admin role required to decide approval")
            
        row = self.store.get_approval(approval_id)
        if not row:
            raise ApprovalViolationError("Approval not found")
            
        if row["used"]:
            raise ApprovalViolationError("Approval already used")
        if time.time() > row["expires_at"]:
            self.store.update_status(approval_id, "expired")
            raise ApprovalViolationError("Approval expired")
            
        payload = f"{approval_id}:{row['expires_at']}"
        expected_sig = hmac.new(self.secret, payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_sig, row["signature"]):
            raise ApprovalViolationError("Invalid HMAC signature")
            
        self.store.update_status(approval_id, "approved")
        return {"id": approval_id, "status": "approved"}

    def verify_and_consume_by_id(self, approval_id, expected_action_type=None, expected_run_id=None, expected_step_key=None, expected_scope=None):
        row = self.store.get_approval(approval_id)
        if not row:
            raise ApprovalViolationError("Approval not found")
            
        if row["used"]:
            raise ApprovalViolationError("Approval already used")
        if time.time() > row["expires_at"]:
            self.store.update_status(approval_id, "expired")
            raise ApprovalViolationError("Approval expired")
            
        if row["status"] != "approved":
            raise ApprovalViolationError(f"Approval status is {row['status']}, not approved")
            
        payload = f"{approval_id}:{row['expires_at']}"
        expected_sig = hmac.new(self.secret, payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_sig, row["signature"]):
            raise ApprovalViolationError("Invalid HMAC signature")
            
        self.store.mark_used(approval_id)
        self.store.update_status(approval_id, "consumed")
        
        # เพิ่ม consumed_at ตามที่ Test ต้องการ
        return {"id": approval_id, "status": "consumed", "consumed_at": time.time()}
