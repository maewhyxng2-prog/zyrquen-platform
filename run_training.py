import argparse
import sys
import os
import subprocess
import json
import hashlib
from datetime import datetime

def verify_authorization(auth_flag):
    """ตรวจสอบสิทธิ์การเทรน"""
    if not auth_flag:
        print("❌ TRAINING BLOCKED: Missing --authorize-tier-2 flag.")
        print("   Training requires explicit Tier-2 Governance Approval.")
        sys.exit(1)
    print("✅ Tier-2 Authorization confirmed. Proceeding.")

def validate_dataset_schema(filepath):
    """ตรวจสอบ Dataset อีกครั้งก่อนเทรน"""
    if not os.path.exists(filepath):
        print(f"❌ Dataset not found: {filepath}")
        sys.exit(1)
    # (ในระบบจริงจะเรียกใช้ validate_dataset.py อีกครั้ง)
    print(f"📊 Dataset found: {filepath}")

def main():
    parser = argparse.ArgumentParser(description="ZYRQUEN Native Model Training Runner")
    parser.add_argument("--authorize-tier-2", action="store_true", help="Explicitly authorize training")
    parser.add_argument("--dataset", type=str, default="data/verified_repairs.jsonl", help="Path to verified dataset")
    parser.add_argument("--checkpoint", type=str, default="resume_10056", help="Checkpoint directory to resume from")
    
    args = parser.parse_args()

    # 1. ตรวจสอบสิทธิ์
    verify_authorization(args.authorize_tier_2)
    
    # 2. ตรวจสอบ Dataset
    validate_dataset_schema(args.dataset)
    
    # 3. สร้าง Evidence ล็อกการเทรน (ก่อนเริ่ม)
    os.makedirs("evidence/training", exist_ok=True)
    auth_log = {
        "timestamp": datetime.utcnow().isoformat(),
        "action": "training_started",
        "dataset": args.dataset,
        "checkpoint_source": args.checkpoint,
        "authorization": "tier_2_approved"
    }
    auth_log_path = f"evidence/training/run_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.json"
    with open(auth_log_path, "w") as f:
        json.dump(auth_log, f, indent=2)
    print(f"📝 Training evidence log created: {auth_log_path}")

    # 4. สั่งรัน Trainer (จำลองคำสั่ง)
    print("\n🚀 Starting Training Process...")
    print(f"   Dataset: {args.dataset}")
    print(f"   Resuming from: {args.checkpoint}")
    print("   (Training execution paused for safety verification.)")
    
    # TODO: ใส่คำสั่งรันจริงที่นี่ เช่น
    # subprocess.run(["python3", "python_core/v4/engine/zyrquen_v4_trainer.py", "--data", args.dataset, ...])

if __name__ == "__main__":
    main()
