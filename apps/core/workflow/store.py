import sqlite3
import json

class WorkflowStore:
    def __init__(self, db_url="sqlite://"):
        self.db_path = "test_governance.db" if db_url == "sqlite://" else db_url
        self.hmac_secret = None
        self._init_db()
        
    def get_connection(self):
        return sqlite3.connect(self.db_path)
        
    def _init_db(self):
        with self.get_connection() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, status TEXT, payload TEXT)")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS approvals (
                    approval_id TEXT PRIMARY KEY, 
                    expires_at REAL, 
                    used INTEGER, 
                    signature TEXT,
                    status TEXT
                )
            """)
            conn.commit()
            
    def create_run(self, **kwargs):
        run_id = f"run_{kwargs.get('workflow_key', 'unknown')}"
        payload = json.dumps(kwargs)
        with self.get_connection() as conn:
            conn.execute("INSERT OR REPLACE INTO runs VALUES (?, ?, ?)", (run_id, "pending", payload))
            conn.commit()
        return {"id": run_id, "status": "pending"}, True

    def save_approval(self, approval_id, expires_at, signature=""):
        with self.get_connection() as conn:
            # เปลี่ยน PENDING เป็น pending
            conn.execute(
                "INSERT OR REPLACE INTO approvals (approval_id, expires_at, used, signature, status) VALUES (?, ?, 0, ?, ?)", 
                (approval_id, expires_at, signature, "pending")
            )
            conn.commit()

    def get_approval(self, approval_id):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT approval_id, expires_at, used, signature, status FROM approvals WHERE approval_id = ?", (approval_id,))
            row = cur.fetchone()
            if row:
                return {
                    "id": row[0],
                    "expires_at": row[1],
                    "used": bool(row[2]),
                    "signature": row[3],
                    "status": row[4]
                }
            return None

    def update_status(self, approval_id, status):
        with self.get_connection() as conn:
            conn.execute("UPDATE approvals SET status = ? WHERE approval_id = ?", (status, approval_id))
            conn.commit()

    def mark_used(self, approval_id):
        with self.get_connection() as conn:
            conn.execute("UPDATE approvals SET used = 1 WHERE approval_id = ?", (approval_id,))
            conn.commit()

    def set_hmac_secret(self, secret):
        self.hmac_secret = secret
        
    def get_hmac_secret(self):
        return self.hmac_secret
