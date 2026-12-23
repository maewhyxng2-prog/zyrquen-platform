"""Fail-closed preflight for isolated test execution.

This module does not execute project tests. Finding a runtime executable
is not proof that the runtime is securely configured.
"""
import shutil


FORMAT = "zyrquen.miner.sandbox_preflight.v1"

SECURE_RUNTIME_CANDIDATES = ("docker", "podman", "bwrap")
UNSUPPORTED_RUNTIME_CANDIDATES = ("proot",)


def inspect_sandbox_runtimes(which=shutil.which):
    available = {
        name: which(name)
        for name in SECURE_RUNTIME_CANDIDATES + UNSUPPORTED_RUNTIME_CANDIDATES
    }

    secure_found = {
        name: path
        for name, path in available.items()
        if name in SECURE_RUNTIME_CANDIDATES and path
    }
    unsupported_found = {
        name: path
        for name, path in available.items()
        if name in UNSUPPORTED_RUNTIME_CANDIDATES and path
    }

    if not secure_found:
        reason = "No supported isolation runtime found"
    else:
        reason = (
            "Runtime detected, but hardened execution backend and policy "
            "have not been configured"
        )

    return {
        "format": FORMAT,
        "status": "BLOCKED",
        "execution_allowed": False,
        "tests_executed": False,
        "repair_correctness_verified": False,
        "secure_runtime_candidates": secure_found,
        "unsupported_runtime_candidates": unsupported_found,
        "reason": reason,
    }
