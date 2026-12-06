from fastapi import FastAPI, HTTPException, Header, Depends
from pydantic import BaseModel
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime

app = FastAPI(title="ZYRQUEN API Gateway", version="1.1")
KEY_DB_FILE = "evidence/keys_db.json"
AUDIT_LOG_FILE = "evidence/audit_log.jsonl"

class RepairRequest(BaseModel):
    case_name: str
    provider: str = "external_llm"

def verify_api_key(x_api_key: str = Header(None)):
    if not x_api_key:
        raise HTTPException(status_code=401, detail="Missing X-API-Key header")
    if not os.path.exists(KEY_DB_FILE):
        raise HTTPException(status_code=500, detail="Key database not found")
    with open(KEY_DB_FILE, "r") as f:
        db = json.load(f)
    key_hash = hashlib.sha256(x_api_key.encode()).hexdigest()
    if key_hash not in db:
        raise HTTPException(status_code=403, detail="Invalid ZYRQUEN API Key")
    return db[key_hash]

def log_audit(user, role, case_name, provider, status, detail):
    os.makedirs("evidence", exist_ok=True)
    entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "user": user, "role": role, "action": "repair_request",
        "case_name": case_name, "provider": provider,
        "status": status, "detail": detail
    }
    with open(AUDIT_LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")

@app.post("/api/v1/repair")
def request_repair(req: RepairRequest, user_info: dict = Depends(verify_api_key)):
    # 1. Gate: Native Model
    if req.provider == "native_model":
        log_audit(user_info["user"], user_info["role"], req.case_name, req.provider, "BLOCKED", "Native Model not trained")
        raise HTTPException(status_code=503, detail="Native Model is not yet trained. No fabrication allowed.")
        
    # 2. Gate: External LLM (Core Workflow)
    if req.provider == "external_llm":
        log_audit(user_info["user"], user_info["role"], req.case_name, req.provider, "PROCESSING", "Started external repair")
        
        evidence_path = f"evidence/agent_runs/{req.case_name}_run.json"
        # ลบหลักฐานเก่าทิ้งก่อน (ถ้ามี) เพื่อไม่ให้อ่านค่าผิดพลาด
        if os.path.exists(evidence_path):
            os.remove(evidence_path)
            
        try:
            # สั่งรัน Core Workflow (agent_harness)
            subprocess.run(
                [sys.executable, "agent_harness.py", req.case_name],
                capture_output=True, text=True, timeout=120
            )
            
            # ---------------------------------------------------------
            # กฎเหล็ก: ห้ามเชื่อ stdout ให้เชื่อไฟล์ Evidence จาก Evaluator เท่านั้น!
            # ---------------------------------------------------------
            if not os.path.exists(evidence_path):
                log_audit(user_info["user"], user_info["role"], req.case_name, req.provider, "FAILED", "No evidence file generated.")
                raise HTTPException(status_code=500, detail="Core failed to generate evidence.")
                
            with open(evidence_path, "r") as f:
                evidence = json.load(f)
                
            # ตรวจสอบ Verdict จาก Evaluator
            verdict = evidence.get("verdict", "FAIL")
            
            if verdict == "PASS":
                log_audit(user_info["user"], user_info["role"], req.case_name, req.provider, "VERIFIED_REPAIR", "Patch passed all tests")
                return {"status": "VERIFIED_REPAIR", "evidence": evidence}
            else:
                log_audit(user_info["user"], user_info["role"], req.case_name, req.provider, "FAILED", "Evaluator rejected the patch")
                return {"status": "FAILED", "message": "Evaluator rejected the patch.", "evidence": evidence}
                
        except subprocess.TimeoutExpired:
            log_audit(user_info["user"], user_info["role"], req.case_name, req.provider, "TIMEOUT", "Core workflow timed out")
            raise HTTPException(status_code=504, detail="Gateway timeout.")

    raise HTTPException(status_code=400, detail="Invalid provider")
