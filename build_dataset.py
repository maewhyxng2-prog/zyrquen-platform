import os
import json
import subprocess
import hashlib
from zyrquen_core.dataset.schema import VerifiedRepairExample

CASES_DIR = "benchmarks/cases"
OUTPUT_FILE = "data/verified_repairs.jsonl"

# ฟังก์ชันสำหรับหาโฟลเดอร์เคสทั้งหมด
def get_cases():
    if not os.path.exists(CASES_DIR): return []
    return sorted([d for d in os.listdir(CASES_DIR) if os.path.isdir(os.path.join(CASES_DIR, d))])

def extract_bug_type(case_name):
    # เช่น case_01_syntax_error -> syntax_error
    return case_name.split('_', 2)[-1]

def build_dataset():
    os.makedirs("data", exist_ok=True)
    cases = get_cases()
    added_count = 0

    with open(OUTPUT_FILE, "a") as f:
        for case in cases:
            case_dir = os.path.join(CASES_DIR, case)
            
            # 1. อ่านข้อมูลตั้งต้น
            repo_dir = os.path.join(case_dir, "repo")
            buggy_code = ""
            for file in os.listdir(repo_dir):
                if file.endswith(".py"):
                    with open(os.path.join(repo_dir, file), "r") as fp: buggy_code += fp.read()
            
            with open(os.path.join(case_dir, "tests", "test_public.py"), "r") as fp: test_code = fp.read()
            with open(os.path.join(case_dir, "tests", "test_hidden.py"), "r") as fp: hidden_test = fp.read()

            # 2. ดึงโค้ดที่ซ่อมแล้ว (ที่เราแก้ด้วยมือไว้ก่อนหน้านี้)
            # ในระบบจริง ขั้นตอนนี้จะมาจาก LLM Adapter
            fixed_code = ""
            # (สมมติว่าโฟลเดอร์ `repo` ปัจจุบันคือโค้ดที่ซ่อมแล้ว)
            for file in os.listdir(repo_dir):
                if file.endswith(".py"):
                    with open(os.path.join(repo_dir, file), "r") as fp: fixed_code += fp.read()

            # 3. รัน Evaluator เพื่อตรวจสอบว่าซ่อมจริงไหม (ห้ามเชื่อข้ามขั้นตอน!)
            env = os.environ.copy()
            env["PYTHONPATH"] = os.path.abspath(case_dir)
            res = subprocess.run(["python3", "-m", "pytest", "-q", os.path.join(case_dir, "tests", "")], capture_output=True, text=True, env=env)
            
            if res.returncode != 0:
                print(f"⏭️ Skip {case}: Evaluator says FAIL.")
                continue # ถ้าไม่ผ่าน ห้ามเอาลง Dataset เด็ดขาด
                
            # 4. สร้าง Evidence และ Hash
            patch_hash = hashlib.sha256(fixed_code.encode()).hexdigest()
            evidence_str = res.stdout + res.stderr
            evidence_hash = hashlib.sha256(evidence_str.encode()).hexdigest()

            # 5. บันทึกเป็น Verified Example
            example = VerifiedRepairExample(
                case_id=case,
                bug_type=extract_bug_type(case),
                buggy_code=buggy_code,
                test_code=test_code,
                expected_patch=fixed_code,
                patch_sha256=patch_hash,
                evaluator_evidence_sha256=evidence_hash,
                provider_source="human_verified"
            )
            
            f.write(example.model_dump_json() + "\n")
            added_count += 1
            print(f"✅ Added verified example for {case}")

    print(f"\n🏁 Dataset generation complete. Added {added_count} examples to {OUTPUT_FILE}")

if __name__ == "__main__":
    build_dataset()
