import base64
import hashlib
import hmac
import json
import io
import os
import tarfile
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch
from pathlib import Path

from worker.app import ExecuteRequest, PROFILES, PROJECT_RE, replay_db, verify_grant, worker_health, workspace_archive

class WorkerPolicyTests(unittest.TestCase):
    def test_only_registered_profiles_are_available(self):
        self.assertEqual(PROFILES["node-test"], ["npm", "test"])
        self.assertNotIn("shell", PROFILES)
        self.assertNotIn("raw-command", PROFILES)

    def test_workspace_identifier_is_bounded(self):
        self.assertTrue(PROJECT_RE.fullmatch("workspace-01"))
        self.assertFalse(PROJECT_RE.fullmatch("../outside"))
        self.assertFalse(PROJECT_RE.fullmatch("x" * 81))

    def test_worker_is_blocked_without_operator_disk_quota_verification(self):
        with patch.dict(os.environ, {"WORKER_DISK_QUOTA_VERIFIED": "false"}, clear=False):
            with patch("worker.app.TOKEN", "s" * 48), patch("worker.app.GRANT_SECRET", "g" * 48), patch("worker.app.IMAGE", "executor@sha256:" + "a" * 64):
                with patch("worker.app.docker.from_env", side_effect=Exception("no daemon")):
                    result = worker_health()
        self.assertEqual(result["state"], "BLOCKED")
        self.assertFalse(result["resourceLimits"]["disk"])
        self.assertIn("HOST_DISK_QUOTA_NOT_VERIFIED", result["blockers"])

    def test_signed_grant_is_bound_to_approved_execution_scope(self):
        secret = "g" * 48
        execution_id = str(uuid.uuid4())
        approval_id = str(uuid.uuid4())
        payload = {
            "issuer": "zyrquen-control-plane",
            "audience": "zyrquen-isolated-worker",
            "decision": "APPROVED",
            "approvalId": approval_id,
            "approvedBy": "admin-subject",
            "executionId": execution_id,
            "workspaceProjectId": "workspace-01",
            "profile": "node-test",
            "workspaceSnapshotSha256": "a" * 64,
            "jti": str(uuid.uuid4()),
            "issuedAt": int(time.time()),
            "expiresAt": int(time.time()) + 120,
        }
        encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
        signature = hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).digest()
        token = encoded + "." + base64.urlsafe_b64encode(signature).decode().rstrip("=")
        request = ExecuteRequest(executionId=execution_id, workspaceProjectId="workspace-01", profile="node-test", grant=token)
        with patch("worker.app.GRANT_SECRET", secret):
            self.assertEqual(verify_grant(token, request, "a" * 64)["decision"], "APPROVED")
            wrong_scope = ExecuteRequest(executionId=execution_id, workspaceProjectId="workspace-02", profile="node-test", grant=token)
            with self.assertRaises(Exception):
                verify_grant(token, wrong_scope, "a" * 64)
            with self.assertRaises(Exception):
                verify_grant(token, request, "b" * 64)

    def test_replay_ledger_rejects_reused_grant_jti_and_execution_id(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("worker.app.DB_PATH", str(Path(directory) / "replay.sqlite3")):
                connection = replay_db()
                connection.execute("INSERT INTO used_grants(jti,execution_id,consumed_at) VALUES(?,?,?)", ("jti-1", str(uuid.uuid4()), int(time.time())))
                connection.commit()
                with self.assertRaises(Exception):
                    connection.execute("INSERT INTO used_grants(jti,execution_id,consumed_at) VALUES(?,?,?)", ("jti-1", str(uuid.uuid4()), int(time.time())))
                connection.close()

    def test_workspace_snapshot_is_deterministic_and_excludes_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "workspace-01"
            project.mkdir()
            (project / "source.py").write_text("print('ok')", encoding="utf-8")
            (project / ".env").write_text("TOKEN=secret", encoding="utf-8")
            dependency_dir = project / "node_modules" / "demo"
            dependency_dir.mkdir(parents=True)
            (dependency_dir / "index.js").write_text("module.exports = 1", encoding="utf-8")
            (project / "link.py").symlink_to("source.py")
            outside = root / "outside.txt"
            outside.write_text("outside", encoding="utf-8")
            (project / "outside-link.txt").symlink_to(outside)
            with patch("worker.app.WORKSPACE_ROOT", root):
                first = workspace_archive("workspace-01")
                second = workspace_archive("workspace-01")
            self.assertEqual(hashlib.sha256(first).hexdigest(), hashlib.sha256(second).hexdigest())
            with tarfile.open(fileobj=io.BytesIO(first), mode="r:") as archive:
                self.assertIn("source.py", archive.getnames())
                self.assertNotIn(".env", archive.getnames())
                self.assertIn("node_modules/demo/index.js", archive.getnames())
                self.assertIn("link.py", archive.getnames())
                self.assertNotIn("outside-link.txt", archive.getnames())

if __name__ == "__main__":
    unittest.main()
