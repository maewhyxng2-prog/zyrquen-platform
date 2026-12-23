from zyrquen_autonomous_miner.sandbox_preflight import (
    FORMAT,
    inspect_sandbox_runtimes,
)


def test_real_runtime_detection_fails_closed():
    result = inspect_sandbox_runtimes()

    assert result["format"] == FORMAT
    assert result["status"] == "BLOCKED"
    assert result["execution_allowed"] is False
    assert result["tests_executed"] is False
    assert result["repair_correctness_verified"] is False


def test_real_proot_is_not_accepted_as_secure_runtime():
    result = inspect_sandbox_runtimes()

    import shutil
    if shutil.which("proot"):
        assert "proot" in result["unsupported_runtime_candidates"]
    assert "proot" not in result["secure_runtime_candidates"]
    assert result["execution_allowed"] is False


def test_detected_runtime_never_enables_unconfigured_execution():
    result = inspect_sandbox_runtimes()

    assert result["status"] == "BLOCKED"
    assert result["execution_allowed"] is False
    assert result["repair_correctness_verified"] is False
