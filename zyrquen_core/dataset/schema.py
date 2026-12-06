from pydantic import BaseModel
from typing import Optional

class VerifiedRepairExample(BaseModel):
    """
    โครงสร้างข้อมูลสำหรับฝึก Native Model
    จะถูกบันทึกก็ต่อเมื่อ Evaluator ยืนยันว่า PASS เท่านั้น!
    """
    case_id: str
    bug_type: str
    buggy_code: str
    test_code: str
    expected_patch: str
    patch_sha256: str
    evaluator_evidence_sha256: str
    provider_source: str # เช่น "openai", "gemini", "human", "mock"
