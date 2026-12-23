import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from zyrquen_autonomous_miner.test_execution import (
    SandboxBlocked, _validate_image, _validate_command, execute_tests,
)

GOOD_IMAGE = "python:3.12-slim@sha256:" + ("a" * 64)


class TestSandboxContracts(unittest.TestCase):
    def test_requires_digest_pinned_image(self):
        with self.assertRaises(SandboxBlocked):
            _validate_image("python:3.12-slim")

    def test_rejects_malformed_digest(self):
        with self.assertRaises(SandboxBlocked):
            _validate_image("python:3.12-slim@sha256:bad")

    def test_requires_argv_not_shell_string(self):
        with self.assertRaises(SandboxBlocked):
            _validate_command("pytest -q")

    def test_rejects_empty_command_argument(self):
        with self.assertRaises(SandboxBlocked):
            _validate_command(["pytest", ""])

    def test_rejects_nul_argument(self):
        with self.assertRaises(SandboxBlocked):
            _validate_command(["pytest\x00"])

    def test_timeout_is_bounded(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch("zyrquen_autonomous_miner.test_execution.shutil.which", return_value="/usr/bin/docker"):
                with self.assertRaises(ValueError):
                    execute_tests(temp, GOOD_IMAGE, ["python", "-V"], 1801)

    def test_missing_docker_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch("zyrquen_autonomous_miner.test_execution.shutil.which", return_value=None):
                with self.assertRaises(SandboxBlocked):
                    execute_tests(temp, GOOD_IMAGE, ["python", "-V"])

    def test_symlink_workspace_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "repo"
            root.mkdir()
            target = Path(temp) / "outside"
            target.write_text("not trusted")
            (root / "link").symlink_to(target)
            with patch("zyrquen_autonomous_miner.test_execution.shutil.which", return_value="/usr/bin/docker"):
                with patch("zyrquen_autonomous_miner.test_execution.subprocess.run", return_value=Mock(returncode=0, stdout="25\n")):
                    with self.assertRaises(SandboxBlocked):
                        execute_tests(root, GOOD_IMAGE, ["python", "-V"])

    def test_docker_arguments_disable_network_and_privileges(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch("zyrquen_autonomous_miner.test_execution.shutil.which", return_value="/usr/bin/docker"):
                def fake_run(args, **kwargs):
                    if args[1:2] == ["info"]:
                        return Mock(returncode=0, stdout="25\n", stderr="")
                    for flag in ("--network=none", "--read-only", "--cap-drop=ALL",
                                 "--security-opt=no-new-privileges:true", "--pids-limit=128",
                                 "--memory=2g", "--cpus=2"):
                        self.assertIn(flag, args)
                    return Mock(returncode=0, stdout=b"OK")
                with patch("zyrquen_autonomous_miner.test_execution.subprocess.run", side_effect=fake_run):
                    result = execute_tests(temp, GOOD_IMAGE, ["python", "-V"])
            self.assertEqual(result["status"], "TESTS_PASSED")
            self.assertTrue(result["tests_executed"])
            self.assertFalse(result["repair_correctness_verified"])

    def test_docker_start_error_is_not_counted_as_test_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch("zyrquen_autonomous_miner.test_execution.shutil.which", return_value="/usr/bin/docker"):
                def fake_run(args, **kwargs):
                    if args[1:2] == ["info"]:
                        return Mock(returncode=0, stdout="25\\n", stderr="")
                    mount = args[args.index("--mount") + 1]
                    self.assertNotIn(",rw", mount)
                    return Mock(returncode=125, stdout=b"invalid mount option")
                with patch("zyrquen_autonomous_miner.test_execution.subprocess.run", side_effect=fake_run):
                    result = execute_tests(temp, GOOD_IMAGE, ["python", "-c", "print(42)"])
            self.assertEqual(result["status"], "SANDBOX_START_FAILED")
            self.assertFalse(result["container_started"])
            self.assertFalse(result["tests_executed"])
            self.assertFalse(result["command_started"])
            self.assertFalse(result["repair_correctness_verified"])

    def test_nonzero_exit_is_failure_not_repair_verification(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch("zyrquen_autonomous_miner.test_execution.shutil.which", return_value="/usr/bin/docker"):
                def fake_run(args, **kwargs):
                    if args[1:2] == ["info"]:
                        return Mock(returncode=0, stdout="25\n", stderr="")
                    return Mock(returncode=3, stdout=b"failed")
                with patch("zyrquen_autonomous_miner.test_execution.subprocess.run", side_effect=fake_run):
                    result = execute_tests(temp, GOOD_IMAGE, ["python", "-V"])
            self.assertEqual(result["status"], "TESTS_FAILED")
            self.assertEqual(result["exit_code"], 3)
            self.assertFalse(result["repair_correctness_verified"])


if __name__ == "__main__":
    unittest.main()
