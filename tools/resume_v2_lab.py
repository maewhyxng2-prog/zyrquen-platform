#!/usr/bin/env python3
"""Environment setup, checkpoint verification, reload check, and continuation trainer
for ZYRQUEN Native V2 (PureNativeTransformerLMV2 + PureContinualTrainerV2).

Policy:
- Native model only; zero pretrained third-party weights and zero external AI APIs.
- Auto-selects the highest verified checkpoint in OUT_DIR (preferring Step 6000 candidate
  `v2_teacher_transfer_run5000_step6000.json.gz`, with fallback to Step 5000 / Step 4025).
- Refuses to proceed on SHA-256 mismatch when a known manifest digest exists.
- Requires complete optimizer restoration and enforces the CPU resume experiment limits.
- Rejects normalized train/evaluation overlap and audits all four NAGI V11 splits when present.
- Does not overwrite existing checkpoints and does not promote candidates automatically.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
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
)


def _bootstrap_cuda_env_from_argv(argv: Sequence[str]) -> Dict[str, Any]:
    """Configure CUDA/GPU environment variables from CLI args prior to importing torch."""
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

from v2.zyrquen_v2_pure import PureContinualTrainerV2  # noqa: E402
from v2.zyrquen_v2_trainer import ByteTokenizer  # noqa: E402
from tools.resume_training import configure_training_environment  # noqa: E402
from tools.training.verify_checkpoints import verify_checkpoints  # noqa: E402
try:
    from apps.core.workflow.resource_guard import (  # noqa: E402
        MAX_CPU_BATCH_SIZE,
        MAX_CPU_MODEL_PARAMETERS,
        MAX_CPU_SEQUENCE_LENGTH,
        MAX_CPU_THREADS,
        MAX_V10_STEPS,
        enforce_cpu_thread_cap,
    )
except ImportError:
    import os as _os

    MAX_CPU_BATCH_SIZE = 4
    MAX_CPU_MODEL_PARAMETERS = 5_000_000
    MAX_CPU_SEQUENCE_LENGTH = 256
    MAX_CPU_THREADS = 2
    MAX_V10_STEPS = 500

    def enforce_cpu_thread_cap(max_threads: int = MAX_CPU_THREADS, *, torch_mod: Any = None) -> Dict[str, Any]:
        cap = max(1, min(MAX_CPU_THREADS, int(max_threads)))
        for env_key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
            _os.environ[env_key] = str(cap)
        if torch_mod is None:
            try:
                import torch as torch_mod  # type: ignore
            except ImportError:
                torch_mod = None
        torch_threads: Optional[int] = None
        if torch_mod is not None and hasattr(torch_mod, "set_num_threads"):
            torch_mod.set_num_threads(cap)
            torch_threads = int(torch_mod.get_num_threads()) if hasattr(torch_mod, "get_num_threads") else cap
        return {"requested_threads": cap, "torch_threads": torch_threads}

MAX_CUDA_BATCH_SIZE = 64
MAX_CUDA_RESUME_STEPS = 50_000
MAX_CUDA_SEQUENCE_LENGTH = 2048

DEFAULT_OUT_DIR = Path("/content/zyrquen-resume/checkpoints")

# Recorded SHA-256 manifest (baselines + Step 5025..6000 continuation sequence)
KNOWN_CHECKPOINT_SHA256: Dict[str, str] = {
    "v2_continued_step4000.json.gz": "0ca27a632e85bc7fde764b9948ceb9ed16a53911d5773bd51b5cd7c722a5237d",
    "v2_continued_step4025.json.gz": "f4b33c82a27a0a3f05b468d2ff1cf297746f7a3aa85ecbc03ff0093f34c75314",
    "v2_teacher_transfer_step5000.json.gz": "76c85f56c615590906bee1f7893e22301f7be1d430130cd2b882e1921d9d72ed",
    "v2_teacher_transfer_run5000_step5025.json.gz": "1de745e95b02653a9dc4d9cd07a61c408553ac041256082e99fbbdf00e00e140",
    "v2_teacher_transfer_run5000_step5050.json.gz": "3755c25a2e3c7e42e86349f3e283bfe1bc0e53cb836e4bb9b4d9cb5ce288dda0",
    "v2_teacher_transfer_run5000_step5075.json.gz": "b289b0d6c588431b7a0443d6f5ef28cd99e8fe0dccfd70f4a560a17d5bd7b653",
    "v2_teacher_transfer_run5000_step5100.json.gz": "ceef223f2751f2031a4a92516d4f42a108e3e387bd9f78c869504ea3954498fc",
    "v2_teacher_transfer_run5000_step5125.json.gz": "4aa6ceab1132809647158b1b3ac0261c764217c744ec04c9e1df38611e3c0181",
    "v2_teacher_transfer_run5000_step5150.json.gz": "53a5095ee2b74fd1094919141e5cbd4ff5f3521b28d7a6e9612f66813347ac72",
    "v2_teacher_transfer_run5000_step5175.json.gz": "ff38aca43560457101fd5f0357f71767b42c717e86ba89366a3b665389399159",
    "v2_teacher_transfer_run5000_step5200.json.gz": "801f1c064173b480bd75cc707d1795ef194b9673b5006835a8b6eb0a0ddfccc9",
    "v2_teacher_transfer_run5000_step5225.json.gz": "499dfa5dc6e05dda0dc8ae04d160e645632b6dd146017c8c89e4733b08b4027e",
    "v2_teacher_transfer_run5000_step5250.json.gz": "a185f847cec9ae4a73cd48998c612917adbf3d45e3ee50b4fb2e2612bfa869d3",
    "v2_teacher_transfer_run5000_step5275.json.gz": "8b10636e775762cc1f4d7ee895baf5750f8850a1b7da9aaced90221dce050fc2",
    "v2_teacher_transfer_run5000_step5300.json.gz": "285a473675c630dca1ff9b147d3e54e510a9233e83e83d3ecbad3859e9358df2",
    "v2_teacher_transfer_run5000_step5325.json.gz": "56931475194b881be9e9d8c48007a764bf3a557e31702909af5bd8a21ed46294",
    "v2_teacher_transfer_run5000_step5350.json.gz": "5fdc2aefcf9f77b54ca4ba36bcf498f0c7dfd37617f74be325cf76200fb65839",
    "v2_teacher_transfer_run5000_step5375.json.gz": "a9c124e59116bf760aeab1273d6fe617b98c599258e2b9ed4c7450ef2a2e0b58",
    "v2_teacher_transfer_run5000_step5400.json.gz": "8f93f6a1f996e755febf427c74779c35489a0b13e66c9dd6ff962ed4308effc7",
    "v2_teacher_transfer_run5000_step5425.json.gz": "439a549e948c46a480a1aa1f465ba17dfc02e3a9b49c4e71b56e39977f75a09d",
    "v2_teacher_transfer_run5000_step5450.json.gz": "001164a3fdf834a958dfad45028d941dba714590e039e7eed65e8ec246946fce",
    "v2_teacher_transfer_run5000_step5475.json.gz": "eae1b6fa9798145bc4f77d566d2b1fdc8d0450addfa19e4cd80e5278a69691e7",
    "v2_teacher_transfer_run5000_step5500.json.gz": "6b37593ef67a24729f8de2ec9349f7b3ccb2eb8a9e6054430f289a26070207a2",
    "v2_teacher_transfer_run5000_step5525.json.gz": "bf1cc85e9e6221d8ec59bfcd182084735d4fa4792560d2c3ba89376d677d61fa",
    "v2_teacher_transfer_run5000_step5550.json.gz": "883fd165bea22121e5d66813cc3357425ac7206e75126b79f1f7db0a697568c0",
    "v2_teacher_transfer_run5000_step5575.json.gz": "b2f4e8575add3d5700b59c4d40b7bf1d64e10d7d27f1e5634a9ae6a296e21263",
    "v2_teacher_transfer_run5000_step5600.json.gz": "8ba6e33f6eaa7d60911ee9ba3d3449a95b23b93711deddd27e368a2bed0b12b4",
    "v2_teacher_transfer_run5000_step5625.json.gz": "8e52f2674096c054ccf6c846fcb3570232021ef9f11c58d9b685941bd0f7338e",
    "v2_teacher_transfer_run5000_step5650.json.gz": "4fdce60b3ad836bd9a63b371d8c610a3efb135e14a94b3588c2cff8fad50c20a",
    "v2_teacher_transfer_run5000_step5675.json.gz": "9fe00d7f6e73ff06cd18b65786b75109e7b3eacdcfb4f9a48ab415e3bb5441ad",
    "v2_teacher_transfer_run5000_step5700.json.gz": "e3bfb82ce41c07ea009ac19ade9b4dadb11d26fb58e68fe10c3b9acc2d54900b",
    "v2_teacher_transfer_run5000_step5725.json.gz": "adef12a38c715269bde139b88a20dba040501a7e05b8e03274f127ef48df36ed",
    "v2_teacher_transfer_run5000_step5750.json.gz": "55549e8f24c4b4dd62e43a898dc035aa5fa9275b779395e98d06179c13b52e69",
    "v2_teacher_transfer_run5000_step5775.json.gz": "cc4ccb15343175f32424fcca16b814996859ffb0c12d73412d0f06eab1b3f029",
    "v2_teacher_transfer_run5000_step5800.json.gz": "9d17996720e8c72a3eeae61761aefd0495188911a83d152e89f3d8f42605c6f1",
    "v2_teacher_transfer_run5000_step5825.json.gz": "ec0097e331167d81b13f92d6910962d68d7ba890cf21d925a6344b88310eec2f",
    "v2_teacher_transfer_run5000_step5850.json.gz": "fba66bb041aae9cca57b43372e2159a94eefcbd682a3f40314a8bbd2adcbe5a8",
    "v2_teacher_transfer_run5000_step5875.json.gz": "9ac2a73357d8a084e1a259c48a4b8eb3197415d9d29e585db2f5e4cf641f3a1f",
    "v2_teacher_transfer_run5000_step5900.json.gz": "0b6d0b0e88f007ad663f30ce9a86f556a72d807814e5821e10c16f98558c431c",
    "v2_teacher_transfer_run5000_step5925.json.gz": "6f078a01867a54545a24dede3fc4d982774c95a80fcb35111cfccf199f4034df",
    "v2_teacher_transfer_run5000_step5950.json.gz": "afad144ed48bec461e9e22bfd8a4b1a7513cffa945a8e3a4f48ae98e2bf6c854",
    "v2_teacher_transfer_run5000_step5975.json.gz": "abbc4c214d72a8f79339a89dc8c4b4ca97826a7df9e519d0f24c5bf4f7d6bd3a",
    "v2_teacher_transfer_run5000_step6000.json.gz": "3b7f0ed4de259a0b1db2135caf193c074409cadb3a599ae4656cfd4b3dffbca7",
    "v2_teacher_transfer_run5000_step6600.json.gz": "2064faf0981d2d9ab9f68632ca76b06080a4d85858c766e0820efba6b9018471",
    # Locked Branch Bases (8075, 8125) & Evaluation Comparators (8550, 10000)
    "v2_long9000_rng_step8075.json.gz": "ef39cee28fb40a9210b29eed2820032eec30c33901cc63519cc92f34c5577231",
    "v2_long9000_rng_step8125.json.gz": "62bdb0c453b8890dabd708d437c2d4c14b0ca14fb27b97415e86d59ec6f4845f",
    "v2_long9000_rng_step8550.json.gz": "6aeda362a920fa3f29fd12e4ec3c1a7eea6a6124fca4ad0234bcce5c9ce2b335",
    "v2_long9000_rng_step10000.json.gz": "803942ae5536954a24e9340f3b3e38ba247e054a62a7dfa566dd36caa9c361ed",
    "v2_exp_from10026_step10056.json.gz": "54b9ef82807272a996591b47d59a22bab3ee9472237a11a1631591a54f7fb71f",
}

_STEP_RE = re.compile(r"_step(\d+)\.json\.gz$", re.IGNORECASE)


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_step_from_name(path: Path) -> int:
    match = _STEP_RE.search(path.name)
    return int(match.group(1)) if match else -1


def resolve_expected_sha256(ckpt_path: Path) -> Optional[str]:
    if ckpt_path.name in KNOWN_CHECKPOINT_SHA256:
        return KNOWN_CHECKPOINT_SHA256[ckpt_path.name]
    sidecar = Path(f"{ckpt_path}.sha256")
    if sidecar.is_file():
        token = sidecar.read_text(encoding="utf-8").strip().split()[0]
        if re.fullmatch(r"[0-9a-fA-F]{64}", token):
            return token.lower()
    return None


def find_latest_checkpoint(out_dir: Path) -> Tuple[Path, Optional[str]]:
    if not out_dir.is_dir():
        raise FileNotFoundError(f"Checkpoint directory not found: {out_dir}")
    candidates = sorted(
        (p for p in out_dir.glob("*.json.gz") if p.is_file()),
        key=lambda p: (extract_step_from_name(p), p.name),
    )
    if not candidates:
        raise FileNotFoundError(f"No .json.gz checkpoints found in: {out_dir}")
    latest = candidates[-1]
    return latest, resolve_expected_sha256(latest)


def _extract_text_entry(item: Any) -> Optional[str]:
    if isinstance(item, str):
        return item if item.strip() else None
    if isinstance(item, dict):
        # Preserve the full repair supervision pair through the same text path
        # consumed by train_steps: task + buggy source + fixed source + test.
        instruction = item.get("instruction")
        buggy_code = item.get("buggy_code")
        fixed_code = item.get("fixed_code")
        if all(
            isinstance(value, str) and value.strip()
            for value in (instruction, buggy_code, fixed_code)
        ):
            parts = [
                "TASK:",
                instruction.strip(),
                "BUG:",
                buggy_code.strip(),
                "FIX:",
                fixed_code.strip(),
            ]
            test_code = item.get("test_code")
            if isinstance(test_code, str) and test_code.strip():
                parts.extend(["TEST:", test_code.strip()])
            else:
                test_vals = item.get("test_vals")
                if isinstance(test_vals, list) and test_vals:
                    parts.extend([
                        "TEST:",
                        json.dumps(test_vals, ensure_ascii=False, separators=(",", ":")),
                    ])
            return "\n".join(parts)

        for key in ("full_text", "text", "content"):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                return val
        prompt = item.get("input") or item.get("prompt") or instruction
        if isinstance(prompt, str):
            for ans_key in ("response", "completion", "reference_solution", "output", "answer", "target"):
                ans = item.get(ans_key)
                if isinstance(ans, str):
                    return f"{prompt}\n{ans}" if ans else prompt
    return None
def _read_text_maybe_gzip(path: Path) -> str:
    if path.name.lower().endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return fh.read()
    return path.read_text(encoding="utf-8")


def load_texts_from_file(path: Path, split: Optional[str] = None) -> List[str]:
    if not path.is_file():
        raise FileNotFoundError(f"Text dataset file not found: {path}")

    raw_text = _read_text_maybe_gzip(path)
    lower_name = path.name.lower()
    texts: List[str] = []

    if lower_name.endswith(".jsonl") or lower_name.endswith(".jsonl.gz"):
        for line in raw_text.splitlines():
            line = line.strip()
            if not line:
                continue
            extracted = _extract_text_entry(json.loads(line))
            if extracted is not None:
                texts.append(extracted)
    else:
        raw = json.loads(raw_text)
        entries: Any = raw
        if isinstance(raw, dict):
            if split is not None:
                if split not in raw:
                    raise KeyError(
                        f"Split '{split}' not found in {path.name}; available keys: {sorted(raw.keys())}"
                    )
                entries = raw[split]
            else:
                entries = None
                for key in ("texts", "examples", "samples", "items", "records", "data", "prompts", "corpus"):
                    if key in raw and isinstance(raw[key], list):
                        entries = raw[key]
                        break
                if entries is None:
                    list_keys = [k for k, v in raw.items() if isinstance(v, list)]
                    if len(list_keys) == 1:
                        entries = raw[list_keys[0]]
                    else:
                        raise ValueError(
                            f"Dict dataset {path.name} has keys {sorted(raw.keys())}; pass split explicitly."
                        )
        if isinstance(entries, list):
            for item in entries:
                extracted = _extract_text_entry(item)
                if extracted is not None:
                    texts.append(extracted)

    if not texts:
        raise ValueError(f"No usable training/validation text entries found in {path}")
    return texts


def validate_resume_training_budget(
    *,
    parameter_count: int,
    max_sequence_tokens: int,
    batch_size: int,
    additional_steps: int,
    chunk_steps: int,
    backend: str = "pure",
) -> None:
    is_cuda = str(backend).strip().lower() == "cuda"
    seq_cap = MAX_CUDA_SEQUENCE_LENGTH if is_cuda else MAX_CPU_SEQUENCE_LENGTH
    batch_cap = MAX_CUDA_BATCH_SIZE if is_cuda else MAX_CPU_BATCH_SIZE
    steps_cap = MAX_CUDA_RESUME_STEPS if is_cuda else MAX_V10_STEPS

    if parameter_count < 0 or parameter_count > MAX_CPU_MODEL_PARAMETERS:
        raise ValueError(
            f"parameter count {parameter_count} exceeds cap {MAX_CPU_MODEL_PARAMETERS}"
        )
    if max_sequence_tokens <= 0 or max_sequence_tokens > seq_cap:
        raise ValueError(
            f"sequence length {max_sequence_tokens} exceeds cap {seq_cap}"
        )
    if batch_size <= 0 or batch_size > batch_cap:
        raise ValueError(f"batch_size must be in [1, {batch_cap}]")
    if additional_steps <= 0 or additional_steps > steps_cap:
        raise ValueError(f"new steps must be in [1, {steps_cap}]")
    if chunk_steps <= 0 or chunk_steps > MAX_V10_STEPS:
        raise ValueError(f"chunk_steps must be in [1, {MAX_V10_STEPS}]")


def validate_split_text_isolation(
    train_texts: Sequence[str],
    evaluation_splits: Dict[str, Sequence[str]],
) -> None:
    def normalized(texts: Sequence[str]) -> set[str]:
        return {
            re.sub(r"\s+", " ", text).strip().casefold()
            for text in texts
            if isinstance(text, str) and text.strip()
        }

    split_texts = {"train": normalized(train_texts)}
    split_texts.update(
        {name: normalized(texts) for name, texts in evaluation_splits.items()}
    )
    names = list(split_texts)
    for index, left in enumerate(names):
        for right in names[index + 1 :]:
            overlap = split_texts[left].intersection(split_texts[right])
            if overlap:
                raise ValueError(
                    f"normalized text overlap between {left} and {right}: {len(overlap)}"
                )


def validate_v11_dataset_isolation(dataset_dir: Path) -> Dict[str, Any]:
    from apps.core.native.dataset_v11 import DataAdapter, DatasetLeakageError
    from tools.gen_nagi_v11 import check_split_isolation

    adapter = DataAdapter(dataset_dir)
    try:
        adapter.validate_no_leakage()
    except DatasetLeakageError as exc:
        violations = getattr(exc, "violations", [])
        if violations and all(v.startswith("template_leakage:") for v in violations):
            raise ValueError(f"NAGI V11 split isolation failed: {exc}") from exc
        raise
    splits = adapter.load_all_splits()
    try:
        audit = check_split_isolation(splits)
    except ValueError as exc:
        raise ValueError(f"NAGI V11 split isolation failed: {exc}") from exc
    failed = [name for name, result in audit.items() if not result["isolation_pass"]]
    if failed:
        raise ValueError(
            "NAGI V11 split isolation failed: " + ", ".join(failed)
        )
    tokenizer = ByteTokenizer()
    max_sequence_tokens_by_split: Dict[str, int] = {}
    for name, rows in splits.items():
        lengths = []
        for row in rows:
            text = _extract_text_entry(row)
            if text is not None:
                lengths.append(len(tokenizer.encode(text, add_eos=True)))
        max_sequence_tokens_by_split[name] = max(lengths, default=0)
    return {
        "split_counts": {name: len(rows) for name, rows in splits.items()},
        "pair_count": len(audit),
        "max_sequence_tokens_by_split": max_sequence_tokens_by_split,
        "max_sequence_tokens": max(max_sequence_tokens_by_split.values()),
    }


def verify_and_reload(
    ckpt_path: Path,
    expected_sha256: Optional[str] = None,
    *,
    backend: str = "auto",
    device: Optional[Any] = None,
    freeze_lm_head: bool = False,
) -> Dict[str, Any]:
    actual_sha = sha256_file(ckpt_path)
    if expected_sha256 is not None and actual_sha != expected_sha256:
        raise ValueError(
            f"SHA-256 mismatch for {ckpt_path.name}: actual={actual_sha} expected={expected_sha256}"
        )

    tokenizer = ByteTokenizer()
    trainer = PureContinualTrainerV2.load_checkpoint(
        ckpt_path,
        tokenizer,
        expected_sha256=expected_sha256,
        resume_optimizer=True,
        restore_continual_state=True,
        backend=backend,
        device=device,
        freeze_lm_head=bool(freeze_lm_head),
    )
    expected_step = extract_step_from_name(ckpt_path)
    if expected_step >= 0 and trainer.global_step != expected_step:
        raise AssertionError(
            f"Reloaded global_step={trainer.global_step} != filename step={expected_step}"
        )
    optimizer_info = trainer.optimizer_resume_info
    if not optimizer_info.get("optimizer_state_complete"):
        raise AssertionError("Optimizer state was not completely restored")
    if optimizer_info.get("global_step_restored") != trainer.global_step:
        raise AssertionError("Checkpoint global_step was not restored consistently")

    precision_mode = (
        configure_gpu_precision(trainer.model.device)
        if trainer.model.device is not None
        else "pure_python"
    )
    placement = trainer.model.verify_device_placement()

    return {
        "trainer": trainer,
        "tokenizer": tokenizer,
        "checkpoint": str(ckpt_path),
        "sha256": actual_sha,
        "size_bytes": ckpt_path.stat().st_size,
        "global_step": trainer.global_step,
        "replay_buffer_len": len(trainer.replay_buffer),
        "has_anchor_params": bool(trainer.anchor_params),
        "has_importance_diag": bool(trainer.importance_diag),
        "optimizer_resume_info": dict(trainer.optimizer_resume_info),
        "active_lr": trainer._current_lr(trainer.global_step),
        "lr_decay_mode": trainer.lr_decay_mode,
        "min_lr_ratio": trainer.min_lr_ratio,
        "seed": trainer.seed,
        "rng_state_present": bool(trainer.optimizer_resume_info.get("rng_state_present", False)),
        "rng_state_restored": bool(trainer.optimizer_resume_info.get("rng_state_restored", False)),
        "python_rng_state_present": bool(
            trainer.optimizer_resume_info.get("python_rng_state_present", False)
        ),
        "python_rng_state_restored": bool(
            trainer.optimizer_resume_info.get("python_rng_state_restored", False)
        ),
        "torch_rng_state_present": bool(
            trainer.optimizer_resume_info.get("torch_rng_state_present", False)
        ),
        "torch_rng_state_restored": bool(
            trainer.optimizer_resume_info.get("torch_rng_state_restored", False)
        ),
        "backend": trainer.model.backend,
        "device": str(trainer.model.device) if trainer.model.device is not None else "pure_python",
        "precision_mode": precision_mode,
        "device_placement": placement,
    }


def _maybe_autogenerate_nagi_v11(
    path: Optional[Path],
    *,
    difficulty: str,
    seed: int,
    allow_autogenerate: bool,
) -> None:
    if path is None or path.is_file() or not allow_autogenerate:
        return
    if path.parent.name == "nagi_v11" and path.name in {
        "train.jsonl",
        "validation.jsonl",
        "unseen.jsonl",
        "ood.jsonl",
    }:
        from tools.gen_nagi_v11 import generate_dataset

        print(
            f"[DATA] {path} not found; generating deterministic NAGI v11 ({difficulty}) dataset at {path.parent}..."
        )
        manifest = generate_dataset(
            path.parent,
            seed=seed,
            difficulty=difficulty,
            overwrite=False,
        )
        print(
            f"[DATA] Generated NAGI v11 ({difficulty}): total={manifest['total_examples']} | "
            f"max_bytes={manifest['max_sft_utf8_bytes']} | content_sha256={manifest['content_sha256']}"
        )


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify, reload, evaluate, and continue training ZYRQUEN V2 from latest checkpoint."
    )
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--checkpoint", type=Path, default=None, help="Explicit checkpoint path")
    parser.add_argument("--baseline", type=Path, default=None, help="Optional baseline checkpoint for held-out comparison")
    parser.add_argument("--val-file", type=Path, default=None, help="Held-out validation JSON/JSONL file")
    parser.add_argument("--train-file", type=Path, default=None, help="Training dataset JSON/JSONL file")
    parser.add_argument("--target-step", type=int, default=None, help="Target global step when continuing training")
    parser.add_argument("--chunk-steps", type=int, default=25, help="Steps per checkpoint save")
    parser.add_argument("--freeze-lm-head", action="store_true", help="Freeze lm_head weights during continued training")
    parser.add_argument("--batch-size", type=int, default=3)
    parser.add_argument("--replay-ratio", type=float, default=0.5)
    parser.add_argument("--run-prefix", type=str, default=None, help="Output filename prefix")
    parser.add_argument(
        "--backend",
        type=str,
        choices=("auto", "cuda", "torch", "pytorch", "pure"),
        default=None,
        help="Optional backend override; dynamically set via torch.cuda.is_available() and torch.xla when omitted",
    )
    parser.add_argument("--device", type=str, default=None, help="Explicit torch device, e.g. cuda:0 or cpu")
    parser.add_argument("--require-cuda", action="store_true", help="Fail fast unless CUDA GPU backend is active")
    parser.add_argument("--verify-only", action="store_true", help="Only verify SHA-256 and fresh-runtime reload")
    parser.add_argument(
        "--v11-difficulty",
        choices=("standard", "hard", "extreme"),
        default="extreme",
        help="Difficulty tier when auto-generating missing data/nagi_v11 (default: extreme)",
    )
    parser.add_argument("--v11-seed", type=int, default=11042, help="Seed when auto-generating missing data/nagi_v11")
    parser.add_argument(
        "--no-auto-gen-v11",
        action="store_true",
        help="Disable automatic generation when data/nagi_v11/train.jsonl is missing",
    )
    parser.add_argument(
        "--no-auto-extend-context",
        action="store_true",
        help="Do not extend model max_seq_len automatically for long extreme reasoning examples",
    )
    parser.add_argument("--report-every", type=int, default=25, help="Print training telemetry every N steps")
    parser.add_argument("--lr", type=float, default=None, help="Override learning rate after checkpoint restore")
    parser.add_argument(
        "--lr-decay",
        type=str,
        choices=("legacy", "none", "cosine", "linear"),
        default=None,
        help="LR schedule mode after resume (legacy, none, cosine, or linear)",
    )
    parser.add_argument(
        "--lr-decay-steps",
        type=int,
        default=None,
        help="Decay span in steps from resumed global_step (defaults to target_step - global_step)",
    )
    parser.add_argument(
        "--min-lr-ratio",
        type=float,
        default=None,
        help="Minimum LR floor ratio during cosine/linear decay (0.0 to 1.0)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional deterministic RNG seed override after reload",
    )
    parser.add_argument("--approval-id", default=None, help="Tier-2 training.execute approval id (required to train)")
    parser.add_argument("--approval-db", default=None, help="WorkflowStore sqlite path holding the approval")
    args = parser.parse_args(argv)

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
        f"[0/4] Initialized       : backend={args.backend} ({env_info['detection_source']}) | "
        f"device={env_info['device']}"
        + (f" ({env_info['device_name']})" if env_info["device_name"] else "")
        + f" | precision={env_info['precision_mode']} | "
        f"cuda_init={env_info['cuda_initialized']} | xla_init={env_info['xla_initialized']}"
    )
    thread_info = enforce_cpu_thread_cap(MAX_CPU_THREADS)
    if args.backend != "pure" and thread_info["torch_threads"] is None:
        print("[ERROR] Unable to enforce the PyTorch CPU thread cap", file=sys.stderr)
        return 1
    if (
        thread_info["torch_threads"] is not None
        and thread_info["torch_threads"] > MAX_CPU_THREADS
    ):
        print(
            f"[ERROR] PyTorch CPU threads {thread_info['torch_threads']} exceed cap {MAX_CPU_THREADS}",
            file=sys.stderr,
        )
        return 1
    print(
        f"      CPU thread cap    : requested={MAX_CPU_THREADS} | "
        f"torch_threads={thread_info['torch_threads']}"
    )
    print(
        "      CUDA env          : "
        f"CUDA_VISIBLE_DEVICES={env_info.get('cuda_visible_devices')!r} | "
        f"CUDA_DEVICE_ORDER={env_info.get('cuda_device_order')} | "
        f"PYTORCH_CUDA_ALLOC_CONF={env_info.get('pytorch_cuda_alloc_conf')} | "
        f"CUDA_MODULE_LOADING={env_info.get('cuda_module_loading')}"
    )

    ckpt_path = args.checkpoint
    if ckpt_path is None:
        ckpt_path, expected_sha = find_latest_checkpoint(args.out_dir)
    else:
        expected_sha = resolve_expected_sha256(ckpt_path)

    print(f"[1/4] Selected checkpoint: {ckpt_path}")
    print(f"      Expected SHA-256  : {expected_sha or '(sidecar/manifest not recorded)'}")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    dir_report = verify_checkpoints(
        args.out_dir,
        pattern="*.json.gz",
        expected_overrides={
            k: v for k, v in KNOWN_CHECKPOINT_SHA256.items() if (args.out_dir / k).exists()
        },
        allow_empty=True,
    )
    print(
        f"[2/4] Directory check   : total={dir_report['total']} matched={dir_report['matched']} failed={dir_report['failed']}"
    )
    if dir_report["failed"] > 0:
        for entry in dir_report.get("entries", []):
            if entry.get("status") != "MATCH":
                print(
                    f"[ERROR] {entry.get('file')}: {entry.get('status')} ({entry.get('detail')})",
                    file=sys.stderr,
                )
        print(f"[ERROR] Checkpoint integrity check failed in {args.out_dir}", file=sys.stderr)
        return 2

    effective_device = args.device if args.device is not None else env_info["resolved_torch_device"]
    reloaded = verify_and_reload(
        ckpt_path,
        expected_sha256=expected_sha,
        backend=env_info["backend"],
        freeze_lm_head=bool(args.freeze_lm_head),
        device=effective_device,
    )
    trainer: PureContinualTrainerV2 = reloaded["trainer"]
    tokenizer: ByteTokenizer = reloaded["tokenizer"]
    if reloaded["backend"] != args.backend:
        raise AssertionError(
            f"Backend verification failed: expected '{args.backend}', got '{reloaded['backend']}'"
        )
    if args.backend == "cuda":
        if not trainer.model.is_cuda_backend:
            raise AssertionError(
                f"CUDA backend verification failed: model device is {reloaded['device']}"
            )
        if not reloaded["device_placement"].get("all_on_target_device", False):
            raise AssertionError(
                f"CUDA device placement check failed: {reloaded['device_placement']}"
            )
    opt_info = reloaded["optimizer_resume_info"]
    print(
        "[3/4] Reload verified   : "
        f"global_step={reloaded['global_step']} | "
        f"backend={reloaded['backend']} | "
        f"device={reloaded['device']} | "
        f"precision={reloaded['precision_mode']} | "
        f"size={reloaded['size_bytes']} | "
        f"replay={reloaded['replay_buffer_len']} | "
        f"anchor={reloaded['has_anchor_params']} | "
        f"importance={reloaded['has_importance_diag']}"
    )
    print(
        "      Optimizer / RNG   : "
        f"m_state={opt_info.get('m_state_present')} | "
        f"v_state={opt_info.get('v_state_present')} | "
        f"complete={opt_info.get('optimizer_state_complete')} | "
        f"rng_saved={reloaded['rng_state_present']} | "
        f"rng_restored={reloaded['rng_state_restored']} | "
        f"python_rng={reloaded['python_rng_state_present']}/{reloaded['python_rng_state_restored']} | "
        f"torch_rng={reloaded['torch_rng_state_present']}/{reloaded['torch_rng_state_restored']} | "
        f"seed={reloaded['seed']}"
    )

    if args.seed is not None:
        trainer.seed = int(args.seed)
        trainer.rng.seed(trainer.seed)
        print(f"      RNG override      : seed={trainer.seed}")

    if any(
        val is not None
        for val in (args.lr, args.lr_decay, args.lr_decay_steps, args.min_lr_ratio)
    ):
        resolved_decay_steps = args.lr_decay_steps
        if (
            resolved_decay_steps is None
            and args.lr_decay in ("cosine", "linear")
            and args.target_step is not None
            and args.target_step > trainer.global_step
        ):
            resolved_decay_steps = args.target_step - trainer.global_step
        lr_audit = trainer.configure_resume_lr(
            lr=args.lr,
            lr_decay=args.lr_decay,
            decay_steps=resolved_decay_steps,
            min_lr_ratio=args.min_lr_ratio,
            start_step=trainer.global_step,
        )
        expected_active_lr = trainer._current_lr(trainer.global_step)
        if trainer.optimizer is not None:
            for pg in trainer.optimizer.param_groups:
                want = 0.0 if pg.get("is_frozen") else expected_active_lr
                if abs(float(pg["lr"]) - want) > 1e-12:
                    raise AssertionError(
                        f"Optimizer param_group lr={pg['lr']} != expected {want}"
                    )
        print(
            "      LR override       : "
            f"active_lr={lr_audit['effective_lr']:.6f} | "
            f"base_lr={lr_audit['base_lr']:.6f} | "
            f"mode={lr_audit['lr_decay_mode']} | "
            f"min_ratio={lr_audit['min_lr_ratio']} | "
            f"start_step={lr_audit['lr_schedule_start_step']} | "
            f"decay_steps={lr_audit['lr_schedule_decay_steps']} | "
            f"opt_pg_lrs={lr_audit['optimizer_param_group_lrs']}"
        )
    else:
        opt_lrs = (
            [float(pg["lr"]) for pg in trainer.optimizer.param_groups]
            if trainer.optimizer is not None
            else [reloaded["active_lr"]]
        )
        print(
            "      LR schedule       : "
            f"active_lr={reloaded['active_lr']:.6f} | "
            f"base_lr={trainer.lr:.6f} | "
            f"mode={trainer.lr_decay_mode} | "
            f"min_ratio={trainer.min_lr_ratio} | "
            f"total_decay_steps={trainer.total_decay_steps} | "
            f"opt_pg_lrs={opt_lrs}"
        )

    _maybe_autogenerate_nagi_v11(
        args.val_file,
        difficulty=args.v11_difficulty,
        seed=args.v11_seed,
        allow_autogenerate=not args.no_auto_gen_v11,
    )
    _maybe_autogenerate_nagi_v11(
        args.train_file,
        difficulty=args.v11_difficulty,
        seed=args.v11_seed,
        allow_autogenerate=not args.no_auto_gen_v11,
    )

    val_texts: Optional[List[str]] = None
    if args.val_file is not None:
        val_texts = load_texts_from_file(args.val_file)

    training_configured = (
        not args.verify_only
        and args.train_file is not None
        and args.target_step is not None
    )
    train_texts: Optional[List[str]] = None
    if training_configured:
        train_texts = load_texts_from_file(args.train_file)

    training_requested = bool(
        training_configured
        and args.target_step is not None
        and args.target_step > trainer.global_step
    )
    if training_requested:
        try:
            evaluation_splits = {"validation": val_texts} if val_texts is not None else {}
            validate_split_text_isolation(train_texts or [], evaluation_splits)
            v11_max_sequence_tokens = 0
            if (
                args.train_file.name == "train.jsonl"
                and args.val_file is not None
                and args.val_file.name == "validation.jsonl"
                and args.train_file.resolve().parent == args.val_file.resolve().parent
            ):
                dataset_dir = args.train_file.resolve().parent
                manifest_path = dataset_dir / "manifest.json"
                if manifest_path.is_file():
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    if isinstance(manifest, dict) and manifest.get("dataset") == "nagi_v11":
                        isolation = validate_v11_dataset_isolation(dataset_dir)
                        print(
                            f"      V11 isolation     : PASS | "
                            f"splits={isolation['split_counts']} | pairs={isolation['pair_count']} | "
                            f"max_tokens={isolation['max_sequence_tokens_by_split']}"
                        )
                        v11_max_sequence_tokens = isolation["max_sequence_tokens"]

            measured_texts = list(train_texts or []) + list(trainer.replay_buffer)
            if val_texts is not None:
                measured_texts.extend(val_texts)
            max_sequence_tokens = max(
                len(tokenizer.encode(text, add_eos=True)) for text in measured_texts
            )
            max_sequence_tokens = max(max_sequence_tokens, v11_max_sequence_tokens)
            effective_sequence_tokens = (
                min(max_sequence_tokens, trainer.model.cfg.max_seq_len)
                if args.no_auto_extend_context
                else max_sequence_tokens
            )
            validate_resume_training_budget(
                parameter_count=trainer.model.parameter_count(),
                max_sequence_tokens=effective_sequence_tokens,
                batch_size=args.batch_size,
                additional_steps=args.target_step - trainer.global_step,
                chunk_steps=args.chunk_steps,
                backend=args.backend,
            )
        except (OSError, ValueError, KeyError) as exc:
            print(f"[ERROR] Resume preflight failed: {exc}", file=sys.stderr)
            return 1

    if val_texts is not None:
        if not args.no_auto_extend_context:
            max_val_len = max(len(tokenizer.encode(t, add_eos=True)) for t in val_texts)
            if max_val_len > trainer.model.cfg.max_seq_len:
                prev_len = trainer.model.cfg.max_seq_len
                trainer.model.extend_context(max_val_len)
                print(f"[CONTEXT] Extended max_seq_len for val_file: {prev_len} -> {trainer.model.cfg.max_seq_len}")
        cand_eval = trainer.model.evaluate_texts(tokenizer, val_texts)
        print(f"      Candidate eval    : {json.dumps(cand_eval)}")
        if args.baseline is not None and args.baseline.is_file():
            base_reloaded = verify_and_reload(
                args.baseline,
                expected_sha256=resolve_expected_sha256(args.baseline),
                backend=env_info["backend"],
                device=effective_device,
            )
            if base_reloaded["trainer"].model.cfg.max_seq_len < trainer.model.cfg.max_seq_len:
                base_reloaded["trainer"].model.extend_context(trainer.model.cfg.max_seq_len)
            base_eval = base_reloaded["trainer"].model.evaluate_texts(tokenizer, val_texts)
            print(f"      Baseline eval     : {json.dumps(base_eval)}")

    if args.verify_only or args.train_file is None or args.target_step is None:
        print("[4/4] Training skipped  : pass --train-file and --target-step (without --verify-only) to continue training.")
        return 0

    assert train_texts is not None
    max_train_len = max(len(tokenizer.encode(t, add_eos=True)) for t in train_texts)
    if max_train_len > trainer.model.cfg.max_seq_len:
        if not args.no_auto_extend_context:
            prev_len = trainer.model.cfg.max_seq_len
            trainer.model.extend_context(max_train_len)
            print(f"[CONTEXT] Extended max_seq_len (NTK-RoPE): {prev_len} -> {trainer.model.cfg.max_seq_len}")
        else:
            print(
                f"[WARN] Dataset max tokens ({max_train_len}) > model max_seq_len ({trainer.model.cfg.max_seq_len}); "
                "long examples will be truncated.",
                file=sys.stderr,
            )

    start_step = trainer.global_step
    if args.target_step <= start_step:
        print(f"[4/4] Nothing to do     : current step {start_step} >= target {args.target_step}")
        return 0

    # Fail-closed Tier-2 gate: no valid single-use ticket bound to this data + base checkpoint -> no training.
    from training_gate import gate_or_block  # noqa: E402

    blocked = gate_or_block(
        approval_id=args.approval_id,
        approval_db=args.approval_db,
        data_path=args.train_file,
        base_checkpoint_sha256=str(reloaded["sha256"]),
    )
    if blocked is not None:
        return blocked

    prefix = args.run_prefix or f"v2_teacher_transfer_run{start_step}"
    print(f"[4/4] Continuing training from step {start_step} -> {args.target_step} ({len(train_texts)} examples)")

    while trainer.global_step < args.target_step:
        step_budget = min(args.chunk_steps, args.target_step - trainer.global_step)
        stats = trainer.train_steps(
            train_texts,
            steps=step_budget,
            batch_size=args.batch_size,
            replay_ratio=args.replay_ratio,
            report_every=args.report_every,
        )
        if trainer.model.device is not None:
            accelerator_sync_step(trainer.model.device, sync_cuda=True)
        out_ckpt = args.out_dir / f"{prefix}_step{trainer.global_step}.json.gz"
        _, digest = trainer.save_checkpoint(out_ckpt)
        print(
            f"STEP {trainer.global_step} | loss={stats['final_loss']:.4f} | file={out_ckpt.name} | sha256={digest}"
        )

    if val_texts is not None:
        post_eval = trainer.model.evaluate_texts(tokenizer, val_texts)
        print(f"      Post-resume eval  : {json.dumps(post_eval)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
