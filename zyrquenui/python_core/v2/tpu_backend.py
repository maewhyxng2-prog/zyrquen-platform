"""Device resolution, diagnostics, and synchronization helpers for ZYRQUEN V2.

Supports Google Colab TorchTPU (`torch.tpu` / `torch_tpu`), PyTorch XLA
(`torch_xla`), CUDA GPU (T4 / L4 / A100), Apple MPS, and CPU fallback without
requiring external packages.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any, Dict, List, Optional


def _import_torch() -> Any:
    import torch

    return torch


def resolve_torch_device(
    explicit_device: Optional[Any] = None,
    *,
    prefer_tpu: bool = True,
    prefer_gpu: bool = True,
) -> Any:
    torch = _import_torch()
    if explicit_device is not None:
        return (
            torch.device(explicit_device)
            if isinstance(explicit_device, str)
            else explicit_device
        )

    if prefer_tpu:
        # 1. Colab TorchTPU (PyTorch 2.14+ native torch.tpu)
        torch_tpu = getattr(torch, "tpu", None)
        if torch_tpu is not None and callable(getattr(torch_tpu, "is_available", None)):
            if torch_tpu.is_available():
                return torch.device("tpu")

        # 2. Standalone torch_tpu plugin if present
        try:
            import torch_tpu  # type: ignore  # noqa: F401

            if hasattr(torch, "tpu") and torch.tpu.is_available():
                return torch.device("tpu")
        except Exception:
            pass

        # 3. PyTorch XLA (legacy / PJRT TPU)
        try:
            import torch_xla.core.xla_model as xm  # type: ignore

            return xm.xla_device()
        except Exception:
            pass

    if prefer_gpu:
        cuda = getattr(torch, "cuda", None)
        if cuda is not None and callable(getattr(cuda, "is_available", None)) and cuda.is_available():
            return torch.device("cuda")
        backends = getattr(torch, "backends", None)
        mps = getattr(backends, "mps", None) if backends is not None else None
        if mps is not None and callable(getattr(mps, "is_available", None)) and mps.is_available():
            return torch.device("mps")

    return torch.device("cpu")


def is_tpu_device(device: Any) -> bool:
    label = str(device).lower()
    return label.startswith("tpu") or label.startswith("xla")


def is_gpu_device(device: Any) -> bool:
    label = str(device).lower()
    return label.startswith("cuda") or label.startswith("mps")


def detect_xla_availability() -> Dict[str, Any]:
    """Inspect PyTorch XLA (`torch.xla`, `torch.tpu`, and `torch_xla`) availability safely."""
    result: Dict[str, Any] = {
        "xla_available": False,
        "xla_device": None,
        "xla_source": None,
    }
    try:
        torch = _import_torch()
    except ImportError:
        return result

    # 1. Native torch.xla namespace (if present in runtime / PyTorch XLA integration)
    torch_xla_ns = getattr(torch, "xla", None)
    if torch_xla_ns is not None:
        is_avail = getattr(torch_xla_ns, "is_available", None)
        xla_dev_fn = getattr(torch_xla_ns, "xla_device", None) or getattr(torch_xla_ns, "device", None)
        try:
            if callable(is_avail) and bool(is_avail()):
                dev = xla_dev_fn() if callable(xla_dev_fn) else torch.device("xla:0")
                return {"xla_available": True, "xla_device": dev, "xla_source": "torch.xla"}
            if not callable(is_avail) and callable(xla_dev_fn):
                dev = xla_dev_fn()
                if dev is not None and is_tpu_device(dev):
                    return {"xla_available": True, "xla_device": dev, "xla_source": "torch.xla"}
        except Exception:
            pass

    # 2. Colab TorchTPU (PyTorch 2.14+ native torch.tpu or torch_tpu plugin)
    torch_tpu = getattr(torch, "tpu", None)
    if torch_tpu is None:
        try:
            import torch_tpu as _torch_tpu  # type: ignore  # noqa: F401

            torch_tpu = getattr(torch, "tpu", None)
        except Exception:
            torch_tpu = None
    if torch_tpu is not None and callable(getattr(torch_tpu, "is_available", None)):
        try:
            if torch_tpu.is_available():
                return {
                    "xla_available": True,
                    "xla_device": torch.device("tpu"),
                    "xla_source": "torch.tpu",
                }
        except Exception:
            pass

    # 3. Legacy / PJRT torch_xla
    try:
        import torch_xla.runtime as xr  # type: ignore

        if int(xr.global_device_count()) > 0:
            import torch_xla.core.xla_model as xm  # type: ignore

            return {
                "xla_available": True,
                "xla_device": xm.xla_device(),
                "xla_source": "torch_xla",
            }
    except Exception:
        pass

    try:
        import torch_xla.core.xla_model as xm  # type: ignore

        dev = xm.xla_device()
        if is_tpu_device(dev):
            return {"xla_available": True, "xla_device": dev, "xla_source": "torch_xla"}
    except Exception:
        pass

    return result


_GPU_MASK_VALUES = frozenset({"", "-1", "void", "none", "nodevfiles"})


def configure_cuda_environment(
    requested_backend: Optional[str] = None,
    explicit_device: Optional[Any] = None,
    *,
    force_defaults: bool = False,
) -> Dict[str, Any]:
    """Ensure CUDA/GPU environment variables are verified and configured before PyTorch initializes.

    Must remain pure-stdlib (must NOT import torch) so callers can run it prior to `import torch`.
    """
    mode = (requested_backend or "auto").lower().strip()
    if mode == "pytorch":
        mode = "torch"

    explicit_dev_str = str(explicit_device).strip().lower() if explicit_device is not None else ""
    explicit_cpu_only = mode == "pure" or explicit_dev_str == "cpu"

    cuda_visible_raw = os.environ.get("CUDA_VISIBLE_DEVICES")
    gpu_masked_by_env = (
        cuda_visible_raw is not None
        and cuda_visible_raw.strip().lower() in _GPU_MASK_VALUES
    )

    applied_defaults: List[str] = []
    if not explicit_cpu_only:
        defaults = {
            "CUDA_DEVICE_ORDER": "PCI_BUS_ID",
            "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
            "CUDA_MODULE_LOADING": "LAZY",
        }
        for key, value in defaults.items():
            if force_defaults or key not in os.environ or not os.environ[key].strip():
                os.environ[key] = value
                applied_defaults.append(key)

    return {
        "mode": mode,
        "explicit_cpu_only": explicit_cpu_only,
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "cuda_device_order": os.environ.get("CUDA_DEVICE_ORDER"),
        "pytorch_cuda_alloc_conf": os.environ.get("PYTORCH_CUDA_ALLOC_CONF"),
        "cuda_module_loading": os.environ.get("CUDA_MODULE_LOADING"),
        "gpu_masked_by_env": gpu_masked_by_env,
        "applied_defaults": applied_defaults,
    }


def verify_backend_setting(
    requested_backend: Optional[str] = None,
    detected: Optional[Dict[str, Any]] = None,
    cuda_env: Optional[Dict[str, Any]] = None,
    *,
    require_cuda: bool = False,
) -> Dict[str, Any]:
    """Verify `--backend` configuration and CUDA visibility/environment consistency."""
    mode = (requested_backend or "auto").lower().strip()
    if mode == "pytorch":
        mode = "torch"
    if mode not in ("auto", "cuda", "torch", "pure"):
        raise ValueError(f"Unsupported backend={requested_backend!r}; choose auto|cuda|torch|pure")

    det = detected if detected is not None else detect_training_backend(requested_backend=mode)
    env_state = cuda_env if cuda_env is not None else configure_cuda_environment(requested_backend=mode)
    resolved_backend = str(det.get("backend", "pure"))
    cuda_available = bool(det.get("cuda_available"))
    gpu_masked = bool(env_state.get("gpu_masked_by_env"))

    if mode == "pure" and require_cuda:
        raise RuntimeError(
            "Incompatible flags: --backend pure cannot be combined with --require-cuda."
        )

    if require_cuda and resolved_backend != "cuda":
        if gpu_masked:
            raise RuntimeError(
                f"CUDA GPU required, but CUDA_VISIBLE_DEVICES={env_state.get('cuda_visible_devices')!r} "
                "hides all GPUs. Unset CUDA_VISIBLE_DEVICES or set it to e.g. '0'."
            )
        if not det.get("torch_available", False):
            raise RuntimeError(
                "CUDA GPU required, but PyTorch ('torch') is not installed in this Python runtime."
            )
        raise RuntimeError(
            f"CUDA GPU required, but resolved backend is '{resolved_backend}' "
            f"(device={det.get('device')}, cuda_available={cuda_available}). "
            "Switch runtime to an NVIDIA GPU (e.g. Colab T4/L4/A100)."
        )

    warning: Optional[str] = None
    if gpu_masked and mode != "pure":
        warning = (
            f"CUDA_VISIBLE_DEVICES={env_state.get('cuda_visible_devices')!r} masks NVIDIA GPUs; "
            "unset or set CUDA_VISIBLE_DEVICES=0 to enable CUDA acceleration."
        )

    return {
        "requested_backend": mode,
        "resolved_backend": resolved_backend,
        "device": str(det.get("device", "pure_python")),
        "is_gpu": resolved_backend == "cuda" or str(det.get("device", "")).lower().startswith("mps"),
        "cuda_available": cuda_available,
        "gpu_masked_by_env": gpu_masked,
        "require_cuda": require_cuda,
        "verified": True,
        "warning": warning,
    }


def detect_training_backend(
    requested_backend: Optional[str] = None,
    explicit_device: Optional[Any] = None,
) -> Dict[str, Any]:
    """Dynamically determine backend ('cuda', 'torch', or 'pure') using torch.cuda and torch.xla checks."""
    mode = (requested_backend or "auto").lower().strip()
    if mode == "pytorch":
        mode = "torch"

    torch_available = False
    cuda_available = False
    mps_available = False
    xla_info: Dict[str, Any] = {"xla_available": False, "xla_device": None, "xla_source": None}
    torch_mod: Any = None

    try:
        torch_mod = _import_torch()
        torch_available = True
        cuda_ns = getattr(torch_mod, "cuda", None)
        if cuda_ns is not None and callable(getattr(cuda_ns, "is_available", None)):
            cuda_available = bool(cuda_ns.is_available())
        xla_info = detect_xla_availability()
        backends = getattr(torch_mod, "backends", None)
        mps_ns = getattr(backends, "mps", None) if backends is not None else None
        if mps_ns is not None and callable(getattr(mps_ns, "is_available", None)):
            mps_available = bool(mps_ns.is_available())
    except ImportError:
        pass

    if mode not in ("auto", "cuda", "torch", "pure"):
        raise ValueError(f"Unsupported backend={requested_backend!r}; choose auto|cuda|torch|pure")

    if mode == "pure":
        return {
            "backend": "pure",
            "torch_device": None,
            "device": "pure_python",
            "detection_source": "explicit_pure",
            "auto_detected": False,
            "torch_available": torch_available,
            "cuda_available": cuda_available,
            "xla_available": bool(xla_info["xla_available"]),
            "mps_available": mps_available,
        }

    if explicit_device is not None:
        if not torch_available:
            raise RuntimeError(
                f"Device '{explicit_device}' requested but PyTorch ('torch') is not installed."
            )
        dev = (
            torch_mod.device(explicit_device)
            if isinstance(explicit_device, str)
            else explicit_device
        )
        if getattr(dev, "type", "") == "cuda" and not cuda_available:
            raise RuntimeError(
                "CUDA device requested but torch.cuda.is_available() is False. "
                "Select a GPU runtime before running on CUDA."
            )
        resolved = "cuda" if getattr(dev, "type", "") == "cuda" else "torch"
        return {
            "backend": resolved,
            "torch_device": dev,
            "device": str(dev),
            "detection_source": "explicit_device",
            "auto_detected": False,
            "torch_available": torch_available,
            "cuda_available": cuda_available,
            "xla_available": bool(xla_info["xla_available"]),
            "mps_available": mps_available,
        }

    if mode == "cuda":
        if not torch_available or not cuda_available:
            raise RuntimeError(
                "CUDA backend requested but torch.cuda.is_available() is False."
            )
        dev = torch_mod.device("cuda:0")
        return {
            "backend": "cuda",
            "torch_device": dev,
            "device": str(dev),
            "detection_source": "explicit_cuda",
            "auto_detected": False,
            "torch_available": torch_available,
            "cuda_available": cuda_available,
            "xla_available": bool(xla_info["xla_available"]),
            "mps_available": mps_available,
        }

    if mode == "torch":
        if not torch_available:
            raise RuntimeError(
                "PyTorch backend requested but PyTorch ('torch') is not installed."
            )
        if cuda_available:
            dev = torch_mod.device("cuda:0")
            return {
                "backend": "cuda",
                "torch_device": dev,
                "device": str(dev),
                "detection_source": "torch.cuda.is_available()",
                "auto_detected": True,
                "torch_available": torch_available,
                "cuda_available": cuda_available,
                "xla_available": bool(xla_info["xla_available"]),
                "mps_available": mps_available,
            }
        if xla_info["xla_available"] and xla_info["xla_device"] is not None:
            dev = xla_info["xla_device"]
            return {
                "backend": "torch",
                "torch_device": dev,
                "device": str(dev),
                "detection_source": str(xla_info["xla_source"] or "torch.xla"),
                "auto_detected": True,
                "torch_available": torch_available,
                "cuda_available": cuda_available,
                "xla_available": True,
                "mps_available": mps_available,
            }
        dev = torch_mod.device("mps") if mps_available else torch_mod.device("cpu")
        return {
            "backend": "torch",
            "torch_device": dev,
            "device": str(dev),
            "detection_source": "torch.backends.mps" if mps_available else "torch_cpu",
            "auto_detected": False,
            "torch_available": torch_available,
            "cuda_available": cuda_available,
            "xla_available": bool(xla_info["xla_available"]),
            "mps_available": mps_available,
        }

    # Dynamic auto-detection via torch.cuda.is_available() and torch.xla / torch_xla checks
    if cuda_available:
        dev = torch_mod.device("cuda:0")
        return {
            "backend": "cuda",
            "torch_device": dev,
            "device": str(dev),
            "detection_source": "torch.cuda.is_available()",
            "auto_detected": True,
            "torch_available": torch_available,
            "cuda_available": True,
            "xla_available": bool(xla_info["xla_available"]),
            "mps_available": mps_available,
        }

    if xla_info["xla_available"] and xla_info["xla_device"] is not None:
        dev = xla_info["xla_device"]
        return {
            "backend": "torch",
            "torch_device": dev,
            "device": str(dev),
            "detection_source": str(xla_info["xla_source"] or "torch.xla"),
            "auto_detected": True,
            "torch_available": torch_available,
            "cuda_available": False,
            "xla_available": True,
            "mps_available": mps_available,
        }

    if mps_available:
        dev = torch_mod.device("mps")
        return {
            "backend": "torch",
            "torch_device": dev,
            "device": str(dev),
            "detection_source": "torch.backends.mps",
            "auto_detected": True,
            "torch_available": torch_available,
            "cuda_available": False,
            "xla_available": False,
            "mps_available": True,
        }

    return {
        "backend": "pure",
        "torch_device": None,
        "device": "pure_python",
        "detection_source": "pure_fallback",
        "auto_detected": True,
        "torch_available": torch_available,
        "cuda_available": False,
        "xla_available": False,
        "mps_available": False,
    }


def configure_gpu_precision(device: Any) -> str:
    """Enable safe TF32 acceleration on supported CUDA GPUs and return precision mode."""
    label = str(device).lower()
    if not label.startswith("cuda"):
        if is_tpu_device(device):
            return "tpu"
        if label.startswith("mps"):
            return "mps"
        return "cpu"

    try:
        torch = _import_torch()
        backends = getattr(torch, "backends", None)
        cuda_be = getattr(backends, "cuda", None)
        cudnn_be = getattr(backends, "cudnn", None)
        if cuda_be is not None and hasattr(cuda_be, "matmul"):
            cuda_be.matmul.allow_tf32 = True
        if cudnn_be is not None:
            if hasattr(cudnn_be, "allow_tf32"):
                cudnn_be.allow_tf32 = True
            if hasattr(cudnn_be, "benchmark"):
                cudnn_be.benchmark = True
        set_matmul_prec = getattr(torch, "set_float32_matmul_precision", None)
        if callable(set_matmul_prec):
            set_matmul_prec("high")
        bf16_fn = getattr(getattr(torch, "cuda", None), "is_bf16_supported", None)
        if callable(bf16_fn) and bf16_fn():
            return "cuda-tf32-bf16"
    except Exception:
        pass
    return "cuda-fp16"


def tpu_sync_step(device: Any) -> None:
    label = str(device).lower()
    if label.startswith("tpu"):
        torch = _import_torch()
        torch_tpu = getattr(torch, "tpu", None)
        if torch_tpu is not None and callable(getattr(torch_tpu, "synchronize", None)):
            torch_tpu.synchronize()
        return
    if label.startswith("xla"):
        try:
            import torch_xla.core.xla_model as xm  # type: ignore

            xm.mark_step()
        except Exception:
            pass


def accelerator_sync_step(device: Any, *, sync_cuda: bool = False) -> None:
    """Synchronize TPU/XLA steps (and optionally CUDA kernels) safely."""
    if is_tpu_device(device):
        tpu_sync_step(device)
        return
    if sync_cuda and str(device).lower().startswith("cuda"):
        try:
            torch = _import_torch()
            cuda = getattr(torch, "cuda", None)
            if cuda is not None and callable(getattr(cuda, "synchronize", None)):
                cuda.synchronize()
        except Exception:
            pass


def _parse_optional_float(raw: str) -> Optional[float]:
    token = raw.strip()
    if not token or token.upper() in ("N/A", "[N/A]", "NONE", "UNKNOWN"):
        return None
    try:
        return float(token)
    except ValueError:
        return None


def probe_nvidia_smi() -> List[Dict[str, Any]]:
    """Query `nvidia-smi` if installed so GPU visibility and thermal metrics are surfaced."""
    if shutil.which("nvidia-smi") is None:
        return []
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=index,name,memory.total,memory.used,temperature.gpu,utilization.gpu,power.draw,driver_version",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        gpus: List[Dict[str, Any]] = []
        for line in proc.stdout.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 8:
                mem_total = _parse_optional_float(parts[2])
                mem_used = _parse_optional_float(parts[3])
                temp_c = _parse_optional_float(parts[4])
                util_pct = _parse_optional_float(parts[5])
                power_w = _parse_optional_float(parts[6])
                gpus.append(
                    {
                        "index": int(parts[0]) if parts[0].isdigit() else parts[0],
                        "name": parts[1],
                        "memory_total_mb": int(mem_total) if mem_total is not None else parts[2],
                        "memory_used_mb": int(mem_used) if mem_used is not None else None,
                        "temperature_c": temp_c,
                        "utilization_pct": util_pct,
                        "power_watts": power_w,
                        "driver_version": parts[7],
                    }
                )
            elif len(parts) >= 4:
                gpus.append(
                    {
                        "index": int(parts[0]) if parts[0].isdigit() else parts[0],
                        "name": parts[1],
                        "memory_total_mb": int(parts[2]) if parts[2].isdigit() else parts[2],
                        "driver_version": parts[3],
                    }
                )
        return gpus
    except Exception:
        return []


def get_gpu_diagnostics() -> Dict[str, Any]:
    """Return full CUDA/MPS GPU diagnostics without assuming CUDA build of PyTorch."""
    info: Dict[str, Any] = {
        "torch_installed": False,
        "torch_version": None,
        "torch_cuda_build": None,
        "cuda_available": False,
        "mps_available": False,
        "device_count": 0,
        "devices": [],
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "nvidia_smi_gpus": probe_nvidia_smi(),
        "gpu_visible_to_torch": False,
        "precision_mode": "cpu",
    }
    try:
        torch = _import_torch()
        info["torch_installed"] = True
        info["torch_version"] = str(getattr(torch, "__version__", "unknown"))
        ver_ns = getattr(torch, "version", None)
        info["torch_cuda_build"] = getattr(ver_ns, "cuda", None) if ver_ns is not None else None

        cuda = getattr(torch, "cuda", None)
        if cuda is not None and callable(getattr(cuda, "is_available", None)) and cuda.is_available():
            count = int(cuda.device_count()) if callable(getattr(cuda, "device_count", None)) else 1
            info["cuda_available"] = True
            info["device_count"] = count
            info["gpu_visible_to_torch"] = count > 0
            dev_list: List[Dict[str, Any]] = []
            for idx in range(count):
                name = str(cuda.get_device_name(idx)) if callable(getattr(cuda, "get_device_name", None)) else f"cuda:{idx}"
                mem_gb: Optional[float] = None
                cap: Optional[str] = None
                if callable(getattr(cuda, "get_device_properties", None)):
                    try:
                        props = cuda.get_device_properties(idx)
                        total_mem = getattr(props, "total_memory", None)
                        if isinstance(total_mem, (int, float)):
                            mem_gb = round(float(total_mem) / (1024.0 ** 3), 2)
                        major = getattr(props, "major", None)
                        minor = getattr(props, "minor", None)
                        if major is not None and minor is not None:
                            cap = f"{major}.{minor}"
                    except Exception:
                        pass
                dev_list.append(
                    {
                        "index": idx,
                        "name": name,
                        "vram_gb": mem_gb,
                        "compute_capability": cap,
                    }
                )
            info["devices"] = dev_list
            info["precision_mode"] = configure_gpu_precision("cuda")
            return info

        backends = getattr(torch, "backends", None)
        mps = getattr(backends, "mps", None) if backends is not None else None
        if mps is not None and callable(getattr(mps, "is_available", None)) and mps.is_available():
            info["mps_available"] = True
            info["device_count"] = 1
            info["gpu_visible_to_torch"] = True
            info["devices"] = [{"index": 0, "name": "Apple MPS", "vram_gb": None, "compute_capability": None}]
            info["precision_mode"] = "mps"
    except ImportError:
        pass
    return info


def state_dict_to_cpu(state: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in state.items():
        out[k] = v.detach().cpu() if hasattr(v, "detach") else v
    return out
