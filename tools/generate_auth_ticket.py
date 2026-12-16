import json
import os
import subprocess
from datetime import datetime, timezone

def get_git_commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"]).decode("utf-8").strip()
    except:
        return "UNKNOWN_COMMIT"

def generate_ticket(authorizer="System Administrator", tier="Tier-2"):
    # ตรวจสอบว่าอยู่บน Branch ที่ถูกต้องหรือไม่
    branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"]).decode("utf-8").strip()
    if branch != "feat/verified-repair-benchmark":
        print(f"❌ ERROR: Cannot authorize on branch '{branch}'. Must be on 'feat/verified-repair-benchmark'.")
        return

    ticket = {
        "authorization_type": tier,
        "authorizer": authorizer,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "commit_hash": get_git_commit(),
        "target_action": "Native Model Training",
        "status": "APPROVED",
        "scope": "single_run_only"
    }
    
    os.makedirs("evidence/governance", exist_ok=True)
    filepath = "evidence/governance/tier2_auth_ticket.json"
    with open(filepath, "w") as f:
        json.dump(ticket, f, indent=2)
        
    print(f"✅ Tier-2 Authorization Ticket Generated: {filepath}")
    print(f"   Authorized by: {authorizer}")
    print(f"   Commit: {ticket['commit_hash']}")
    print(f"   Time: {ticket['timestamp']}")

if __name__ == "__main__":
    generate_ticket()
