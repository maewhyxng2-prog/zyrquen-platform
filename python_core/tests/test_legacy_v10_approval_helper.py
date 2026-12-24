"""Security regression: the historical V10 helper must never approve a Tier-2 ticket."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
APPROVAL_HELPER = REPO_ROOT / "tools" / "training" / "approve_v10.py"


def test_legacy_v10_approval_helper_fails_closed_without_side_effects() -> None:
    source = APPROVAL_HELPER.read_text(encoding="utf-8")
    assert "development-secret-key" not in source
    assert "CentralWorkflowOrchestrator" not in source
    assert "decide_approval" not in source

    with tempfile.TemporaryDirectory(prefix="zyrquen-legacy-approval-") as tmp:
        result = subprocess.run(
            [sys.executable, str(APPROVAL_HELPER)],
            cwd=tmp,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        assert result.returncode == 3
        assert "BLOCKED: LEGACY_V10_APPROVAL_HELPER_DISABLED" in result.stderr
        assert not (Path(tmp) / "workflow.db").exists()
