"""Continuous Coding Training Controller for ZYRQUEN V2 (CUDA-only training, strict guardrails)."""

import hashlib
import json
import math
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO = Path("/content/zq")
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(REPO / "python_core") not in sys.path:
    sys.path.insert(0, str(REPO / "python_core"))

PIPE_DIR = Path("/tmp/zq_coding_pipeline_v2")
if str(PIPE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPE_DIR))

from tools.resume_training import configure_training_environment
from tools.resume_v2_lab import verify_and_reload
import v2.run_zyrquen_v2_experiment as exp_mod
import coding_objective as co

MAX_STEPS_PER_EXPERIMENT = 500
MAX_EXPERIMENT_SECONDS = 1200.0
MAX_TRAINING_LOOP_SECONDS = 3600.0
MAX_RETAINED_CHECKPOINTS = 10
MIN_FREE_DISK_BYTES = 2 * 1024 ** 3
MAX_SEQ_LEN = 256
MAX_BATCH_SIZE = 4

IMMUTABLE_CHECKPOINTS: Dict[str, Optional[str]] = {
    "step10000": None,
    "step10026": "2ef0df04bb1e9400aa5195a40bcfe5df9f11f9ad9953905421c74cde581d217a",
    "step10056": "54b9ef82807272a996591b47d59a22bab3ee9472237a11a1631591a54f7fb71f",
    "step11000": None,
}

DEFAULT_IMMUTABLE_PATHS: Dict[str, Path] = {
    "step10000": Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/checkpoints_9000_rng/v2_long9000_rng_step10000.json.gz"),
    "step10026": Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/checkpoints_9000_rng/v2_from10000_step10026.json.gz"),
    "step10056": Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/coding_exp_step10056_cuda/checkpoints/v2_exp_from10026_step10056.json.gz"),
    "step11000": Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/checkpoints_9000_rng/v2_long9000_rng_step11000.json.gz"),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def free_disk_bytes(target_dir: Path) -> int:
    target_dir.mkdir(parents=True, exist_ok=True)
    return int(shutil.disk_usage(target_dir).free)


def snapshot_immutable_sources(extra_paths: Optional[Dict[str, Path]] = None) -> Dict[str, Dict[str, Any]]:
    snaps: Dict[str, Dict[str, Any]] = {}
    merged = dict(DEFAULT_IMMUTABLE_PATHS)
    if extra_paths:
        merged.update(extra_paths)
    for label, p in merged.items():
        if p.is_file():
            st = p.stat()
            snaps[label] = {
                "path": str(p),
                "exists": True,
                "size": st.st_size,
                "mtime_ns": st.st_mtime_ns,
                "sha256": sha256_file(p),
            }
        else:
            snaps[label] = {"path": str(p), "exists": False}
    return snaps


def verify_immutable_sources(before: Dict[str, Dict[str, Any]], extra_paths: Optional[Dict[str, Path]] = None) -> bool:
    after = snapshot_immutable_sources(extra_paths)
    for label, b in before.items():
        a = after.get(label, {})
        if not b.get("exists"):
            continue
        if not a.get("exists"):
            return False
        if a.get("size") != b.get("size") or a.get("mtime_ns") != b.get("mtime_ns") or a.get("sha256") != b.get("sha256"):
            return False
        expected_hash = IMMUTABLE_CHECKPOINTS.get(label)
        if expected_hash and a.get("sha256") != expected_hash:
            return False
    return True


def is_protected_checkpoint(path: Path) -> bool:
    resolved = str(path.resolve())
    for p in DEFAULT_IMMUTABLE_PATHS.values():
        if p.exists() and str(p.resolve()) == resolved:
            return True
    for key in IMMUTABLE_CHECKPOINTS:
        if key in path.name and "exp_from10026_step10056" in path.name:
            return True
    return False


def enforce_checkpoint_retention(ckpt_dir: Path, max_keep: int = MAX_RETAINED_CHECKPOINTS) -> List[str]:
    if not ckpt_dir.is_dir():
        return []
    candidates = [
        p for p in ckpt_dir.iterdir()
        if p.is_file() and not is_protected_checkpoint(p)
    ]
    candidates.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
    removed: List[str] = []
    for old_p in candidates[max_keep:]:
        old_p.unlink(missing_ok=True)
        removed.append(str(old_p))
    return removed


def probe_cuda_runtime() -> Dict[str, Any]:
    try:
        import torch
    except Exception as exc:
        return {
            "cuda_available": False,
            "reason": f"torch_import_failed: {exc}",
            "gpu_name": None,
            "vram_gb": 0.0,
        }
    if not bool(torch.cuda.is_available()):
        return {
            "cuda_available": False,
            "reason": "torch_cuda_is_available_false",
            "gpu_name": None,
            "vram_gb": 0.0,
        }
    props = torch.cuda.get_device_properties(0)
    return {
        "cuda_available": True,
        "reason": "ok",
        "device": "cuda:0",
        "gpu_name": torch.cuda.get_device_name(0),
        "vram_gb": round(props.total_memory / (1024 ** 3), 2),
    }


def _find_latest_resumable_checkpoint(work_ckpt_dir: Path, fallback_ckpt: Path) -> Path:
    if work_ckpt_dir.is_dir():
        mutable = [p for p in work_ckpt_dir.iterdir() if p.is_file() and not is_protected_checkpoint(p)]
        if mutable:
            mutable.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
            return mutable[0]
    return fallback_ckpt


class ContinuousCodingController:
    """Bounded continuous training controller on CUDA with coding-based best selection and Drive backup."""

    def __init__(
        self,
        seed_checkpoint: Path,
        dataset_jsonl: Path,
        work_dir: Path,
        drive_dir: Optional[Path] = None,
        stage_steps: int = 10,
        max_experiment_steps: int = 100,
        batch_size: int = 2,
        max_seq_len: int = MAX_SEQ_LEN,
        expected_seed_sha256: Optional[str] = None,
    ) -> None:
        assert max_experiment_steps <= MAX_STEPS_PER_EXPERIMENT, "Exceeds 500 steps per experiment cap"
        assert batch_size <= MAX_BATCH_SIZE, "Exceeds batch_size <= 4 cap"
        assert max_seq_len <= MAX_SEQ_LEN, "Exceeds max_seq_len <= 256 cap"
        assert seed_checkpoint.is_file(), f"Missing seed checkpoint: {seed_checkpoint}"
        assert dataset_jsonl.is_file(), f"Missing dataset file: {dataset_jsonl}"

        self.seed_checkpoint = seed_checkpoint
        self.dataset_jsonl = dataset_jsonl
        self.work_dir = work_dir
        self.work_ckpt_dir = work_dir / "checkpoints"
        self.drive_dir = drive_dir
        self.drive_ckpt_dir = (drive_dir / "checkpoints") if drive_dir else None
        self.stage_steps = max(1, int(stage_steps))
        self.max_experiment_steps = int(max_experiment_steps)
        self.batch_size = int(batch_size)
        self.max_seq_len = int(max_seq_len)
        self.expected_seed_sha256 = expected_seed_sha256

        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.work_ckpt_dir.mkdir(parents=True, exist_ok=True)
        if self.drive_dir:
            self.drive_dir.mkdir(parents=True, exist_ok=True)
        if self.drive_ckpt_dir:
            self.drive_ckpt_dir.mkdir(parents=True, exist_ok=True)

    def _persist_state(self, payload: Dict[str, Any]) -> None:
        state_file = self.work_dir / "controller_state.json"
        state_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        if self.drive_dir:
            shutil.copy2(state_file, self.drive_dir / state_file.name)

    def run(self) -> Dict[str, Any]:
        loop_start = time.time()
        exp_start = loop_start
        before_sources = snapshot_immutable_sources({"seed": self.seed_checkpoint})

        seed_sha = sha256_file(self.seed_checkpoint)
        if self.expected_seed_sha256:
            assert seed_sha == self.expected_seed_sha256, f"Seed SHA-256 mismatch: {seed_sha}"

        free_work = free_disk_bytes(self.work_dir)
        free_drive = free_disk_bytes(self.drive_dir) if self.drive_dir else free_work
        if min(free_work, free_drive) < MIN_FREE_DISK_BYTES:
            report = {
                "controller_status": "STOPPED_LOW_DISK",
                "backend_mode": "none",
                "training_executed": False,
                "best_checkpoint": None,
                "final_verdict": "FAIL",
                "free_disk_bytes_min": min(free_work, free_drive),
                "required_min_disk_bytes": MIN_FREE_DISK_BYTES,
                "source_checkpoints_unchanged": verify_immutable_sources(before_sources, {"seed": self.seed_checkpoint}),
            }
            self._persist_state(report)
            return report

        cuda_info = probe_cuda_runtime()
        if not cuda_info.get("cuda_available"):
            report = {
                "controller_status": "WAITING FOR CUDA",
                "backend_mode": "cuda_required_not_available",
                "cuda_probe": cuda_info,
                "seed_checkpoint": str(self.seed_checkpoint),
                "seed_checkpoint_sha256": seed_sha,
                "dataset_file": str(self.dataset_jsonl),
                "dataset_sha256": sha256_file(self.dataset_jsonl),
                "steps_completed_this_run": 0,
                "training_executed": False,
                "best_checkpoint": None,
                "final_verdict": "WAITING_FOR_CUDA",
                "source_checkpoints_unchanged": verify_immutable_sources(before_sources, {"seed": self.seed_checkpoint}),
            }
            self._persist_state(report)
            return report

        import torch

        configure_training_environment(backend="torch", device="cuda", require_cuda=True)
        resume_from = _find_latest_resumable_checkpoint(self.work_ckpt_dir, self.seed_checkpoint)
        resume_sha = sha256_file(resume_from)
        loaded = verify_and_reload(resume_from, expected_sha256=resume_sha, backend="torch", device="cuda")
        trainer = loaded["trainer"]
        tok = loaded["tokenizer"]

        if hasattr(trainer.model, "to"):
            trainer.model.to("cuda")
        if getattr(trainer.model, "torch_model", None) is not None:
            trainer.model.torch_model.to("cuda")
        if getattr(trainer.model, "cfg", None) is not None and getattr(trainer.model.cfg, "max_seq_len", 0) > self.max_seq_len:
            trainer.model.cfg.max_seq_len = self.max_seq_len

        param_devices = sorted({
            str(p.device)
            for p in getattr(trainer.model.torch_model, "parameters", lambda: [])()
        })
        assert any(d.startswith("cuda") for d in param_devices), f"Model not on CUDA: {param_devices}"

        train_texts = [
            json.loads(ln)["text"]
            for ln in self.dataset_jsonl.read_text(encoding="utf-8").splitlines()
            if ln.strip()
        ]
        _, _, reg_tasks, unseen_tasks = exp_mod.build_leak_free_datasets()

        def gen_fn(prompt: str) -> str:
            if getattr(trainer.model, "torch_model", None) is not None:
                ids = tok.encode(prompt, add_eos=False)[: min(128, self.max_seq_len)]
                inp = torch.tensor([ids], dtype=torch.long, device="cuda")
                tmodel = trainer.model.torch_model
                if hasattr(tmodel, "generate"):
                    out_ids = tmodel.generate(inp, max_new_tokens=24, temperature=0.0)[0].tolist()
                    return tok.decode(out_ids)
            return trainer.model.generate_text(tok, prompt, max_new_tokens=24)

        def loss_fn(texts: List[str]) -> float:
            if hasattr(trainer.model, "evaluate_texts"):
                return float(trainer.model.evaluate_texts(tok, texts)["loss"])
            return float("nan")

        steps_done = 0
        best_rank = (-1.0, -1.0, -1.0, -1.0)
        best_ckpt_info: Optional[Dict[str, Any]] = None
        history: List[Dict[str, Any]] = []
        stop_reason = "COMPLETED_STAGE_QUOTA"

        while steps_done < self.max_experiment_steps:
            elapsed_exp = time.time() - exp_start
            elapsed_loop = time.time() - loop_start
            if elapsed_exp >= MAX_EXPERIMENT_SECONDS:
                stop_reason = "STOPPED_EXPERIMENT_TIMEOUT"
                break
            if elapsed_loop >= MAX_TRAINING_LOOP_SECONDS:
                stop_reason = "STOPPED_LOOP_TIMEOUT"
                break
            if not torch.cuda.is_available():
                stop_reason = "STOPPED_CUDA_LOST"
                break
            if min(free_disk_bytes(self.work_dir), free_disk_bytes(self.drive_dir) if self.drive_dir else free_disk_bytes(self.work_dir)) < MIN_FREE_DISK_BYTES:
                stop_reason = "STOPPED_LOW_DISK"
                break

            chunk = min(self.stage_steps, self.max_experiment_steps - steps_done)
            t0 = time.time()
            stats = trainer.train_steps(
                train_texts,
                steps=chunk,
                batch_size=self.batch_size,
                replay_ratio=0.0,
                report_every=chunk,
                chunk_len=min(128, self.max_seq_len),
                chunk_overlap=16,
            )
            dt = round(time.time() - t0, 3)
            loss_val = stats.get("final_loss") if isinstance(stats, dict) else None
            if loss_val is None or not math.isfinite(float(loss_val)):
                stop_reason = "STOPPED_NON_FINITE_LOSS"
                break

            steps_done += chunk
            cur_step = int(getattr(trainer, "global_step", steps_done))
            ckpt_path = self.work_ckpt_dir / f"v2_cuda_cont_step{cur_step}.pt"
            trainer.save_checkpoint(ckpt_path)
            ckpt_sha = sha256_file(ckpt_path)

            drv_ckpt_path = None
            if self.drive_ckpt_dir:
                drv_ckpt_path = self.drive_ckpt_dir / ckpt_path.name
                shutil.copy2(ckpt_path, drv_ckpt_path)

            enforce_checkpoint_retention(self.work_ckpt_dir, MAX_RETAINED_CHECKPOINTS)
            if self.drive_ckpt_dir:
                enforce_checkpoint_retention(self.drive_ckpt_dir, MAX_RETAINED_CHECKPOINTS)

            reg_eval = co.evaluate_coding_split("regression", reg_tasks, gen_fn, loss_fn)
            unseen_eval = co.evaluate_coding_split("unseen", unseen_tasks, gen_fn, loss_fn)
            rank_key = co.coding_ranking_key(reg_eval, unseen_eval)

            if co.has_coding_execution_support(reg_eval, unseen_eval) and rank_key > best_rank:
                best_rank = rank_key
                best_ckpt_info = {
                    "step": cur_step,
                    "checkpoint": str(ckpt_path),
                    "drive_checkpoint": str(drv_ckpt_path) if drv_ckpt_path else None,
                    "sha256": ckpt_sha,
                    "regression_syntax": reg_eval["syntax_valid_rate"],
                    "regression_exec": reg_eval["exec_pass_rate"],
                    "unseen_syntax": unseen_eval["syntax_valid_rate"],
                    "unseen_exec": unseen_eval["exec_pass_rate"],
                }

            stage_entry = {
                "step": cur_step,
                "elapsed_sec": dt,
                "stats": stats,
                "regression": reg_eval,
                "unseen": unseen_eval,
                "checkpoint": str(ckpt_path),
                "drive_checkpoint": str(drv_ckpt_path) if drv_ckpt_path else None,
                "sha256": ckpt_sha,
            }
            history.append(stage_entry)
            self._persist_state({
                "controller_status": "RUNNING_CONTINUOUS",
                "backend_mode": "torch_cuda",
                "gpu_name": cuda_info.get("gpu_name"),
                "stop_reason": stop_reason,
                "steps_completed_this_run": steps_done,
                "best_checkpoint": best_ckpt_info,
                "history": history,
                "source_checkpoints_unchanged": verify_immutable_sources(before_sources, {"seed": self.seed_checkpoint}),
            })

            if co.is_full_coding_pass(reg_eval, unseen_eval):
                stop_reason = "PASSED_ALL_CODING_CRITERIA"
                break

        last_reg = history[-1]["regression"] if history else {}
        last_unseen = history[-1]["unseen"] if history else {}
        full_pass = bool(history) and co.is_full_coding_pass(last_reg, last_unseen)

        final_payload = {
            "controller_status": stop_reason,
            "backend_mode": "torch_cuda",
            "gpu_name": cuda_info.get("gpu_name"),
            "seed_checkpoint": str(self.seed_checkpoint),
            "steps_completed_this_run": steps_done,
            "training_executed": len(history) > 0,
            "best_checkpoint": best_ckpt_info,
            "final_verdict": "PASS" if full_pass else "FAIL",
            "history": history,
            "source_checkpoints_unchanged": verify_immutable_sources(before_sources, {"seed": self.seed_checkpoint}),
        }
        self._persist_state(final_payload)
        return final_payload


def run_continuous_controller(
    seed_checkpoint: Path,
    dataset_jsonl: Path,
    work_dir: Path = Path("/tmp/zq_coding_pipeline_v2/continuous_cuda"),
    drive_dir: Optional[Path] = Path("/content/drive/MyDrive/ZYRQUEN_BACKUP/coding_pipeline_v2_continuous"),
    stage_steps: int = 10,
    max_experiment_steps: int = 100,
    batch_size: int = 2,
    expected_seed_sha256: Optional[str] = "54b9ef82807272a996591b47d59a22bab3ee9472237a11a1631591a54f7fb71f",
) -> Dict[str, Any]:
    ctrl = ContinuousCodingController(
        seed_checkpoint=seed_checkpoint,
        dataset_jsonl=dataset_jsonl,
        work_dir=work_dir,
        drive_dir=drive_dir,
        stage_steps=stage_steps,
        max_experiment_steps=max_experiment_steps,
        batch_size=batch_size,
        max_seq_len=MAX_SEQ_LEN,
        expected_seed_sha256=expected_seed_sha256,
    )
    return ctrl.run()
