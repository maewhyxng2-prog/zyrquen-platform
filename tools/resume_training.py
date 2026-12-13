#!/usr/bin/env python3
"""Safe checkpoint verification and training resumption from Step 6000 -> 7000
for ZYRQUEN Native V2 (PureNativeTransformerLMV2 + PureContinualTrainerV2).

Policy:
- Native model only; zero pretrained third-party weights and zero external AI APIs.
- Verifies SHA-256 against the PR #56 manifest before loading any checkpoint.
- Restores full Optimizer (m_state, v_state, global_step) and Continual-Learning
  state (replay_buffer, anchor_params, importance_diag).
- Never overwrites existing checkpoints; writes .sha256 sidecars alongside outputs.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
if str(PYTHON_CORE) not in sys.path:
    sys.path.insert(0, str(PYTHON_CORE))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v2.tpu_backend import (  # noqa: E402
    accelerator_sync_step,
    configure_cuda_environment,
    configure_gpu_precision,
    detect_training_backend,
    get_gpu_diagnostics,
    is_tpu_device,
    resolve_torch_device,
    verify_backend_setting,
)


def _bootstrap_cuda_env_from_argv(argv: Sequence[str]) -> Dict[str, Any]:
    """Configure CUDA environment variables from CLI flags before importing PyTorch."""
    req_backend: Optional[str] = None
    req_device: Optional[str] = None
    for idx, token in enumerate(argv):
        if token.startswith("--backend="):
            req_backend = token.split("=", 1)[1]
        elif token == "--backend" and idx + 1 < len(argv):
            req_backend = argv[idx + 1]
        elif token.startswith("--device="):
            req_device = token.split("=", 1)[1]
        elif token == "--device" and idx + 1 < len(argv):
            req_device = argv[idx + 1]
    return configure_cuda_environment(requested_backend=req_backend, explicit_device=req_device)


if __name__ == "__main__":
    _bootstrap_cuda_env_from_argv(sys.argv[1:])

from v2.zyrquen_v2_pure import PureContinualTrainerV2, resolve_v2_backend  # noqa: E402
from v2.zyrquen_v2_trainer import ByteTokenizer  # noqa: E402
from tools.tpu_probe import detect_runtime_accelerator, format_runtime_report  # noqa: E402

DEFAULT_OUT_DIR = Path("/content/zyrquen-resume/checkpoints")

# PR #56 Checkpoint Manifest: step -> (filename, sha256)
PR56_STEP_MANIFEST: Dict[int, Tuple[str, str]] = {
    4000: ("v2_continued_step4000.json.gz", "0ca27a632e85bc7fde764b9948ceb9ed16a53911d5773bd51b5cd7c722a5237d"),
    4025: ("v2_continued_step4025.json.gz", "f4b33c82a27a0a3f05b468d2ff1cf297746f7a3aa85ecbc03ff0093f34c75314"),
    5000: ("v2_teacher_transfer_step5000.json.gz", "76c85f56c615590906bee1f7893e22301f7be1d430130cd2b882e1921d9d72ed"),
    5025: ("v2_teacher_transfer_run5000_step5025.json.gz", "1de745e95b02653a9dc4d9cd07a61c408553ac041256082e99fbbdf00e00e140"),
    5050: ("v2_teacher_transfer_run5000_step5050.json.gz", "3755c25a2e3c7e42e86349f3e283bfe1bc0e53cb836e4bb9b4d9cb5ce288dda0"),
    5075: ("v2_teacher_transfer_run5000_step5075.json.gz", "b289b0d6c588431b7a0443d6f5ef28cd99e8fe0dccfd70f4a560a17d5bd7b653"),
    5100: ("v2_teacher_transfer_run5000_step5100.json.gz", "ceef223f2751f2031a4a92516d4f42a108e3e387bd9f78c869504ea3954498fc"),
    5125: ("v2_teacher_transfer_run5000_step5125.json.gz", "4aa6ceab1132809647158b1b3ac0261c764217c744ec04c9e1df38611e3c0181"),
    5150: ("v2_teacher_transfer_run5000_step5150.json.gz", "53a5095ee2b74fd1094919141e5cbd4ff5f3521b28d7a6e9612f66813347ac72"),
    5175: ("v2_teacher_transfer_run5000_step5175.json.gz", "ff38aca43560457101fd5f0357f71767b42c717e86ba89366a3b665389399159"),
    5200: ("v2_teacher_transfer_run5000_step5200.json.gz", "801f1c064173b480bd75cc707d1795ef194b9673b5006835a8b6eb0a0ddfccc9"),
    5225: ("v2_teacher_transfer_run5000_step5225.json.gz", "499dfa5dc6e05dda0dc8ae04d160e645632b6dd146017c8c89e4733b08b4027e"),
    5250: ("v2_teacher_transfer_run5000_step5250.json.gz", "a185f847cec9ae4a73cd48998c612917adbf3d45e3ee50b4fb2e2612bfa869d3"),
    5275: ("v2_teacher_transfer_run5000_step5275.json.gz", "8b10636e775762cc1f4d7ee895baf5750f8850a1b7da9aaced90221dce050fc2"),
    5300: ("v2_teacher_transfer_run5000_step5300.json.gz", "285a473675c630dca1ff9b147d3e54e510a9233e83e83d3ecbad3859e9358df2"),
    5325: ("v2_teacher_transfer_run5000_step5325.json.gz", "56931475194b881be9e9d8c48007a764bf3a557e31702909af5bd8a21ed46294"),
    5350: ("v2_teacher_transfer_run5000_step5350.json.gz", "5fdc2aefcf9f77b54ca4ba36bcf498f0c7dfd37617f74be325cf76200fb65839"),
    5375: ("v2_teacher_transfer_run5000_step5375.json.gz", "a9c124e59116bf760aeab1273d6fe617b98c599258e2b9ed4c7450ef2a2e0b58"),
    5400: ("v2_teacher_transfer_run5000_step5400.json.gz", "8f93f6a1f996e755febf427c74779c35489a0b13e66c9dd6ff962ed4308effc7"),
    5425: ("v2_teacher_transfer_run5000_step5425.json.gz", "439a549e948c46a480a1aa1f465ba17dfc02e3a9b49c4e71b56e39977f75a09d"),
    5450: ("v2_teacher_transfer_run5000_step5450.json.gz", "001164a3fdf834a958dfad45028d941dba714590e039e7eed65e8ec246946fce"),
    5475: ("v2_teacher_transfer_run5000_step5475.json.gz", "eae1b6fa9798145bc4f77d566d2b1fdc8d0450addfa19e4cd80e5278a69691e7"),
    5500: ("v2_teacher_transfer_run5000_step5500.json.gz", "6b37593ef67a24729f8de2ec9349f7b3ccb2eb8a9e6054430f289a26070207a2"),
    5525: ("v2_teacher_transfer_run5000_step5525.json.gz", "bf1cc85e9e6221d8ec59bfcd182084735d4fa4792560d2c3ba89376d677d61fa"),
    5550: ("v2_teacher_transfer_run5000_step5550.json.gz", "883fd165bea22121e5d66813cc3357425ac7206e75126b79f1f7db0a697568c0"),
    5575: ("v2_teacher_transfer_run5000_step5575.json.gz", "b2f4e8575add3d5700b59c4d40b7bf1d64e10d7d27f1e5634a9ae6a296e21263"),
    5600: ("v2_teacher_transfer_run5000_step5600.json.gz", "8ba6e33f6eaa7d60911ee9ba3d3449a95b23b93711deddd27e368a2bed0b12b4"),
    5625: ("v2_teacher_transfer_run5000_step5625.json.gz", "8e52f2674096c054ccf6c846fcb3570232021ef9f11c58d9b685941bd0f7338e"),
    5650: ("v2_teacher_transfer_run5000_step5650.json.gz", "4fdce60b3ad836bd9a63b371d8c610a3efb135e14a94b3588c2cff8fad50c20a"),
    5675: ("v2_teacher_transfer_run5000_step5675.json.gz", "9fe00d7f6e73ff06cd18b65786b75109e7b3eacdcfb4f9a48ab415e3bb5441ad"),
    5700: ("v2_teacher_transfer_run5000_step5700.json.gz", "e3bfb82ce41c07ea009ac19ade9b4dadb11d26fb58e68fe10c3b9acc2d54900b"),
    5725: ("v2_teacher_transfer_run5000_step5725.json.gz", "adef12a38c715269bde139b88a20dba040501a7e05b8e03274f127ef48df36ed"),
    5750: ("v2_teacher_transfer_run5000_step5750.json.gz", "55549e8f24c4b4dd62e43a898dc035aa5fa9275b779395e98d06179c13b52e69"),
    5775: ("v2_teacher_transfer_run5000_step5775.json.gz", "cc4ccb15343175f32424fcca16b814996859ffb0c12d73412d0f06eab1b3f029"),
    5800: ("v2_teacher_transfer_run5000_step5800.json.gz", "9d17996720e8c72a3eeae61761aefd0495188911a83d152e89f3d8f42605c6f1"),
    5825: ("v2_teacher_transfer_run5000_step5825.json.gz", "ec0097e331167d81b13f92d6910962d68d7ba890cf21d925a6344b88310eec2f"),
    5850: ("v2_teacher_transfer_run5000_step5850.json.gz", "fba66bb041aae9cca57b43372e2159a94eefcbd682a3f40314a8bbd2adcbe5a8"),
    5875: ("v2_teacher_transfer_run5000_step5875.json.gz", "9ac2a73357d8a084e1a259c48a4b8eb3197415d9d29e585db2f5e4cf641f3a1f"),
    5900: ("v2_teacher_transfer_run5000_step5900.json.gz", "0b6d0b0e88f007ad663f30ce9a86f556a72d807814e5821e10c16f98558c431c"),
    5925: ("v2_teacher_transfer_run5000_step5925.json.gz", "6f078a01867a54545a24dede3fc4d982774c95a80fcb35111cfccf199f4034df"),
    5950: ("v2_teacher_transfer_run5000_step5950.json.gz", "afad144ed48bec461e9e22bfd8a4b1a7513cffa945a8e3a4f48ae98e2bf6c854"),
    5975: ("v2_teacher_transfer_run5000_step5975.json.gz", "abbc4c214d72a8f79339a89dc8c4b4ca97826a7df9e519d0f24c5bf4f7d6bd3a"),
    6000: ("v2_teacher_transfer_run5000_step6000.json.gz", "3b7f0ed4de259a0b1db2135caf193c074409cadb3a599ae4656cfd4b3dffbca7"),
    6600: ("v2_teacher_transfer_run5000_step6600.json.gz", "2064faf0981d2d9ab9f68632ca76b06080a4d85858c766e0820efba6b9018471"),
}

_SHA_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def compute_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_checkpoint_for_step(step: int, out_dir: Path) -> Tuple[Path, Optional[str]]:
    if step in PR56_STEP_MANIFEST:
        filename, expected_sha = PR56_STEP_MANIFEST[step]
        return out_dir / filename, expected_sha

    matches = sorted(p for p in out_dir.glob(f"*_step{step}.json.gz") if p.is_file())
    if not matches:
        raise FileNotFoundError(f"No checkpoint found for step {step} in {out_dir}")
    ckpt_path = matches[-1]
    sidecar = Path(f"{ckpt_path}.sha256")
    expected_sha: Optional[str] = None
    if sidecar.is_file():
        token = sidecar.read_text(encoding="utf-8").strip().split()[0]
        if _SHA_RE.fullmatch(token):
            expected_sha = token.lower()
    return ckpt_path, expected_sha


def verify_checkpoint_hash(step: int, out_dir: Path = DEFAULT_OUT_DIR) -> Tuple[Path, str]:
    """Read checkpoint for `step` and verify its SHA-256 against the PR #56 manifest (or sidecar)."""
    ckpt_path, expected_sha = _resolve_checkpoint_for_step(step, out_dir)
    if not ckpt_path.is_file():
        raise FileNotFoundError(f"Checkpoint not found for step {step}: {ckpt_path}")

    actual_sha = compute_sha256(ckpt_path)
    if expected_sha is not None and actual_sha != expected_sha:
        raise ValueError(
            f"SHA-256 mismatch at step {step} ({ckpt_path.name}): "
            f"actual={actual_sha} expected={expected_sha}"
        )
    return ckpt_path, actual_sha


REQUIRED_STATE_KEYS = {
    "params",
    "m_state",
    "v_state",
    "replay_buffer",
    "anchor_params",
    "importance_diag",
    "trainer_hparams",
}


def _all_finite(tree: Any) -> bool:
    if isinstance(tree, (int, float)):
        return math.isfinite(float(tree))
    if isinstance(tree, list):
        return all(_all_finite(item) for item in tree)
    if isinstance(tree, dict):
        return all(_all_finite(val) for val in tree.values())
    return True


def verify_trainer_can_continue(
    trainer: PureContinualTrainerV2,
    expected_step: int = 6000,
) -> Dict[str, Any]:
    """Ensure restored optimizer, replay buffer, importance weights, and forward/backward pass can safely continue training."""
    if trainer.global_step != expected_step:
        raise AssertionError(
            f"Restored global_step={trainer.global_step} != expected step={expected_step}"
        )
    if not trainer.m_state or not trainer.v_state:
        raise AssertionError("Optimizer m_state / v_state failed to restore from checkpoint")
    if set(trainer.m_state.keys()) != set(trainer.model.params.keys()):
        raise AssertionError("Optimizer m_state parameter keys do not match model.params")
    if set(trainer.v_state.keys()) != set(trainer.model.params.keys()):
        raise AssertionError("Optimizer v_state parameter keys do not match model.params")
    if not isinstance(trainer.replay_buffer, list):
        raise AssertionError("Continual-learning replay_buffer did not restore as a list")
    if not isinstance(trainer.importance_diag, dict) or not isinstance(trainer.anchor_params, dict):
        raise AssertionError("Continual-learning importance_diag / anchor_params failed to restore")
    if not _all_finite(trainer.model.params):
        raise AssertionError("Non-finite parameter weights detected in restored model")
    if not _all_finite(trainer.m_state) or not _all_finite(trainer.v_state):
        raise AssertionError("Non-finite optimizer moment buffers detected")
    if trainer.importance_diag and not _all_finite(trainer.importance_diag):
        raise AssertionError("Non-finite values detected in importance_diag")

    placement = trainer.model.verify_device_placement()

    # Non-mutating forward/backward loss probe to verify gradient flow before resuming
    probe_text = (
        trainer.replay_buffer[0]
        if trainer.replay_buffer
        else "zyrquen native continuation safety probe"
    )
    probe_ids = trainer.tokenizer.encode(probe_text, add_eos=True)[: trainer.model.cfg.max_seq_len]
    if len(probe_ids) < 2:
        probe_ids = [65, 66, 67, trainer.tokenizer.eos_token_id]
    try:
        probe_loss, _, probe_grads = trainer.model.forward_loss_and_backward(
            probe_ids[:-1], probe_ids[1:]
        )
        if not math.isfinite(probe_loss) or not _all_finite(probe_grads):
            raise AssertionError(
                f"Continuation safety probe produced non-finite loss/grads: {probe_loss}"
            )
    finally:
        if trainer.model.torch_model is not None:
            trainer.model.torch_model.zero_grad(set_to_none=True)

    return {
        "can_continue_safely": True,
        "global_step": trainer.global_step,
        "probe_loss": round(float(probe_loss), 4),
        "optimizer_restored": True,
        "replay_buffer_len": len(trainer.replay_buffer),
        "has_anchor_params": bool(trainer.anchor_params),
        "has_importance_diag": bool(trainer.importance_diag),
        "backend": trainer.model.backend,
        "device": str(trainer.model.device) if trainer.model.device is not None else "pure_python",
        "device_placement": placement,
    }


def configure_training_environment(
    backend: Optional[str] = None,
    device: Optional[str] = None,
    *,
    require_cuda: bool = False,
) -> Dict[str, Any]:
    """Configure CUDA/GPU env vars, verify `--backend`, and detect runtime accelerators."""
    cuda_env = configure_cuda_environment(requested_backend=backend, explicit_device=device)
    runtime_info = detect_runtime_accelerator()
    gpu_diag = get_gpu_diagnostics()
    detected = detect_training_backend(requested_backend=backend, explicit_device=device)
    backend_verification = verify_backend_setting(
        requested_backend=backend,
        detected=detected,
        cuda_env=cuda_env,
        require_cuda=require_cuda,
    )
    resolved_backend = str(detected["backend"])
    resolved_device = detected["torch_device"]

    initialized_device = "pure_python"
    resolved_torch_device: Optional[Any] = None
    precision_mode = "pure_python"
    xla_initialized = False
    cuda_initialized = False
    device_name: Optional[str] = None

    if resolved_backend == "cuda" and resolved_device is not None:
        import torch  # type: ignore

        target_idx = resolved_device.index if getattr(resolved_device, "index", None) is not None else 0
        if callable(getattr(torch.cuda, "set_device", None)):
            torch.cuda.set_device(target_idx)
        if callable(getattr(torch.cuda, "init", None)):
            torch.cuda.init()
        precision_mode = configure_gpu_precision(resolved_device)
        accelerator_sync_step(resolved_device, sync_cuda=True)
        cuda_initialized = True
        resolved_torch_device = resolved_device
        initialized_device = str(resolved_device)
        if gpu_diag.get("devices"):
            idx = target_idx if target_idx < len(gpu_diag["devices"]) else 0
            device_name = str(gpu_diag["devices"][idx].get("name") or initialized_device)
    elif resolved_backend != "pure":
        xla_or_torch_dev = (
            resolved_device
            if resolved_device is not None
            else resolve_torch_device(
                explicit_device=device,
                prefer_tpu=bool(detected["xla_available"] or runtime_info.get("xla_or_torchtpu_ready")),
                prefer_gpu=True,
            )
        )
        resolved_torch_device = xla_or_torch_dev
        initialized_device = str(xla_or_torch_dev)
        if is_tpu_device(xla_or_torch_dev):
            accelerator_sync_step(xla_or_torch_dev)
            xla_initialized = True
            precision_mode = "tpu"
        else:
            precision_mode = configure_gpu_precision(xla_or_torch_dev)

    return {
        "runtime": runtime_info,
        "gpu": gpu_diag,
        "cuda_env": cuda_env,
        "cuda_visible_devices": cuda_env["cuda_visible_devices"],
        "cuda_device_order": cuda_env["cuda_device_order"],
        "pytorch_cuda_alloc_conf": cuda_env["pytorch_cuda_alloc_conf"],
        "cuda_module_loading": cuda_env["cuda_module_loading"],
        "gpu_masked_by_env": cuda_env["gpu_masked_by_env"],
        "backend_verification": backend_verification,
        "backend": resolved_backend,
        "detection_source": detected["detection_source"],
        "auto_detected_backend": bool(detected["auto_detected"]),
        "cuda_available": bool(detected["cuda_available"]),
        "xla_available": bool(detected["xla_available"]),
        "device": initialized_device,
        "resolved_torch_device": resolved_torch_device,
        "device_name": device_name,
        "precision_mode": precision_mode,
        "cuda_initialized": cuda_initialized,
        "xla_initialized": xla_initialized,
        "nvidia_smi_without_cuda_torch": bool(
            gpu_diag.get("nvidia_smi_gpus") and not gpu_diag.get("cuda_available")
        ),
    }


def resume_from_checkpoint(
    step: int = 6000,
    out_dir: Path = DEFAULT_OUT_DIR,
    *,
    backend: str = "auto",
    device: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify SHA-256 and restore full Optimizer + Continual-Learning state."""
    ckpt_path, verified_sha = verify_checkpoint_hash(step, out_dir=out_dir)

    with gzip.open(ckpt_path, "rt", encoding="utf-8") as fh:
        payload = json.load(fh)
    if not isinstance(payload, dict):
        raise ValueError(f"Invalid checkpoint JSON payload in {ckpt_path.name}")
    missing_keys = REQUIRED_STATE_KEYS - set(payload.keys())
    if missing_keys:
        raise ValueError(
            f"Missing required checkpoint state keys in {ckpt_path.name}: {sorted(missing_keys)}"
        )

    tokenizer = ByteTokenizer()
    trainer = PureContinualTrainerV2.load_checkpoint(
        ckpt_path,
        tokenizer,
        expected_sha256=verified_sha,
        resume_optimizer=True,
        restore_continual_state=True,
        backend=backend,
        device=device,
    )
    precision_mode = (
        configure_gpu_precision(trainer.model.device)
        if trainer.model.device is not None
        else "pure_python"
    )
    safety = verify_trainer_can_continue(trainer, expected_step=step)

    return {
        "trainer": trainer,
        "tokenizer": tokenizer,
        "checkpoint_path": ckpt_path,
        "sha256": verified_sha,
        "size_bytes": ckpt_path.stat().st_size,
        "precision_mode": precision_mode,
        **safety,
    }


DEFAULT_TRAIN_FILENAMES: Tuple[str, ...] = ("train.jsonl",)


def find_default_train_file(out_dir: Path = DEFAULT_OUT_DIR) -> Optional[Path]:
    """Automatically search standard directories for `train.jsonl` when `--train-file` is omitted."""
    candidate_dirs: List[Path] = []
    for directory in (
        out_dir.parent,
        out_dir.parent / "data",
        out_dir,
        Path("/content/zyrquen-resume"),
        Path("/content/zyrquen-resume/data"),
        Path.cwd(),
        REPO_ROOT,
        REPO_ROOT / "data",
    ):
        if directory not in candidate_dirs:
            candidate_dirs.append(directory)

    for directory in candidate_dirs:
        for filename in DEFAULT_TRAIN_FILENAMES:
            candidate = directory / filename
            if candidate.is_file():
                return candidate
    return None


def verify_dataset_file(path: Optional[Path], *, label: str = "dataset") -> Path:
    """Verify dataset file existence, regular-file type, and non-zero size before loading."""
    if path is None:
        raise FileNotFoundError(f"No {label} file path was provided.")
    if not path.exists():
        raise FileNotFoundError(f"{label.capitalize()} dataset file does not exist: {path}")
    if not path.is_file():
        raise IsADirectoryError(f"{label.capitalize()} dataset path is not a file: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"{label.capitalize()} dataset file is empty (0 bytes): {path}")
    return path


def resolve_train_file(
    explicit_train_file: Optional[Path],
    out_dir: Path = DEFAULT_OUT_DIR,
) -> Tuple[Optional[Path], str]:
    """Resolve training dataset path: verify explicit `--train-file` or auto-discover `train.jsonl`."""
    if explicit_train_file is not None:
        verified = verify_dataset_file(explicit_train_file, label="train")
        return verified, "explicit"

    discovered = find_default_train_file(out_dir=out_dir)
    if discovered is not None:
        verified = verify_dataset_file(discovered, label="train")
        return verified, "auto-detected"
    return None, "missing"


def load_texts(path: Path, split: Optional[str] = None) -> List[str]:
    from tools.resume_v2_lab import load_texts_from_file

    verify_dataset_file(path, label="dataset")
    return load_texts_from_file(path, split=split)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify SHA-256 against PR #56 manifest, restore Step 6000 Optimizer/Trainer state, and resume training to Step 7000."
    )
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--step", type=int, default=6000, help="Checkpoint step to resume from (default: 6000)")
    parser.add_argument("--target-step", type=int, default=7000, help="Target global step (default: 7000)")
    parser.add_argument("--chunk-steps", type=int, default=25, help="Checkpoint save interval in steps")
    parser.add_argument("--batch-size", type=int, default=3)
    parser.add_argument("--replay-ratio", type=float, default=0.5)
    parser.add_argument("--train-file", type=Path, default=None, help="Training dataset JSON/JSONL/JSON.GZ path")
    parser.add_argument("--train-split", type=str, default=None, help="Optional split key when --train-file is a JSON dict")
    parser.add_argument("--val-file", type=Path, default=None, help="Optional held-out validation JSON/JSONL/JSON.GZ path")
    parser.add_argument("--val-split", type=str, default=None, help="Optional split key when --val-file is a JSON dict")
    parser.add_argument("--run-prefix", type=str, default=None, help="Output checkpoint filename prefix")
    parser.add_argument(
        "--backend",
        type=str,
        choices=("auto", "cuda", "torch", "pytorch", "pure"),
        default=None,
        help="Optional backend override; dynamically set via torch.cuda.is_available() and torch.xla when omitted",
    )
    parser.add_argument("--device", type=str, default=None, help="Explicit torch device, e.g. cuda:0 or cpu")
    parser.add_argument("--require-cuda", action="store_true", help="Fail fast unless CUDA GPU backend is active")
    parser.add_argument("--verify-only", action="store_true", help="Only verify SHA-256 and state restoration")
    parser.add_argument("--check-tpu", action="store_true", help="Only print Colab TPU / TorchTPU / GPU / CPU runtime diagnostics")
    parser.add_argument("--approval-id", default=None, help="Tier-2 training.execute approval id (required to train)")
    parser.add_argument("--approval-db", default=None, help="WorkflowStore sqlite path holding the approval")
    args = parser.parse_args(argv)

    runtime_info = detect_runtime_accelerator()
    if args.check_tpu:
        print(format_runtime_report(runtime_info))
        return 0

    print(
        f"[0/3] Runtime           : python={runtime_info['python_version']} | "
        f"torch={runtime_info['torch_version'] or 'none'} | "
        f"accelerator={runtime_info['accelerator']} | "
        f"devices={runtime_info['device_count']} | "
        f"detail={runtime_info['backend_detail']} | "
        f"tpu_addr={runtime_info['tpu_address']}"
    )

    try:
        env_info = configure_training_environment(
            backend=args.backend,
            device=args.device,
            require_cuda=args.require_cuda,
        )
    except (RuntimeError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    args.backend = env_info["backend"]

    if env_info.get("gpu_masked_by_env"):
        print(
            f"[WARN] CUDA_VISIBLE_DEVICES={env_info.get('cuda_visible_devices')!r} masks GPU visibility; "
            "unset or set CUDA_VISIBLE_DEVICES=0 to enable CUDA.",
            file=sys.stderr,
        )

    if env_info["nvidia_smi_without_cuda_torch"]:
        print(
            "[WARN] NVIDIA GPU detected via nvidia-smi, but PyTorch has no CUDA build (+cpu); "
            "install a CUDA-enabled PyTorch wheel to run on GPU.",
            file=sys.stderr,
        )

    print(
        f"[0/3] Initialized       : backend={args.backend} ({env_info['detection_source']}) | "
        f"device={env_info['device']}"
        + (f" ({env_info['device_name']})" if env_info["device_name"] else "")
        + f" | precision={env_info['precision_mode']} | "
        f"cuda_init={env_info['cuda_initialized']} | xla_init={env_info['xla_initialized']}"
    )
    print(
        "      CUDA env          : "
        f"CUDA_VISIBLE_DEVICES={env_info.get('cuda_visible_devices')!r} | "
        f"CUDA_DEVICE_ORDER={env_info.get('cuda_device_order')} | "
        f"PYTORCH_CUDA_ALLOC_CONF={env_info.get('pytorch_cuda_alloc_conf')} | "
        f"CUDA_MODULE_LOADING={env_info.get('cuda_module_loading')}"
    )

    # Pre-check explicitly specified dataset files before loading checkpoints/models.
    if args.val_file is not None:
        try:
            verify_dataset_file(args.val_file, label="validation")
        except (FileNotFoundError, IsADirectoryError, ValueError) as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 1

    try:
        resolved_train_file, train_source = resolve_train_file(args.train_file, out_dir=args.out_dir)
    except (FileNotFoundError, IsADirectoryError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    effective_device = args.device if args.device is not None else env_info["resolved_torch_device"]
    restored = resume_from_checkpoint(
        step=args.step,
        out_dir=args.out_dir,
        backend=env_info["backend"],
        device=effective_device,
    )
    trainer: PureContinualTrainerV2 = restored["trainer"]
    tokenizer: ByteTokenizer = restored["tokenizer"]

    print(f"[1/3] Verified SHA-256  : {restored['checkpoint_path'].name}")
    print(f"      sha256            : {restored['sha256']}")
    print(
        "[2/3] State restored    : "
        f"global_step={restored['global_step']} | "
        f"backend={restored['backend']} | "
        f"device={restored['device']} | "
        f"precision={restored['precision_mode']} | "
        f"optimizer={restored['optimizer_restored']} | "
        f"replay={restored['replay_buffer_len']} | "
        f"anchor={restored['has_anchor_params']} | "
        f"importance={restored['has_importance_diag']}"
    )
    if resolved_train_file is not None:
        print(f"      Train dataset     : {resolved_train_file} ({train_source})")
    else:
        print("      Train dataset     : not provided and train.jsonl not found automatically")

    if args.val_file is not None:
        val_texts = load_texts(args.val_file, split=args.val_split)
        pre_eval = trainer.model.evaluate_texts(tokenizer, val_texts)
        print(f"      Pre-resume eval   : {json.dumps(pre_eval)}")

    if args.verify_only or resolved_train_file is None:
        print(
            "[3/3] Resume skipped    : "
            + (
                "--verify-only enabled."
                if args.verify_only
                else "pass --train-file or place train.jsonl in the resume/repo directory to train toward --target-step."
            )
        )
        return 0

    if trainer.global_step >= args.target_step:
        print(f"[3/3] Nothing to do     : global_step={trainer.global_step} >= target_step={args.target_step}")
        return 0

    # Fail-closed Tier-2 gate: no valid single-use ticket bound to this data + base checkpoint -> no training.
    from training_gate import gate_or_block  # noqa: E402

    blocked = gate_or_block(
        approval_id=args.approval_id,
        approval_db=args.approval_db,
        data_path=resolved_train_file,
        base_checkpoint_sha256=str(restored["sha256"]),
    )
    if blocked is not None:
        return blocked

    train_texts = load_texts(resolved_train_file, split=args.train_split)
    prefix = args.run_prefix or f"v2_teacher_transfer_run{trainer.global_step}"
    print(
        f"[3/3] Training started  : step {trainer.global_step} -> {args.target_step} "
        f"(chunk={args.chunk_steps}, examples={len(train_texts)})"
    )

    while trainer.global_step < args.target_step:
        step_budget = min(args.chunk_steps, args.target_step - trainer.global_step)
        stats = trainer.train_steps(
            train_texts,
            steps=step_budget,
            batch_size=args.batch_size,
            replay_ratio=args.replay_ratio,
        )
        if trainer.model.device is not None:
            accelerator_sync_step(trainer.model.device, sync_cuda=True)
        out_ckpt = args.out_dir / f"{prefix}_step{trainer.global_step}.json.gz"
        _, new_digest = trainer.save_checkpoint(out_ckpt)
        print(
            f"STEP {trainer.global_step} | loss={stats['final_loss']:.4f} | "
            f"file={out_ckpt.name} | sha256={new_digest}"
        )

    if args.val_file is not None:
        post_eval = trainer.model.evaluate_texts(tokenizer, load_texts(args.val_file, split=args.val_split))
        print(f"      Post-resume eval  : {json.dumps(post_eval)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
