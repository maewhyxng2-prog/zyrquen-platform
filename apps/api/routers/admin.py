from fastapi import HTTPException
from types import SimpleNamespace

def require_admin(user: SimpleNamespace = None, role: str = "user"):
    """รับได้ทั้ง SimpleNamespace และ String ตามที่ Test เรียกใช้"""
    actual_role = getattr(user, 'role', role) if user else role
    if actual_role != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return SimpleNamespace(role="admin")
