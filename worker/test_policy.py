import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import PROFILES, PROJECT_RE, worker_health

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
        with patch.dict(os.environ, {"WORKER_SHARED_TOKEN": "s" * 48, "WORKER_EXECUTOR_IMAGE": "executor@sha256:" + "a" * 64}, clear=False):
            with patch("app.docker.from_env", side_effect=Exception("no daemon")):
                result = worker_health()
        self.assertEqual(result["state"], "BLOCKED")
        self.assertFalse(result["resourceLimits"]["disk"])
        self.assertIn("HOST_DISK_QUOTA_NOT_VERIFIED", result["blockers"])

if __name__ == "__main__":
    unittest.main()
