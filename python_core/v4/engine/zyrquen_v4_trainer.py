"""Complete ZYRQUEN V4 Continual Trainer (GPU PyTorch + Pure-Python Fallback).

Supports:
  - PyTorch CUDA / TPU / CPU training on NativeTransformerLMV2
  - Optimizer & Scheduler full state persistence & resume
  - Gradient clipping + NaN/Inf halt
  - EWC consolidation + StructuralReplayBuffer (pinned anchors + failure weighting)
  - Periodic evaluation hooks & SHA-256 non-overwriting checkpoints
"""

from __future__ import annotations

import gzip
import json
import math
import random
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_PYTHON_CORE = Path(__file__).resolve().parents[2]
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (_REPO_ROOT, _PYTHON_CORE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

try:
    import torch
    import torch.nn.functional as F

    TORCH_AVAILABLE = True
except ModuleNotFoundError:
    torch = None  # type: ignore[assignment]
    F = None  # type: ignore[assignment]
    TORCH_AVAILABLE = False

from checkpoint_hash import compute_file_sha256, save_checkpoint_sha256  # noqa: E402
from v2.zyrquen_v2_model import NativeTransformerLMV2, ZyrquenV2Config  # noqa: E402
from v2.zyrquen_v2_pure import PureContinualTrainerV2, PureNativeTransformerLMV2, PureZyrquenV2Config  # noqa: E402
from v2.zyrquen_v2_trainer import IGNORE_INDEX, ByteTokenizer, CodingTask  # noqa: E402
from v4.engine.structural_replay import StructuralReplayBuffer  # noqa: E402
from v4.models.native_transformer_v2 import StructuralNativeModelV4, _torch_load_cpu  # noqa: E402


class ZyrquenV4Trainer:
    """Unified V4 Trainer wrapping PyTorch GPU or Pure-Python stdlib execution cleanly."""

    def __init__(
        self,
        model_v4: StructuralNativeModelV4,
        *,
        lr: float = 3e-4,
        min_lr_ratio: float = 0.15,
        warmup_steps: int = 16,
        total_decay_steps: int = 1000,
        weight_decay: float = 0.02,
        consolidation_lambda: float = 0.01,
        replay_capacity: int = 512,
        seed: int = 42,
        protected_tasks: Optional[Sequence[CodingTask]] = None,
    ) -> None:
        self.model_v4 = model_v4
        self.tokenizer = model_v4.tokenizer
        self.backend = model_v4.backend
        self.lr = float(lr)
        self.min_lr_ratio = float(min_lr_ratio)
        self.warmup_steps = max(1, int(warmup_steps))
        self.total_decay_steps = max(self.warmup_steps + 1, int(total_decay_steps))
        self.weight_decay = float(weight_decay)
        self.consolidation_lambda = float(consolidation_lambda)
        self.seed = int(seed)
        self.rng = random.Random(self.seed)
        self.global_step: int = 0
        self.resume_limitations: List[str] = []

        self.replay = StructuralReplayBuffer(
            max_size=replay_capacity,
            seed=self.seed,
            protected_tasks=protected_tasks,
        )

        if self.backend == "pytorch" and TORCH_AVAILABLE:
            self.device = model_v4.device
            self.optimizer = torch.optim.AdamW(
                self.model_v4.model.parameters(),
                lr=self.lr,
                betas=(0.9, 0.95),
                weight_decay=self.weight_decay,
            )

            def _lr_lambda(step: int) -> float:
                if step < self.warmup_steps:
                    return max(self.min_lr_ratio, float(step + 1) / float(self.warmup_steps))
                if step >= self.total_decay_steps:
                    return self.min_lr_ratio
                progress = float(step - self.warmup_steps) / float(
                    self.total_decay_steps - self.warmup_steps
                )
                cosine = 0.5 * (1.0 + math.cos(math.pi * progress))
                return self.min_lr_ratio + (1.0 - self.min_lr_ratio) * cosine

            self.scheduler = torch.optim.lr_scheduler.LambdaLR(
                self.optimizer, lr_lambda=_lr_lambda
            )
            self.anchor_params: Dict[str, Any] = {}
            self.importance_diag: Dict[str, Any] = {}
            self._pure_trainer: Optional[PureContinualTrainerV2] = None
        else:
            self.device = "cpu"
            self.optimizer = None
            self.scheduler = None
            self.anchor_params = {}
            self.importance_diag = {}
            self._pure_trainer = PureContinualTrainerV2(
                model=model_v4.model,
                tokenizer=self.tokenizer,
                lr=max(self.lr, 0.005) if self.lr < 1e-3 else self.lr,
                min_lr_ratio=self.min_lr_ratio,
                warmup_steps=self.warmup_steps,
                total_decay_steps=self.total_decay_steps,
                weight_decay=self.weight_decay,
                replay_capacity=replay_capacity,
                consolidation_lambda=self.consolidation_lambda,
                seed=self.seed,
            )

    def _encode_batch_torch(self, texts: List[str]):
        max_len = int(self.model_v4.model.cfg.max_seq_len)
        encoded = [self.tokenizer.encode(t, add_eos=True)[:max_len] for t in texts]
        longest = max((len(seq) for seq in encoded), default=2)
        longest = max(2, min(longest, max_len))
        pad_id = self.tokenizer.pad_id

        inp_rows, tgt_rows, mask_rows = [], [], []
        for seq in encoded:
            pad_len = longest - len(seq)
            padded = seq + [pad_id] * pad_len
            inp_rows.append(padded[:-1])
            tgt_rows.append(
                [tok if tok != pad_id else IGNORE_INDEX for tok in padded[1:]]
            )
            mask_rows.append([tok != pad_id for tok in padded[:-1]])
        return (
            torch.tensor(inp_rows, dtype=torch.long, device=self.device),
            torch.tensor(tgt_rows, dtype=torch.long, device=self.device),
            torch.tensor(mask_rows, dtype=torch.bool, device=self.device),
        )

    def snapshot_consolidation_state(self, texts: List[str], batch_size: int = 4) -> None:
        if self.backend != "pytorch" or not TORCH_AVAILABLE:
            assert self._pure_trainer is not None
            self._pure_trainer.snapshot_consolidation_state(texts)
            return

        model = self.model_v4.model
        self.anchor_params = {
            name: param.detach().clone()
            for name, param in model.named_parameters()
            if param.requires_grad
        }
        acc_imp = {
            name: torch.zeros_like(param, device=self.device)
            for name, param in model.named_parameters()
            if param.requires_grad
        }
        if not texts:
            self.importance_diag = acc_imp
            return

        model.train()
        self.optimizer.zero_grad(set_to_none=True)
        batches = 0
        for i in range(0, len(texts), batch_size):
            x, y, mask = self._encode_batch_torch(texts[i : i + batch_size])
            if x.shape[1] < 1:
                continue
            logits = model(x, attention_mask=mask)
            loss = F.cross_entropy(
                logits.reshape(-1, logits.shape[-1]),
                y.reshape(-1),
                ignore_index=IGNORE_INDEX,
            )
            loss.backward()
            for name, param in model.named_parameters():
                if param.requires_grad and param.grad is not None:
                    acc_imp[name] += param.grad.detach() ** 2
            self.optimizer.zero_grad(set_to_none=True)
            batches += 1

        denom = max(batches, 1)
        self.importance_diag = {k: v / denom for k, v in acc_imp.items()}

    def _consolidation_penalty_torch(self):
        if not self.anchor_params or self.consolidation_lambda <= 0.0:
            return torch.tensor(0.0, device=self.device)
        pen = torch.tensor(0.0, device=self.device)
        for name, param in self.model_v4.model.named_parameters():
            if param.requires_grad and name in self.anchor_params:
                imp = self.importance_diag.get(name, 1.0)
                pen = pen + (imp * (param - self.anchor_params[name]) ** 2).sum()
        return self.consolidation_lambda * pen

    def train_steps(
        self,
        train_texts: List[str],
        *,
        steps: int = 40,
        batch_size: int = 4,
        replay_ratio: float = 0.5,
        grad_clip: float = 1.0,
        eval_every: int = 0,
        eval_callback: Optional[Callable[[int, float], None]] = None,
    ) -> Dict[str, Any]:
        if not train_texts:
            return {"steps": 0, "final_loss": 0.0, "global_step": self.global_step}

        if self.backend != "pytorch" or not TORCH_AVAILABLE:
            assert self._pure_trainer is not None
            last_loss = 0.0
            done = 0
            chunk = eval_every if eval_every > 0 else steps
            while done < steps:
                cur_chunk = min(chunk, steps - done)
                self._pure_trainer.replay_buffer = self.replay.sample_texts(
                    max(batch_size, len(self.replay.pinned))
                )
                st = self._pure_trainer.train_steps(
                    train_texts,
                    steps=cur_chunk,
                    batch_size=min(batch_size, 3),
                    replay_ratio=replay_ratio,
                    max_grad_norm=grad_clip,
                )
                done += cur_chunk
                self.global_step = int(self._pure_trainer.global_step)
                last_loss = float(st["final_loss"])
                if eval_callback is not None:
                    eval_callback(self.global_step, last_loss)
            self.replay.push_many(train_texts, failure_reason="curriculum", priority=1.0)
            return {
                "steps": steps,
                "final_loss": round(last_loss, 4),
                "global_step": self.global_step,
            }

        model = self.model_v4.model
        model.train()
        last_loss = 0.0
        for local_step in range(1, steps + 1):
            n_replay = 0
            if len(self.replay) > 0 and replay_ratio > 0.0:
                n_replay = min(int(round(batch_size * replay_ratio)), batch_size)
            n_fresh = max(1, batch_size - n_replay)
            chosen = self.rng.choices(train_texts, k=n_fresh)
            if n_replay > 0:
                chosen = chosen + self.replay.sample_texts(n_replay)

            x, y, mask = self._encode_batch_torch(chosen)
            if x.shape[1] < 1:
                continue

            self.optimizer.zero_grad(set_to_none=True)
            logits = model(x, attention_mask=mask)
            ce_loss = F.cross_entropy(
                logits.reshape(-1, logits.shape[-1]),
                y.reshape(-1),
                ignore_index=IGNORE_INDEX,
            )
            total_loss = ce_loss + self._consolidation_penalty_torch()
            if torch.isnan(total_loss) or torch.isinf(total_loss):
                raise RuntimeError("Training halted: NaN/Inf loss detected")

            total_loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), grad_clip)
            self.optimizer.step()
            from v2.tpu_backend import tpu_sync_step

            tpu_sync_step(self.device)
            self.scheduler.step()
            self.global_step += 1
            last_loss = float(ce_loss.item())

            if eval_every > 0 and local_step % eval_every == 0 and eval_callback is not None:
                eval_callback(self.global_step, last_loss)
                model.train()

        self.replay.push_many(train_texts, failure_reason="curriculum", priority=1.0)
        return {
            "steps": steps,
            "final_loss": round(last_loss, 4),
            "global_step": self.global_step,
        }

    def save_checkpoint(self, path: str | Path) -> Tuple[Path, str]:
        out_path = Path(path)
        if out_path.exists():
            raise FileExistsError(f"Refusing to overwrite existing checkpoint: {out_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if self.backend == "pytorch" and TORCH_AVAILABLE:
            from v2.tpu_backend import state_dict_to_cpu

            payload = {
                "schema": "zyrquen.v4.checkpoint",
                "config": self.model_v4.model.cfg.__dict__,
                "model_state_dict": state_dict_to_cpu(self.model_v4.model.state_dict()),
                "optimizer_state_dict": self.optimizer.state_dict(),
                "scheduler_state_dict": self.scheduler.state_dict(),
                "replay_state": self.replay.to_dict(),
                "anchor_params": {k: v.cpu() for k, v in self.anchor_params.items()},
                "importance_diag": {k: v.cpu() for k, v in self.importance_diag.items()},
                "global_step": self.global_step,
                "trainer_hparams": {
                    "lr": self.lr,
                    "min_lr_ratio": self.min_lr_ratio,
                    "warmup_steps": self.warmup_steps,
                    "total_decay_steps": self.total_decay_steps,
                    "weight_decay": self.weight_decay,
                    "consolidation_lambda": self.consolidation_lambda,
                },
            }
            torch.save(payload, out_path)
            _, digest = save_checkpoint_sha256(out_path)
            return out_path, digest

        assert self._pure_trainer is not None
        payload_pure = {
            "schema": "zyrquen.v4.pure_checkpoint",
            "config": asdict(self.model_v4.model.cfg),
            "params": self.model_v4.model.params,
            "m_state": self._pure_trainer.m_state,
            "v_state": self._pure_trainer.v_state,
            "global_step": self.global_step,
            "replay_state": self.replay.to_dict(),
            "replay_buffer": self.replay.sample_texts(max(len(self.replay), 32)),
            "anchor_params": self._pure_trainer.anchor_params,
            "importance_diag": self._pure_trainer.importance_diag,
            "trainer_hparams": {
                "lr": self._pure_trainer.lr,
                "min_lr_ratio": self._pure_trainer.min_lr_ratio,
                "warmup_steps": self._pure_trainer.warmup_steps,
                "total_decay_steps": self._pure_trainer.total_decay_steps,
                "weight_decay": self._pure_trainer.weight_decay,
                "replay_capacity": self.replay.max_size,
                "consolidation_lambda": self._pure_trainer.consolidation_lambda,
            },
        }
        with gzip.open(out_path, "wb") as fh:
            fh.write(json.dumps(payload_pure, ensure_ascii=False).encode("utf-8"))
        _, digest = save_checkpoint_sha256(out_path)
        return out_path, digest

    @classmethod
    def load_checkpoint(
        cls,
        path: str | Path,
        *,
        expected_sha256: Optional[str] = None,
        resume_optimizer: bool = True,
        restore_continual_state: bool = True,
        protected_tasks: Optional[Sequence[CodingTask]] = None,
        device: Optional[Any] = None,
    ) -> "ZyrquenV4Trainer":
        ckpt_path = Path(path)
        if expected_sha256 is not None:
            actual = compute_file_sha256(ckpt_path)
            if actual != expected_sha256:
                raise ValueError(
                    f"Checkpoint SHA-256 verification failed: got {actual}, expected {expected_sha256}"
                )

        is_gzip = ckpt_path.suffix == ".gz" or ckpt_path.name.endswith(".json.gz") or ckpt_path.suffix == ".zip"
        if not is_gzip:
            with ckpt_path.open("rb") as fh:
                is_gzip = fh.read(2) == b"\x1f\x8b"

        tok = ByteTokenizer()
        if is_gzip:
            with gzip.open(ckpt_path, "rb") as fh:
                data = json.loads(fh.read().decode("utf-8"))
            cfg = PureZyrquenV2Config(**data["config"])
            model = PureNativeTransformerLMV2(cfg)
            model.params = data["params"]
            hp = data.get("trainer_hparams") or {}
            mv4 = StructuralNativeModelV4(model, tok, backend="pure_python_3.11_stdlib")
            trainer = cls(
                mv4,
                lr=float(hp.get("lr", 0.008)),
                min_lr_ratio=float(hp.get("min_lr_ratio", 0.15)),
                warmup_steps=int(hp.get("warmup_steps", 10)),
                total_decay_steps=int(hp.get("total_decay_steps", 500)),
                weight_decay=float(hp.get("weight_decay", 0.01)),
                consolidation_lambda=float(hp.get("consolidation_lambda", 0.01)),
                replay_capacity=int(hp.get("replay_capacity", 512)),
                protected_tasks=protected_tasks,
            )
            assert trainer._pure_trainer is not None
            if restore_continual_state:
                if "replay_state" in data:
                    trainer.replay = StructuralReplayBuffer.from_dict(
                        data["replay_state"], protected_tasks=protected_tasks
                    )
                else:
                    trainer.replay.push_many(list(data.get("replay_buffer", [])))
                trainer._pure_trainer.anchor_params = data.get("anchor_params") or {}
                trainer._pure_trainer.importance_diag = data.get("importance_diag") or {}
            if resume_optimizer:
                if "m_state" in data and "v_state" in data:
                    trainer._pure_trainer.m_state = data["m_state"]
                    trainer._pure_trainer.v_state = data["v_state"]
                else:
                    trainer.resume_limitations.append(
                        "Pure optimizer state (m_state/v_state) missing in checkpoint; initialized fresh Adam state while preserving native model weights."
                    )
                trainer._pure_trainer.global_step = int(data.get("global_step", 0))
                trainer.global_step = trainer._pure_trainer.global_step
            return trainer

        if not TORCH_AVAILABLE:
            raise RuntimeError("PyTorch is required to load a .pt V4 checkpoint.")

        ckpt = _torch_load_cpu(ckpt_path)
        cfg = ZyrquenV2Config(**ckpt["config"])
        model = NativeTransformerLMV2(cfg)
        model.load_state_dict(ckpt["model_state_dict"], strict=True)
        hp = ckpt.get("trainer_hparams") or {}
        mv4 = StructuralNativeModelV4(model, tok, backend="pytorch", device=device)
        trainer = cls(
            mv4,
            lr=float(hp.get("lr", 3e-4)),
            min_lr_ratio=float(hp.get("min_lr_ratio", 0.15)),
            warmup_steps=int(hp.get("warmup_steps", 16)),
            total_decay_steps=int(hp.get("total_decay_steps", 1000)),
            weight_decay=float(hp.get("weight_decay", 0.02)),
            consolidation_lambda=float(hp.get("consolidation_lambda", 0.01)),
            protected_tasks=protected_tasks,
        )
        if restore_continual_state:
            if "replay_state" in ckpt:
                trainer.replay = StructuralReplayBuffer.from_dict(
                    ckpt["replay_state"], protected_tasks=protected_tasks
                )
            elif "replay_buffer" in ckpt:
                trainer.replay.push_many(list(ckpt.get("replay_buffer", [])))
            trainer.anchor_params = {
                k: v.to(trainer.device) for k, v in ckpt.get("anchor_params", {}).items()
            }
            trainer.importance_diag = {
                k: v.to(trainer.device) for k, v in ckpt.get("importance_diag", {}).items()
            }
        if resume_optimizer:
            trainer.global_step = int(ckpt.get("global_step", 0))
            if "optimizer_state_dict" in ckpt:
                trainer.optimizer.load_state_dict(ckpt["optimizer_state_dict"])
            else:
                trainer.resume_limitations.append(
                    "optimizer_state_dict missing in checkpoint; initialized fresh AdamW optimizer while strictly preserving native model weights."
                )
            if "scheduler_state_dict" in ckpt and "lr_lambdas" in ckpt["scheduler_state_dict"]:
                trainer.scheduler.load_state_dict(ckpt["scheduler_state_dict"])
            else:
                trainer.resume_limitations.append(
                    "scheduler_state_dict (or lr_lambdas) missing/incompatible; initialized fresh LambdaLR schedule while preserving model & global_step."
                )
        return trainer
