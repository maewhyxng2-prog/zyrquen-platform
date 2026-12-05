from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

PYTHON_CORE = Path(__file__).resolve().parents[1]
REPO_ROOT = PYTHON_CORE.parent
for p in (str(PYTHON_CORE), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools.tpu_probe import detect_runtime_accelerator
from v2 import tpu_backend


class FakeDevice(str):
    pass


class TpuBackendTests(unittest.TestCase):
    def test_resolve_prefers_torch_tpu_when_available(self) -> None:
        fake_tpu = types.SimpleNamespace(
            is_available=lambda: True,
            device_count=lambda: 1,
            synchronize=mock.MagicMock(),
        )
        fake_torch = types.SimpleNamespace(
            tpu=fake_tpu,
            cuda=types.SimpleNamespace(is_available=lambda: False),
            device=lambda name: FakeDevice(name),
        )
        with mock.patch.object(tpu_backend, "_import_torch", return_value=fake_torch):
            dev = tpu_backend.resolve_torch_device()
            self.assertEqual(str(dev), "tpu")
            self.assertTrue(tpu_backend.is_tpu_device(dev))
            tpu_backend.tpu_sync_step(dev)
            fake_tpu.synchronize.assert_called_once()

    def test_resolve_falls_back_to_cuda_then_cpu(self) -> None:
        fake_torch_cuda = types.SimpleNamespace(
            cuda=types.SimpleNamespace(is_available=lambda: True),
            device=lambda name: FakeDevice(name),
        )
        with mock.patch.dict(sys.modules, {"torch_xla": None, "torch_xla.core": None, "torch_xla.core.xla_model": None}):
            with mock.patch.object(tpu_backend, "_import_torch", return_value=fake_torch_cuda):
                dev = tpu_backend.resolve_torch_device()
                self.assertEqual(str(dev), "cuda")
                self.assertFalse(tpu_backend.is_tpu_device(dev))

        fake_torch_cpu = types.SimpleNamespace(
            cuda=types.SimpleNamespace(is_available=lambda: False),
            device=lambda name: FakeDevice(name),
        )
        with mock.patch.dict(sys.modules, {"torch_xla": None, "torch_xla.core": None, "torch_xla.core.xla_model": None}):
            with mock.patch.object(tpu_backend, "_import_torch", return_value=fake_torch_cpu):
                dev = tpu_backend.resolve_torch_device()
                self.assertEqual(str(dev), "cpu")

    def test_resolve_supports_torch_xla_when_tpu_unavailable(self) -> None:
        fake_xm = types.SimpleNamespace(
            xla_device=lambda: FakeDevice("xla:0"),
            mark_step=mock.MagicMock(),
        )
        fake_torch = types.SimpleNamespace(
            cuda=types.SimpleNamespace(is_available=lambda: False),
            device=lambda name: FakeDevice(name),
        )
        fake_torch_xla = types.ModuleType("torch_xla")
        fake_core = types.ModuleType("torch_xla.core")
        fake_core.xla_model = fake_xm
        fake_torch_xla.core = fake_core
        with mock.patch.dict(
            sys.modules,
            {
                "torch_xla": fake_torch_xla,
                "torch_xla.core": fake_core,
                "torch_xla.core.xla_model": fake_xm,
            },
        ):
            with mock.patch.object(tpu_backend, "_import_torch", return_value=fake_torch):
                dev = tpu_backend.resolve_torch_device()
                self.assertEqual(str(dev), "xla:0")
                self.assertTrue(tpu_backend.is_tpu_device(dev))
                tpu_backend.tpu_sync_step(dev)
                fake_xm.mark_step.assert_called_once()

    def test_state_dict_to_cpu_detaches_tensors(self) -> None:
        class FakeTensor:
            def __init__(self, val: int) -> None:
                self.val = val
                self.moved = False

            def detach(self):
                return self

            def cpu(self):
                self.moved = True
                return self

        t = FakeTensor(1)
        out = tpu_backend.state_dict_to_cpu({"w": t, "meta": "ok"})
        self.assertTrue(out["w"].moved)
        self.assertEqual(out["meta"], "ok")

    def test_tpu_suite_pure_native_smoke(self) -> None:
        from tools.tpu_suite import run_pure_native_smoke

        res = run_pure_native_smoke()
        self.assertTrue(res["passed"])
        self.assertEqual(res["global_step"], 2)

    def test_tpu_probe_reports_env_pjrt_tpu(self) -> None:
        with mock.patch.dict("os.environ", {"PJRT_DEVICE": "TPU", "TPU_ACCELERATOR_TYPE": "v5e-1"}, clear=False):
            info = detect_runtime_accelerator()
            self.assertEqual(info["accelerator"], "TPU")
            self.assertEqual(info["tpu_accelerator_type"], "v5e-1")
            self.assertTrue(info["pure_native_v2_ready"])

    def test_tpu_probe_survives_xla_abi_mismatch(self) -> None:
        class BrokenXla(types.ModuleType):
            def __getattr__(self, name: str):
                raise ImportError("_XLAC.cpython-313-x86_64-linux-gnu.so: undefined symbol")

        fake_torch = types.SimpleNamespace(
            __version__="2.14.1+cpu",
            cuda=types.SimpleNamespace(is_available=lambda: False),
        )
        broken_mod = BrokenXla("torch_xla")
        with mock.patch.dict(
            sys.modules,
            {
                "torch": fake_torch,
                "torch_xla": broken_mod,
                "torch_xla.runtime": broken_mod,
                "torch_xla.core": broken_mod,
                "torch_xla.core.xla_model": broken_mod,
            },
        ):
            info = detect_runtime_accelerator()
            self.assertEqual(info["torch_version"], "2.14.1+cpu")
            self.assertIn("ImportError", info["xla_error"])
            self.assertTrue(info["pure_native_v2_ready"])

    def test_load_texts_supports_dict_and_gzip(self) -> None:
        import gzip
        import json
        import tempfile
        from tools.resume_v2_lab import load_texts_from_file

        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "independent_eval_v1.json"
            p1.write_text(json.dumps({"name": "eval", "texts": ["alpha", "beta"]}), encoding="utf-8")
            self.assertEqual(load_texts_from_file(p1), ["alpha", "beta"])

            p2 = Path(tmp) / "transfer.json.gz"
            with gzip.open(p2, "wt", encoding="utf-8") as fh:
                json.dump({"train": [{"text": "t1"}], "val": [{"text": "v1"}]}, fh)
            self.assertEqual(load_texts_from_file(p2, split="val"), ["v1"])
            self.assertEqual(load_texts_from_file(p2, split="train"), ["t1"])

    def test_gpu_diagnostics_and_precision_with_mock_cuda(self) -> None:
        from tools import gpu_probe

        fake_cuda = types.SimpleNamespace(
            is_available=lambda: True,
            device_count=lambda: 1,
            get_device_name=lambda idx: "Tesla T4",
            get_device_properties=lambda idx: types.SimpleNamespace(
                total_memory=15 * (1024 ** 3), major=7, minor=5
            ),
            is_bf16_supported=lambda: False,
            synchronize=mock.MagicMock(),
        )
        fake_matmul = types.SimpleNamespace(allow_tf32=False)
        fake_cudnn = types.SimpleNamespace(allow_tf32=False)
        fake_torch = types.SimpleNamespace(
            __version__="2.14.1+cu124",
            version=types.SimpleNamespace(cuda="12.4"),
            cuda=fake_cuda,
            backends=types.SimpleNamespace(
                cuda=types.SimpleNamespace(matmul=fake_matmul),
                cudnn=fake_cudnn,
                mps=types.SimpleNamespace(is_available=lambda: False),
            ),
            device=lambda name: FakeDevice(name),
        )
        with mock.patch.object(tpu_backend, "_import_torch", return_value=fake_torch):
            with mock.patch.object(tpu_backend, "probe_nvidia_smi", return_value=[]):
                diag = tpu_backend.get_gpu_diagnostics()
                self.assertTrue(diag["cuda_available"])
                self.assertTrue(diag["gpu_visible_to_torch"])
                self.assertEqual(diag["devices"][0]["name"], "Tesla T4")
                self.assertEqual(diag["precision_mode"], "cuda-fp16")
                self.assertTrue(fake_matmul.allow_tf32)
                self.assertTrue(tpu_backend.is_gpu_device("cuda:0"))
                tpu_backend.accelerator_sync_step("cuda:0", sync_cuda=True)
                fake_cuda.synchronize.assert_called_once()
                report = gpu_probe.format_gpu_report(diag)
                self.assertIn("Tesla T4", report)

    def test_probe_nvidia_smi_parses_thermal_metrics(self) -> None:
        fake_proc = types.SimpleNamespace(
            returncode=0,
            stdout="0, NVIDIA L4, 24576, 8192, 83, 96, 68.5, 550.54\n",
        )
        with mock.patch("shutil.which", return_value="/usr/bin/nvidia-smi"):
            with mock.patch("subprocess.run", return_value=fake_proc):
                gpus = tpu_backend.probe_nvidia_smi()
                self.assertEqual(len(gpus), 1)
                self.assertEqual(gpus[0]["index"], 0)
                self.assertEqual(gpus[0]["name"], "NVIDIA L4")
                self.assertEqual(gpus[0]["temperature_c"], 83.0)
                self.assertEqual(gpus[0]["utilization_pct"], 96.0)
                self.assertEqual(gpus[0]["memory_used_mb"], 8192)
                self.assertEqual(gpus[0]["memory_total_mb"], 24576)
                self.assertEqual(gpus[0]["power_watts"], 68.5)

    def test_configure_cuda_environment_and_verify_backend_setting(self) -> None:
        import os

        with mock.patch.dict(os.environ, {}, clear=True):
            env = tpu_backend.configure_cuda_environment(requested_backend="auto")
            self.assertEqual(env["cuda_device_order"], "PCI_BUS_ID")
            self.assertEqual(env["pytorch_cuda_alloc_conf"], "expandable_segments:True")
            self.assertEqual(env["cuda_module_loading"], "LAZY")
            self.assertFalse(env["gpu_masked_by_env"])
            self.assertEqual(
                set(env["applied_defaults"]),
                {"CUDA_DEVICE_ORDER", "PYTORCH_CUDA_ALLOC_CONF", "CUDA_MODULE_LOADING"},
            )

        with mock.patch.dict(os.environ, {"CUDA_VISIBLE_DEVICES": "-1"}, clear=True):
            masked = tpu_backend.configure_cuda_environment(requested_backend="cuda")
            self.assertTrue(masked["gpu_masked_by_env"])
            with self.assertRaises(RuntimeError):
                tpu_backend.verify_backend_setting(
                    requested_backend="cuda",
                    detected={"backend": "pure", "device": "pure_python", "cuda_available": False, "torch_available": True},
                    cuda_env=masked,
                    require_cuda=True,
                )

        with mock.patch.dict(os.environ, {}, clear=True):
            pure_env = tpu_backend.configure_cuda_environment(requested_backend="pure")
            self.assertEqual(pure_env["applied_defaults"], [])
            self.assertTrue(pure_env["explicit_cpu_only"])
            with self.assertRaises(RuntimeError):
                tpu_backend.verify_backend_setting(
                    requested_backend="pure",
                    detected={"backend": "pure", "device": "pure_python", "cuda_available": False, "torch_available": False},
                    cuda_env=pure_env,
                    require_cuda=True,
                )

        verified = tpu_backend.verify_backend_setting(
            requested_backend="auto",
            detected={"backend": "cuda", "device": "cuda:0", "cuda_available": True, "torch_available": True},
            cuda_env={"gpu_masked_by_env": False},
            require_cuda=True,
        )
        self.assertTrue(verified["verified"])
        self.assertTrue(verified["is_gpu"])
        self.assertEqual(verified["resolved_backend"], "cuda")


if __name__ == "__main__":
    unittest.main()
