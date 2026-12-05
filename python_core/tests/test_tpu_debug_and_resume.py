from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

PYTHON_CORE = Path(__file__).resolve().parents[1]
REPO_ROOT = PYTHON_CORE.parent
for p in (str(PYTHON_CORE), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from tools import resume_training, tpu_debug, verify_checkpoint


class TpuDebugTests(unittest.TestCase):
    def test_env_hints_alone_do_not_report_tpu_visible(self) -> None:
        fake_jax = types.ModuleType("jax")
        fake_jax.__version__ = "0.5.0"
        fake_jax.default_backend = lambda: "cpu"
        fake_jax.devices = lambda: [types.SimpleNamespace(platform="cpu", device_kind="cpu")]

        with mock.patch.dict(
            sys.modules,
            {
                "jax": fake_jax,
                "torch": None,
                "torch_xla": None,
                "torch_xla.runtime": None,
                "torch_xla.core": None,
                "torch_xla.core.xla_model": None,
            },
        ):
            with mock.patch.dict(
                os.environ,
                {"COLAB_TPU_ADDR": "10.0.0.2:8470", "PJRT_DEVICE": "TPU"},
                clear=False,
            ):
                report = tpu_debug.diagnose_tpu_visibility()
                self.assertFalse(report["tpu_visible_to_python"])
                self.assertTrue(report["env_hints_tpu"])
                self.assertTrue(report["env_vs_runtime_mismatch"])
                self.assertFalse(report["jax"]["tpu_visible"])

    def test_jax_tpu_device_confirms_visibility(self) -> None:
        fake_jax = types.ModuleType("jax")
        fake_jax.__version__ = "0.5.0"
        fake_jax.default_backend = lambda: "tpu"
        fake_jax.devices = lambda: [types.SimpleNamespace(platform="tpu", device_kind="TPU v5 lite")]

        with mock.patch.dict(
            sys.modules,
            {
                "jax": fake_jax,
                "torch": None,
                "torch_xla": None,
                "torch_xla.runtime": None,
                "torch_xla.core": None,
                "torch_xla.core.xla_model": None,
            },
        ):
            report = tpu_debug.diagnose_tpu_visibility()
            self.assertTrue(report["tpu_visible_to_python"])
            self.assertIn("jax", report["visible_backends"])
            self.assertTrue(report["jax"]["tpu_visible"])

    def test_torch_xla_runtime_tpu_device_confirms_visibility(self) -> None:
        fake_torch = types.SimpleNamespace(
            __version__="2.14.1",
            cuda=types.SimpleNamespace(is_available=lambda: False),
        )
        fake_xla = types.ModuleType("torch_xla")
        fake_xla.__version__ = "2.14.0"
        fake_xr = types.ModuleType("torch_xla.runtime")
        fake_xr.device_type = lambda: "TPU"
        fake_xr.global_device_count = lambda: 1
        fake_xm = types.ModuleType("torch_xla.core.xla_model")
        fake_xm.xla_device = lambda: "xla:0"
        fake_xm.get_xla_supported_devices = lambda: ["TPU:0"]

        with mock.patch.dict(
            sys.modules,
            {
                "jax": None,
                "torch": fake_torch,
                "torch_xla": fake_xla,
                "torch_xla.runtime": fake_xr,
                "torch_xla.core": types.ModuleType("torch_xla.core"),
                "torch_xla.core.xla_model": fake_xm,
            },
        ):
            report = tpu_debug.diagnose_tpu_visibility()
            self.assertTrue(report["tpu_visible_to_python"])
            self.assertIn("torch_xla", report["visible_backends"])
            self.assertTrue(report["torch_and_xla"]["torch_xla_tpu_visible"])


class ResumeTrainingDatasetCheckTests(unittest.TestCase):
    def test_verify_dataset_file_rejects_missing_and_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                resume_training.verify_dataset_file(tmp_dir / "missing.jsonl", label="train")

            empty = tmp_dir / "empty.jsonl"
            empty.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                resume_training.verify_dataset_file(empty, label="train")

            valid = tmp_dir / "train.jsonl"
            valid.write_text('{"text": "hello zyrquen"}\n', encoding="utf-8")
            self.assertEqual(resume_training.verify_dataset_file(valid, label="train"), valid)

    def test_resolve_train_file_auto_discovers_train_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ckpt_dir = base / "checkpoints"
            ckpt_dir.mkdir(parents=True)
            train_path = base / "train.jsonl"
            train_path.write_text('{"text": "sample 1"}\n', encoding="utf-8")

            resolved, source = resume_training.resolve_train_file(None, out_dir=ckpt_dir)
            self.assertEqual(resolved, train_path)
            self.assertEqual(source, "auto-detected")

    def test_main_fails_fast_when_explicit_train_file_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ckpt_dir = Path(tmp) / "checkpoints"
            ckpt_dir.mkdir()
            exit_code = resume_training.main(
                [
                    "--out-dir",
                    str(ckpt_dir),
                    "--train-file",
                    str(Path(tmp) / "does_not_exist.jsonl"),
                ]
            )
            self.assertEqual(exit_code, 1)

    def test_step6600_manifest_hash_recorded(self) -> None:
        filename, sha = resume_training.PR56_STEP_MANIFEST[6600]
        self.assertEqual(filename, "v2_teacher_transfer_run5000_step6600.json.gz")
        self.assertEqual(
            sha,
            "2064faf0981d2d9ab9f68632ca76b06080a4d85858c766e0820efba6b9018471",
        )

    def test_resume_from_checkpoint_pure_backend_and_cuda_guard(self) -> None:
        from v2.zyrquen_v2_pure import PureContinualTrainerV2, PureNativeTransformerLMV2, PureZyrquenV2Config
        from v2.zyrquen_v2_trainer import ByteTokenizer

        with tempfile.TemporaryDirectory() as tmp:
            ckpt_dir = Path(tmp) / "checkpoints"
            ckpt_dir.mkdir(parents=True)
            cfg = PureZyrquenV2Config(
                vocab_size=258,
                d_model=8,
                n_heads=2,
                n_layers=1,
                d_ff=16,
                base_seq_len=8,
                max_seq_len=16,
                seed=7,
            )
            tok = ByteTokenizer()
            model = PureNativeTransformerLMV2(cfg, backend="pure")
            trainer = PureContinualTrainerV2(model, tok)
            trainer.train_steps(["zyrquen native gpu test sample"], steps=2, batch_size=1)
            ckpt_path = ckpt_dir / "v2_test_step2.json.gz"
            trainer.save_checkpoint(ckpt_path)

            resumed = resume_training.resume_from_checkpoint(step=2, out_dir=ckpt_dir, backend="pure")
            self.assertEqual(resumed["backend"], "pure")
            self.assertEqual(resumed["device"], "pure_python")
            self.assertEqual(resumed["precision_mode"], "pure_python")
            self.assertTrue(resumed["can_continue_safely"])

            # Verify --backend cuda fails fast cleanly when CUDA is not available
            try:
                import torch  # type: ignore

                has_cuda = bool(torch.cuda.is_available())
            except ImportError:
                has_cuda = False

            if not has_cuda:
                exit_code = resume_training.main(
                    [
                        "--out-dir",
                        str(ckpt_dir),
                        "--step",
                        "2",
                        "--backend",
                        "cuda",
                        "--verify-only",
                    ]
                )
                self.assertEqual(exit_code, 1)

            try:
                import torch  # type: ignore  # noqa: F401

                resumed_torch = resume_training.resume_from_checkpoint(
                    step=2, out_dir=ckpt_dir, backend="torch", device="cpu"
                )
                self.assertEqual(resumed_torch["backend"], "torch")
                self.assertEqual(resumed_torch["device"], "cpu")
                self.assertTrue(resumed_torch["device_placement"]["all_on_target_device"])
                torch_model = resumed_torch["trainer"].model.torch_model
                self.assertIsNotNone(torch_model)
                self.assertTrue(all(p.grad is None for p in torch_model.parameters()))
            except ImportError:
                pass


class VerifyCheckpointTests(unittest.TestCase):
    def test_valid_and_corrupted_checkpoint(self) -> None:
        import hashlib

        with tempfile.TemporaryDirectory() as tmp:
            ckpt = Path(tmp) / "v2_teacher_transfer_run5000_step6600.json.gz"
            ckpt.write_bytes(b"zyrquen-v2-step6600-payload")
            expected = hashlib.sha256(b"zyrquen-v2-step6600-payload").hexdigest()

            ok_res = verify_checkpoint.verify_checkpoint(ckpt, expected)
            self.assertTrue(ok_res["valid"])
            self.assertEqual(ok_res["status"], "VALID")
            self.assertEqual(verify_checkpoint.main([str(ckpt), expected]), 0)

            ckpt.write_bytes(b"corrupted-payload")
            bad_res = verify_checkpoint.verify_checkpoint(ckpt, expected)
            self.assertFalse(bad_res["valid"])
            self.assertEqual(bad_res["status"], "CORRUPTED")
            self.assertEqual(verify_checkpoint.main([str(ckpt), expected]), 1)

            missing_res = verify_checkpoint.verify_checkpoint(Path(tmp) / "missing.json.gz", expected)
            self.assertFalse(missing_res["valid"])
            self.assertEqual(missing_res["status"], "CORRUPTED")


class EnvironmentConfigTests(unittest.TestCase):
    def test_detect_training_backend_uses_torch_cuda_and_torch_xla_without_flag(self) -> None:
        from v2 import tpu_backend

        class _FakeCudaDevice:
            type = "cuda"
            index = 0

            def __str__(self) -> str:
                return "cuda:0"

        fake_cuda_dev = _FakeCudaDevice()
        fake_torch_cuda = types.SimpleNamespace(
            cuda=types.SimpleNamespace(is_available=lambda: True),
            xla=types.SimpleNamespace(is_available=lambda: False),
            backends=types.SimpleNamespace(mps=types.SimpleNamespace(is_available=lambda: False)),
            device=lambda spec: fake_cuda_dev if str(spec).startswith("cuda") else spec,
        )
        with mock.patch.dict(sys.modules, {"torch": fake_torch_cuda}):
            detected_cuda = tpu_backend.detect_training_backend()
        self.assertEqual(detected_cuda["backend"], "cuda")
        self.assertEqual(detected_cuda["device"], "cuda:0")
        self.assertTrue(detected_cuda["auto_detected"])
        self.assertEqual(detected_cuda["detection_source"], "torch.cuda.is_available()")

        # When CUDA is False and torch.xla is available, dynamically selects 'torch' with XLA
        fake_torch_xla = types.SimpleNamespace(
            cuda=types.SimpleNamespace(is_available=lambda: False),
            xla=types.SimpleNamespace(is_available=lambda: True, xla_device=lambda: "xla:0"),
            backends=types.SimpleNamespace(mps=types.SimpleNamespace(is_available=lambda: False)),
            device=lambda spec: spec,
        )
        with mock.patch.dict(sys.modules, {"torch": fake_torch_xla}):
            detected_xla = tpu_backend.detect_training_backend()
        self.assertEqual(detected_xla["backend"], "torch")
        self.assertEqual(detected_xla["device"], "xla:0")
        self.assertTrue(detected_xla["xla_available"])
        self.assertTrue(detected_xla["auto_detected"])
        self.assertEqual(detected_xla["detection_source"], "torch.xla")

    def test_configure_training_environment_initializes_cuda_gpu(self) -> None:
        class _FakeDevice:
            type = "cuda"
            index = 0

            def __str__(self) -> str:
                return "cuda:0"

        fake_dev = _FakeDevice()
        set_device = mock.MagicMock()
        cuda_init = mock.MagicMock()
        fake_torch = types.SimpleNamespace(
            cuda=types.SimpleNamespace(
                set_device=set_device,
                init=cuda_init,
                is_available=lambda: True,
            )
        )
        with (
            mock.patch.object(resume_training, "detect_runtime_accelerator", return_value={"xla_or_torchtpu_ready": False}),
            mock.patch.object(
                resume_training,
                "get_gpu_diagnostics",
                return_value={
                    "cuda_available": True,
                    "nvidia_smi_gpus": [{"index": 0, "name": "Tesla T4"}],
                    "devices": [{"index": 0, "name": "Tesla T4"}],
                },
            ),
            mock.patch.object(
                resume_training,
                "detect_training_backend",
                return_value={
                    "backend": "cuda",
                    "torch_device": fake_dev,
                    "device": "cuda:0",
                    "detection_source": "torch.cuda.is_available()",
                    "auto_detected": True,
                    "torch_available": True,
                    "cuda_available": True,
                    "xla_available": False,
                    "mps_available": False,
                },
            ),
            mock.patch.object(resume_training, "configure_gpu_precision", return_value="cuda-fp16"),
            mock.patch.object(resume_training, "accelerator_sync_step") as sync_mock,
            mock.patch.dict(sys.modules, {"torch": fake_torch}),
        ):
            env = resume_training.configure_training_environment()

        set_device.assert_called_once_with(0)
        cuda_init.assert_called_once()
        sync_mock.assert_called_once_with(fake_dev, sync_cuda=True)
        self.assertEqual(env["backend"], "cuda")
        self.assertEqual(env["device"], "cuda:0")
        self.assertEqual(env["device_name"], "Tesla T4")
        self.assertEqual(env["precision_mode"], "cuda-fp16")
        self.assertTrue(env["cuda_initialized"])
        self.assertFalse(env["xla_initialized"])
        self.assertFalse(env["nvidia_smi_without_cuda_torch"])

    def test_configure_training_environment_initializes_pytorch_xla_in_auto_mode(self) -> None:
        with (
            mock.patch.object(resume_training, "detect_runtime_accelerator", return_value={"xla_or_torchtpu_ready": True}),
            mock.patch.object(
                resume_training,
                "get_gpu_diagnostics",
                return_value={"cuda_available": False, "mps_available": False, "nvidia_smi_gpus": [], "devices": []},
            ),
            mock.patch.object(
                resume_training,
                "detect_training_backend",
                return_value={
                    "backend": "torch",
                    "torch_device": "xla:0",
                    "device": "xla:0",
                    "detection_source": "torch.xla",
                    "auto_detected": True,
                    "torch_available": True,
                    "cuda_available": False,
                    "xla_available": True,
                    "mps_available": False,
                },
            ),
            mock.patch.object(resume_training, "accelerator_sync_step") as sync_mock,
        ):
            env = resume_training.configure_training_environment()

        sync_mock.assert_called_once_with("xla:0")
        self.assertEqual(env["backend"], "torch")
        self.assertEqual(env["device"], "xla:0")
        self.assertEqual(env["precision_mode"], "tpu")
        self.assertTrue(env["xla_initialized"])
        self.assertFalse(env["cuda_initialized"])

    def test_configure_training_environment_flags_nvidia_smi_without_cuda_torch(self) -> None:
        with (
            mock.patch.object(resume_training, "detect_runtime_accelerator", return_value={"xla_or_torchtpu_ready": False}),
            mock.patch.object(
                resume_training,
                "get_gpu_diagnostics",
                return_value={
                    "cuda_available": False,
                    "mps_available": False,
                    "nvidia_smi_gpus": [{"index": 0, "name": "Tesla T4"}],
                    "devices": [],
                },
            ),
            mock.patch.object(
                resume_training,
                "detect_training_backend",
                return_value={
                    "backend": "pure",
                    "torch_device": None,
                    "device": "pure_python",
                    "detection_source": "pure_fallback",
                    "auto_detected": True,
                    "torch_available": False,
                    "cuda_available": False,
                    "xla_available": False,
                    "mps_available": False,
                },
            ),
        ):
            env = resume_training.configure_training_environment()

        self.assertTrue(env["nvidia_smi_without_cuda_torch"])
        self.assertEqual(env["backend"], "pure")

    def test_resume_v2_lab_verify_and_reload_supports_backend(self) -> None:
        from tools import resume_v2_lab
        from v2.zyrquen_v2_pure import PureContinualTrainerV2, PureNativeTransformerLMV2, PureZyrquenV2Config
        from v2.zyrquen_v2_trainer import ByteTokenizer

        with tempfile.TemporaryDirectory() as tmp:
            ckpt_dir = Path(tmp) / "checkpoints"
            ckpt_dir.mkdir(parents=True)
            cfg = PureZyrquenV2Config(
                vocab_size=258,
                d_model=8,
                n_heads=2,
                n_layers=1,
                d_ff=16,
                base_seq_len=8,
                max_seq_len=16,
                seed=7,
            )
            tok = ByteTokenizer()
            model = PureNativeTransformerLMV2(cfg, backend="pure")
            trainer = PureContinualTrainerV2(model, tok)
            trainer.train_steps(["zyrquen lab backend test"], steps=1, batch_size=1)
            ckpt_path = ckpt_dir / "v2_test_step1.json.gz"
            trainer.save_checkpoint(ckpt_path)

            reloaded = resume_v2_lab.verify_and_reload(ckpt_path, backend="pure")
            self.assertEqual(reloaded["backend"], "pure")
            self.assertEqual(reloaded["device"], "pure_python")
            self.assertEqual(reloaded["precision_mode"], "pure_python")
            self.assertEqual(reloaded["global_step"], 1)

            try:
                import torch  # type: ignore

                has_cuda = bool(torch.cuda.is_available())
            except ImportError:
                has_cuda = False

            if not has_cuda:
                exit_code = resume_v2_lab.main(
                    [
                        "--checkpoint",
                        str(ckpt_path),
                        "--out-dir",
                        str(ckpt_dir),
                        "--require-cuda",
                        "--verify-only",
                    ]
                )
                self.assertEqual(exit_code, 1)

    def test_bootstrap_cuda_env_sets_defaults_before_torch_load(self) -> None:
        from tools import resume_v2_lab

        with mock.patch.dict(os.environ, {}, clear=True):
            res = resume_v2_lab._bootstrap_cuda_env_from_argv(
                ["--backend", "auto", "--target-step", "9000"]
            )
            self.assertEqual(res["cuda_device_order"], "PCI_BUS_ID")
            self.assertEqual(res["pytorch_cuda_alloc_conf"], "expandable_segments:True")
            self.assertEqual(res["cuda_module_loading"], "LAZY")


if __name__ == "__main__":
    unittest.main()
