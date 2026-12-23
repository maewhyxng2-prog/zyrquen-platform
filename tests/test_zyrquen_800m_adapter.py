"""Unit & contract tests for the fail-closed ZYRQUEN 800M Adapter."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

PYTHON_CORE = Path(__file__).resolve().parent.parent
if str(PYTHON_CORE) not in sys.path:
    sys.path.insert(0, str(PYTHON_CORE))

from tool_center import get_tool_center_registry  # noqa: E402
from zyrquen_800m.adapter import (  # noqa: E402
    EXPECTED_PARAMETER_COUNT,
    Zyrquen800MAdapter,
    decode_utf8_bytes,
    encode_utf8_bytes,
    probe_800m_runtime_status,
    validate_patch_proposal,
    validate_plan_proposal,
)


class Zyrquen800MAdapterTests(unittest.TestCase):
    def test_status_reports_honest_not_ready_when_checkpoint_missing(self) -> None:
        status = probe_800m_runtime_status(Path("/nonexistent/zyrquen_800m_repair.pt"))
        self.assertTrue(status["ok"])
        self.assertEqual(status["parameter_count"], EXPECTED_PARAMETER_COUNT)
        self.assertFalse(status["weights_ready"])
        self.assertFalse(status["connected_to_orchestrator"])
        self.assertEqual(status["adapter_status"], "NOT_READY")
        self.assertIn("CHECKPOINT_MISSING", status["blockers"])
        self.assertFalse(status["external_models_used"])

    def test_adapter_fails_closed_without_loaded_model(self) -> None:
        adapter = Zyrquen800MAdapter(checkpoint_path="/nonexistent/model.pt")
        load_res = adapter.load_checkpoint()
        self.assertFalse(load_res["ok"])
        self.assertEqual(load_res["status"], "NOT_READY")

        plan_res = adapter.propose_plan("สร้างโปรเจกต์ Python", allowed_capabilities={"development.app_builder"})
        self.assertFalse(plan_res["ok"])
        self.assertEqual(plan_res["steps"], [])

        patch_res = adapter.propose_patch(goal="fix bug", file_path="app.py", source="x = 1\n")
        self.assertFalse(patch_res["ok"])

    def test_byte_roundtrip_thai_and_code(self) -> None:
        sample = "def greet():\n    return 'สวัสดี ZYRQUEN Ω∞'\n"
        ids = encode_utf8_bytes(sample, add_eos=True)
        self.assertEqual(decode_utf8_bytes(ids), sample)

    def test_plan_validator_accepts_valid_dag_and_blocks_shell_or_unregistered(self) -> None:
        reg = get_tool_center_registry()
        allowed = set(reg.list_capability_ids())

        good_plan = json.dumps({
            "summary": "Build and verify app",
            "steps": [
                {"step_id": "s1", "capability_id": "development.app_builder", "input": {}, "depends_on": []},
                {"step_id": "s2", "capability_id": "development.real_build_runner", "input": {}, "depends_on": ["s1"]},
            ],
        })
        res_ok = validate_plan_proposal(f"```json\n{good_plan}\n```", allowed_capabilities=allowed)
        self.assertTrue(res_ok["ok"])
        self.assertEqual(len(res_ok["steps"]), 2)

        bad_shell = json.dumps({
            "steps": [{"step_id": "s1", "capability_id": "system.bash_shell", "input": {}, "depends_on": []}]
        })
        res_shell = validate_plan_proposal(bad_shell, allowed_capabilities=allowed)
        self.assertFalse(res_shell["ok"])
        self.assertEqual(res_shell["error_code"], "FORBIDDEN_CAPABILITY")

        bad_unknown = json.dumps({
            "steps": [{"step_id": "s1", "capability_id": "fake.magic_tool", "input": {}, "depends_on": []}]
        })
        res_unknown = validate_plan_proposal(bad_unknown, allowed_capabilities=allowed)
        self.assertFalse(res_unknown["ok"])
        self.assertEqual(res_unknown["error_code"], "UNREGISTERED_CAPABILITY")

    def test_patch_validator_checks_path_safety_and_ast_syntax(self) -> None:
        self.assertFalse(validate_patch_proposal(file_path="../escape.py", proposed_source="x = 1")["ok"])
        self.assertFalse(validate_patch_proposal(file_path="/etc/passwd", proposed_source="x = 1")["ok"])
        self.assertEqual(
            validate_patch_proposal(file_path="app.py", proposed_source="def broken(:\n")["error_code"],
            "SYNTAX_ERROR",
        )
        good = validate_patch_proposal(file_path="pkg/main.py", proposed_source="def add(a, b):\n    return a + b\n")
        self.assertTrue(good["ok"])
        self.assertEqual(good["file_path"], "pkg/main.py")

    def test_adapter_with_injected_generator_and_sha256_check(self) -> None:
        reg = get_tool_center_registry()
        allowed = set(reg.list_capability_ids())
        adapter = Zyrquen800MAdapter(
            generate_fn=lambda prompt, _n: (
                json.dumps({
                    "summary": "Verify code",
                    "steps": [{"step_id": "analyze", "capability_id": "development.code_analysis", "input": {}, "depends_on": []}],
                })
                if prompt.startswith("PLAN_JSON")
                else "def ok():\n    return True\n"
            )
        )
        plan = adapter.propose_plan("ตรวจโค้ด", allowed_capabilities=allowed)
        self.assertTrue(plan["ok"])
        patch = adapter.propose_patch(goal="add ok", file_path="mod.py", source="pass\n")
        self.assertTrue(patch["ok"])

        summary = adapter.format_structured_response("ตรวจโค้ด", {"status": "SUCCESS", "steps": [{"status": "SUCCESS"}]})
        self.assertTrue(summary["ok"])
        self.assertIn("1/1", summary["summary_th"])

        with tempfile.NamedTemporaryFile(suffix=".pt") as tmp:
            tmp.write(b"fake-bytes")
            tmp.flush()
            real_sha = hashlib.sha256(b"fake-bytes").hexdigest()
            mismatch = probe_800m_runtime_status(tmp.name, expected_sha256="0" * 64)
            self.assertEqual(mismatch["checkpoint_sha256"], real_sha)
            self.assertFalse(mismatch["checkpoint_sha256_match"])
            self.assertIn("CHECKPOINT_SHA256_MISMATCH", mismatch["blockers"])


if __name__ == "__main__":
    unittest.main()
