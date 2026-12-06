from fastapi import FastAPI, HTTPException, Header, Depends
from pydantic import BaseModel
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime

app = FastAPI(title="ZYRQUEN API Gateway", version="1.0")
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
    # 1. ตรวจสอบ Native Model
    if req.provider == "native_model":
        log_audit(user_info["user"], user_info["role"], req.case_name, req.provider, "BLOCKED", "Native Model not trained")
        raise HTTPException(status_code=503, detail="Native Model is not yet trained. No fabrication allowed.")
        
    # 2. เส้นทาง External LLM (เรียก Harness จริง)
    if req.provider == "external_llm":
        log_audit(user_info["user"], user_info["role"], req.case_name, req.provider, "PROCESSING", "Started external repair")
        
        # เรียกใช้ agent_harness.py
        try:
            result = subprocess.run(
                [sys.executable, "agent_harness.py", req.case_name],
                capture_output=True, text=True, timeout=120 # Timeout 2 นาที
            )
            stdout = result.stdout
            stderr = result.stderr
            
            if "🏆 SUCCESS" in stdout:
                log_audit(user_info["user"], user_info["role"], req.case_name, req.provider, "VERIFIED_REPAIR", "Patch passed all tests")
                return {"status": "VERIFIED_REPAIR", "message": "Repair successful and verified.", "log": stdout}
            else:
                log_audit(user_info["user"], user_info["role"], req.case_name, req.provider, "FAILED", "Patch failed tests or API error")
                return {"status": "FAILED", "message": "Repair attempted but failed verification.", "log": stdout + stderr}
                
        except subprocess.TimeoutExpired:
            log_audit(user_info["user"], user_info["role"], req.case_name, req.provider, "TIMEOUT", "Repair process timed out")
            raise HTTPException(status_code=504, detail="Gateway timeout during repair execution.")
