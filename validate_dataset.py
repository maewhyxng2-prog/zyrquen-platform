import json
import hashlib
import os

DATASET_FILE = "data/verified_repairs.jsonl"
REQUIRED_FIELDS = ["case_id", "bug_type", "buggy_code", "test_code", "expected_patch", "patch_sha256", "evaluator_evidence_sha256", "provider_source"]

def validate():
    if not os.path.exists(DATASET_FILE):
        print(f"❌ File not found: {DATASET_FILE}")
        return False

    valid_count = 0
    seen_cases = set()

    print("🔍 Validating Dataset...")
    with open(DATASET_FILE, "r") as f:
        for i, line in enumerate(f, 1):
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                print(f"❌ Line {i}: Invalid JSON format")
                continue

            # 1. ตรวจสอบ Schema
            missing = [field for field in REQUIRED_FIELDS if field not in data]
            if missing:
                print(f"❌ Line {i} ({data.get('case_id', 'unknown')}): Missing fields {missing}")
                continue

            # 2. ตรวจสอบ Provenance (ต้องมีที่มาชัดเจน)
            if data["provider_source"] not in ["human_verified", "gemini", "openai", "native"]:
                print(f"❌ Line {i}: Invalid provider_source '{data['provider_source']}'")
                continue

            # 3. ตรวจสอบ Hash ของ Patch (Integrity Check)
            actual_hash = hashlib.sha256(data["expected_patch"].encode()).hexdigest()
            if actual_hash != data["patch_sha256"]:
                print(f"❌ Line {i} ({data['case_id']}): Patch hash mismatch! Data corrupted.")
                continue

            # 4. ตรวจสอบข้อมูลซ้ำ
            if data["case_id"] in seen_cases:
                print(f"⚠️ Line {i} ({data['case_id']}): Duplicate case_id found.")
                continue

            seen_cases.add(data["case_id"])
            valid_count += 1

    print(f"\n✅ Validation Complete: {valid_count} valid examples ready for training.")
    return valid_count > 0

if __name__ == "__main__":
    validate()
