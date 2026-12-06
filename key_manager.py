import secrets
import hashlib
import json
import os

KEY_DB_FILE = "evidence/keys_db.json"

def generate_new_key(user="admin", role="owner"):
    # สุ่มคีย์ 32 bytes
    raw_key = f"zyrquen_{secrets.token_hex(16)}"
    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
    
    db = {}
    if os.path.exists(KEY_DB_FILE):
        with open(KEY_DB_FILE, "r") as f:
            db = json.load(f)
            
    db[key_hash] = {"user": user, "role": role}
    
    os.makedirs("evidence", exist_ok=True)
    with open(KEY_DB_FILE, "w") as f:
        json.dump(db, f, indent=2)
        
    print(f"✅ Generated new ZYRQUEN API Key for '{user}':")
    print(f"🔑 {raw_key}")
    print("⚠️  Save this key securely. It will not be shown again.")

if __name__ == "__main__":
    generate_new_key()
