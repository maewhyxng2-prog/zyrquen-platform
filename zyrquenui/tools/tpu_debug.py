#!/usr/bin/env python3
"""Authoritative TPU visibility debugger for Python (`jax.devices()`, `torch_xla`, `torch.tpu`).

Unlike environment-variable-only checks (`COLAB_TPU_ADDR`, `PJRT_DEVICE`), this tool
explicitly imports and queries `jax.devices()`, `torch_xla`, and `torch.tpu` to verify
whether a TPU device is actually visible to the running Python interpreter.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


def _probe_device_nodes() -> List[str]:
    dev_dir = Path("/dev")
    if not dev_dir.is_dir():
        return []
    nodes: List[str] = []
    for pattern in ("accel*", "vfio/*"):
        for match in sorted(dev_dir.glob(pattern)):
            nodes.append(str(match))
    return nodes


def check_jax_tpu() -> Dict[str, Any]:
    """Explicitly check `import jax` and `jax.devices()` for real TPU device visibility."""
    result: Dict[str, Any] = {
        "installed": False,
        "version": None,
        "default_backend": None,
        "devices": [],
        "tpu_devices": [],
        "tpu_visible": False,
        "error": None,
    }
    try:
        import jax  # type: ignore

        result["installed"] = True
        result["version"] = str(getattr(jax, "__version__", "unknown"))
        try:
            result["default_backend"] = str(jax.default_backend())
        except Exception as exc:
            result["default_backend"] = f"error: {type(exc).__name__}: {exc}"

        try:
            devs = list(jax.devices())
            result["devices"] = [
                {
                    "repr": str(d),
                    "platform": str(getattr(d, "platform", "")),
                    "device_kind": str(getattr(d, "device_kind", "")),
                }
                for d in devs
            ]
            tpu_devs = [
                d
                for d in devs
                if str(getattr(d, "platform", "")).lower() == "tpu"
                or "tpu" in str(getattr(d, "device_kind", "")).lower()
                or "tpu" in str(d).lower()
            ]
            result["tpu_devices"] = [str(d) for d in tpu_devs]
            result["tpu_visible"] = len(tpu_devs) > 0
        except Exception as exc:
            result["error"] = f"jax.devices() failed: {type(exc).__name__}: {exc}"
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def check_torch_and_xla() -> Dict[str, Any]:
    """Explicitly inspect `torch`, `torch.tpu` / `torch_tpu`, and `torch_xla` status."""
    result: Dict[str, Any] = {
        "torch_installed": False,
        "torch_version": None,
        "cuda_available": False,
        "torch_tpu_present": False,
        "torch_tpu_available": False,
        "torch_tpu_device_count": 0,
        "torch_tpu_error": None,
        "torch_xla_installed": False,
        "torch_xla_version": None,
        "xla_runtime_device_type": None,
        "xla_runtime_device_count": 0,
        "xla_model_device": None,
        "xla_supported_devices": [],
        "torch_xla_tpu_visible": False,
        "torch_xla_error": None,
    }

    try:
        import torch  # type: ignore

        result["torch_installed"] = True
        result["torch_version"] = str(getattr(torch, "__version__", "unknown"))
        try:
            result["cuda_available"] = bool(torch.cuda.is_available())
        except Exception:
            result["cuda_available"] = False

        # TorchTPU (PyTorch 2.14+ native torch.tpu or standalone torch_tpu)
        torch_tpu = getattr(torch, "tpu", None)
        if torch_tpu is None:
            try:
                import torch_tpu as _torch_tpu  # type: ignore  # noqa: F401

                torch_tpu = getattr(torch, "tpu", None)
            except Exception as exc:
                result["torch_tpu_error"] = f"{type(exc).__name__}: {exc}"
                torch_tpu = None

        if torch_tpu is not None:
            result["torch_tpu_present"] = True
            try:
                is_avail = callable(getattr(torch_tpu, "is_available", None)) and bool(
                    torch_tpu.is_available()
                )
                result["torch_tpu_available"] = is_avail
                if is_avail and callable(getattr(torch_tpu, "device_count", None)):
                    result["torch_tpu_device_count"] = int(torch_tpu.device_count())
                elif is_avail:
                    result["torch_tpu_device_count"] = 1
            except Exception as exc:
                result["torch_tpu_error"] = f"{type(exc).__name__}: {exc}"
    except Exception as exc:
        result["torch_tpu_error"] = result["torch_tpu_error"] or f"{type(exc).__name__}: {exc}"

    # Explicit torch_xla status check (even if torch_tpu is absent or CPU torch is active)
    xla_errors: List[str] = []
    try:
        import torch_xla  # type: ignore

        result["torch_xla_installed"] = True
        result["torch_xla_version"] = str(getattr(torch_xla, "__version__", "unknown"))
    except Exception as exc:
        xla_errors.append(f"import torch_xla: {type(exc).__name__}: {exc}")

    try:
        import torch_xla.runtime as xr  # type: ignore

        result["torch_xla_installed"] = True
        dev_type = str(xr.device_type())
        dev_count = int(xr.global_device_count())
        result["xla_runtime_device_type"] = dev_type
        result["xla_runtime_device_count"] = dev_count
        if dev_count > 0 and dev_type.upper() == "TPU":
            result["torch_xla_tpu_visible"] = True
    except Exception as exc:
        xla_errors.append(f"torch_xla.runtime: {type(exc).__name__}: {exc}")

    try:
        import torch_xla.core.xla_model as xm  # type: ignore

        result["torch_xla_installed"] = True
        dev = xm.xla_device()
        result["xla_model_device"] = str(dev)
        if callable(getattr(xm, "get_xla_supported_devices", None)):
            supported = [str(d) for d in xm.get_xla_supported_devices()]
            result["xla_supported_devices"] = supported
        dev_str = str(dev).lower()
        dev_type_upper = str(result["xla_runtime_device_type"] or "").upper()
        if "tpu" in dev_str or (
            "xla" in dev_str and dev_type_upper not in ("CPU", "CUDA", "GPU")
        ):
            # Only mark TPU visible if runtime is not explicitly CPU-only XLA
            if dev_type_upper == "TPU" or any("tpu" in s.lower() for s in result["xla_supported_devices"]):
                result["torch_xla_tpu_visible"] = True
    except Exception as exc:
        xla_errors.append(f"torch_xla.core.xla_model: {type(exc).__name__}: {exc}")

    if xla_errors and not result["torch_xla_tpu_visible"]:
        result["torch_xla_error"] = " | ".join(xla_errors)

    return result


def check_env_and_device_nodes() -> Dict[str, Any]:
    """Read environment variables & /dev nodes purely as secondary diagnostic hints."""
    env_vars = {
        key: os.environ.get(key)
        for key in (
            "COLAB_TPU_ADDR",
            "TPU_NAME",
            "PJRT_DEVICE",
            "TPU_ACCELERATOR_TYPE",
            "ACCELERATOR_TYPE",
            "XRT_TPU_CONFIG",
            "JAX_PLATFORMS",
        )
    }
    device_nodes = _probe_device_nodes()
    env_hints_tpu = bool(
        env_vars.get("COLAB_TPU_ADDR")
        or env_vars.get("TPU_NAME")
        or env_vars.get("XRT_TPU_CONFIG")
        or str(env_vars.get("PJRT_DEVICE") or "").upper() == "TPU"
        or device_nodes
    )
    return {
        "env": env_vars,
        "device_nodes": device_nodes,
        "env_hints_tpu": env_hints_tpu,
    }


def diagnose_tpu_visibility() -> Dict[str, Any]:
    """Confirm whether a TPU device is actually visible to Python (`jax.devices()` / `torch_xla` / `torch.tpu`)."""
    jax_info = check_jax_tpu()
    torch_info = check_torch_and_xla()
    secondary = check_env_and_device_nodes()

    visible_backends: List[str] = []
    if jax_info["tpu_visible"]:
        visible_backends.append("jax")
    if torch_info["torch_tpu_available"]:
        visible_backends.append("torch.tpu")
    if torch_info["torch_xla_tpu_visible"]:
        visible_backends.append("torch_xla")

    tpu_visible = len(visible_backends) > 0
    env_mismatch = bool(secondary["env_hints_tpu"] and not tpu_visible)

    if tpu_visible:
        diagnosis = f"TPU IS visible to Python via {', '.join(visible_backends)}."
    elif env_mismatch:
        diagnosis = (
            "ENV/device hints suggest TPU, but neither jax.devices(), torch.tpu, "
            "nor torch_xla can see an active TPU device."
        )
    else:
        diagnosis = (
            "NO TPU device is visible to Python (`jax.devices()`, `torch.tpu`, and "
            "`torch_xla` report 0 TPU devices)."
        )

    return {
        "python_version": sys.version.split()[0],
        "tpu_visible_to_python": tpu_visible,
        "visible_backends": visible_backends,
        "env_hints_tpu": secondary["env_hints_tpu"],
        "env_vs_runtime_mismatch": env_mismatch,
        "diagnosis": diagnosis,
        "jax": jax_info,
        "torch_and_xla": torch_info,
        "secondary_hints": secondary,
    }


def format_tpu_debug_report(report: Dict[str, Any]) -> str:
    jax_info = report["jax"]
    tx = report["torch_and_xla"]
    sec = report["secondary_hints"]

    lines = [
        "=== ZYRQUEN TPU Visibility Debugger ===",
        f"Python               : {report['python_version']}",
        f"TPU visible (Python) : {report['tpu_visible_to_python']} (backends={report['visible_backends'] or 'none'})",
        f"Diagnosis            : {report['diagnosis']}",
        "",
        "--- 1. JAX Check (jax.devices()) ---",
        f"jax installed        : {jax_info['installed']} (version={jax_info['version']})",
        f"jax default_backend  : {jax_info['default_backend']}",
        f"jax devices          : {[d['repr'] for d in jax_info['devices']] if jax_info['devices'] else []}",
        f"jax TPU devices      : {jax_info['tpu_devices']}",
        f"jax TPU visible      : {jax_info['tpu_visible']}",
    ]
    if jax_info.get("error"):
        lines.append(f"jax error            : {jax_info['error']}")

    lines.extend(
        [
            "",
            "--- 2. PyTorch / TorchTPU / torch_xla Check ---",
            f"torch version        : {tx['torch_version'] or 'not installed'}",
            f"torch.tpu present    : {tx['torch_tpu_present']} (available={tx['torch_tpu_available']}, count={tx['torch_tpu_device_count']})",
            f"torch_xla installed  : {tx['torch_xla_installed']} (version={tx['torch_xla_version']})",
            f"xla device_type      : {tx['xla_runtime_device_type']} (global_count={tx['xla_runtime_device_count']})",
            f"xla_model device     : {tx['xla_model_device']}",
            f"xla supported        : {tx['xla_supported_devices']}",
            f"torch_xla TPU visible: {tx['torch_xla_tpu_visible']}",
        ]
    )
    if tx.get("torch_tpu_error"):
        lines.append(f"torch.tpu note       : {tx['torch_tpu_error']}")
    if tx.get("torch_xla_error"):
        lines.append(f"torch_xla error      : {tx['torch_xla_error']}")

    lines.extend(
        [
            "",
            "--- 3. Secondary Env & /dev Hints (Not Authoritative Alone) ---",
            f"env                  : {sec['env']}",
            f"/dev nodes           : {sec['device_nodes']}",
        ]
    )
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check jax.devices(), torch_xla, and torch.tpu to confirm whether a TPU device is actually visible to Python."
    )
    parser.add_argument("--json", action="store_true", help="Print full JSON diagnostic report")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if no TPU device is visible to Python",
    )
    args = parser.parse_args(argv)

    report = diagnose_tpu_visibility()
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_tpu_debug_report(report))

    if args.strict and not report["tpu_visible_to_python"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
