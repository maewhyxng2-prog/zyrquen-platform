"""Runtime and fail-closed tests for the Bubblewrap execution backend."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TESTS_DIR = Path(__file__).resolve().parent
PYTHON_CORE_DIR = TESTS_DIR.parent
REPO_ROOT = PYTHON_CORE_DIR.parent
for _path in (str(REPO_ROOT), str(PYTHON_CORE_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from tool_center.bubblewrap import (  # noqa: E402
    build_bubblewrap_argv,
)
from tool_center.sandbox import run_python_sandbox, run_workspace_unittest  # noqa: E402
from tool_center.toolkits import testing as testing_toolkit  # noqa: E402


class BubblewrapBackendTests(unittest.TestCase):
    def test_command_uses_minimal_root_and_required_namespaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            with patch("tool_center.bubblewrap.sys.platform", "linux"):
                with patch("tool_center.bubblewrap.shutil.which", return_value="/usr/bin/bwrap"):
                    argv = build_bubblewrap_argv(["/usr/bin/python3", "-I", "-c", "print(1)"], workspace)
            for required in ("--unshare-user", "--unshare-ipc", "--unshare-pid", "--unshare-net", "--unshare-uts"):
                self.assertIn(required, argv)
            self.assertIn("--die-with-parent", argv)
            self.assertIn("--cap-drop", argv)
            self.assertIn("--tmpfs", argv)
            self.assertEqual(argv[argv.index("--tmpfs") + 1], "/tmp")
            self.assertIn("--bind", argv)
            self.assertIn(str(workspace.resolve()), argv)
            self.assertIn("/workspace", argv)
            for index, token in enumerate(argv[:-2]):
                if token == "--ro-bind":
                    self.assertNotEqual(argv[index + 1:index + 3], ["/", "/"])

    def test_testing_capability_forwards_explicit_hardened_mode(self) -> None:
        fake_result = {
            "ok": False,
            "status": "BLOCKED",
            "stderr": "Hardened execution refused",
            "sandbox_isolated": False,
            "os_sandboxed": False,
        }
        with patch("tool_center.toolkits.testing.run_python_sandbox", return_value=fake_result) as runner:
            result = testing_toolkit._handle_sandbox_run(
                {"source": "print(1)", "isolation_mode": "hardened"}, {}
            )
        runner.assert_called_once()
        self.assertEqual(runner.call_args.kwargs["isolation_mode"], "hardened")
        self.assertEqual(result["status"], "BLOCKED")

    def test_testing_capability_rejects_unknown_isolation_mode(self) -> None:
        result = testing_toolkit._handle_sandbox_run(
            {"source": "print(1)", "isolation_mode": "fallback"}, {}
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "FAILED")

    def test_missing_bubblewrap_is_a_hard_failure_for_python_runner(self) -> None:
        with patch("tool_center.bubblewrap.sys.platform", "linux"):
            with patch("tool_center.bubblewrap.shutil.which", return_value=None):
                result = run_python_sandbox("print('must-not-run')", isolation_mode="hardened")
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["error_code"], "BUBBLEWRAP_UNAVAILABLE")
        self.assertFalse(result["sandbox_isolated"])
        self.assertFalse(result["os_sandboxed"])

    def test_missing_bubblewrap_is_a_hard_failure_for_workspace_runner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "test_sample.py").write_text("def test_sample():\n    assert True\n", encoding="utf-8")
            with patch("tool_center.bubblewrap.sys.platform", "linux"):
                with patch("tool_center.bubblewrap.shutil.which", return_value=None):
                    result = run_workspace_unittest(Path(tmp), isolation_mode="hardened")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_code"], "BUBBLEWRAP_UNAVAILABLE")
        self.assertFalse(result["sandbox_isolated"])

    @unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("bwrap"), "Bubblewrap unavailable")
    def test_hardened_python_execution_runs_inside_namespace(self) -> None:
        result = run_python_sandbox("print('BWRAP_RUNTIME_PASS')", isolation_mode="hardened")
        self.assertTrue(result["ok"], result.get("stderr"))
        self.assertTrue(result["os_sandboxed"])
        self.assertEqual(result["isolation_level"], "os_namespace_bubblewrap")
        self.assertEqual(result["stdout"], "BWRAP_RUNTIME_PASS")

    @unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("bwrap"), "Bubblewrap unavailable")
    def test_namespace_hides_host_credentials_and_disables_network(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            script = (
                "import os, socket\n"
                "assert not os.path.exists('/etc/passwd'), 'host /etc leaked'\n"
                "assert not os.path.exists('/root/.ssh'), 'host root leaked'\n"
                "assert not os.path.exists('/home'), 'host home leaked'\n"
                "open('/workspace/write_probe', 'w').write('ok')\n"
                "s = socket.socket(); s.settimeout(0.5)\n"
                "try:\n"
                "    s.connect(('1.1.1.1', 53))\n"
                "except OSError:\n"
                "    print('FILESYSTEM_AND_NETWORK_BOUNDARY_PASS')\n"
                "else:\n"
                "    raise SystemExit('network unexpectedly reachable')\n"
                "finally:\n"
                "    s.close()\n"
            )
            argv = build_bubblewrap_argv([sys.executable, "-I", "-c", script], workspace)
            proc = subprocess.run(argv, capture_output=True, text=True, timeout=8)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("FILESYSTEM_AND_NETWORK_BOUNDARY_PASS", proc.stdout)
            self.assertEqual((workspace / "write_probe").read_text(encoding="utf-8"), "ok")


if __name__ == "__main__":
    unittest.main()
