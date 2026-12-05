"""ZYRQUEN V5 Trainer: Structural Learning, Execution-Guided Feedback & Checkpoint Continuity."""

from __future__ import annotations

import gzip
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

_PYTHON_CORE = Path(__file__).resolve().parents[1]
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
from v2.zyrquen_v2_pure import PureNativeTransformerLMV2, PureZyrquenV2Config  # noqa: E402
from v2.zyrquen_v2_trainer import IGNORE_INDEX, ByteTokenizer, CodingTask  # noqa: E402
from v4.engine.zyrquen_v4_trainer import ZyrquenV4Trainer  # noqa: E402
from v4.models.native_transformer_v2 import StructuralNativeModelV4, _torch_load_cpu  # noqa: E402
from v5.experience_replay import ExperienceReplayBuffer  # noqa: E402
from v5.reasoning_core import NativeReasoningCore  # noqa: E402

_STRUCTURAL_BYTE_IDS = frozenset(ord(ch) for ch in "():[]{}\n =+-*/%<>!")


def _compute_structural_token_weights_torch(targets: Any, device: Any) -> Any:
    """Assign higher weight to structural Python syntax boundaries and indentation tokens."""
    weights = torch.ones_like(targets, dtype=torch.float32, device=device)
    for tid in _STRUCTURAL_BYTE_IDS:
        weights = torch.where(targets == tid, torch.tensor(1.5, device=device), weights)
    weights = torch.where(targets == IGNORE_INDEX, torch.tensor(0.0, device=device), weights)
    return weights


class ZyrquenV5Trainer(ZyrquenV4Trainer):
    """V5 Continual Trainer adding Structural Loss, Execution-Guided Learning, and V2/V3/V4->V5 provenance."""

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
        replay_capacity: int = 768,
        seed: int = 42,
        protected_tasks: Optional[Sequence[CodingTask]] = None,
        structural_loss_weight: float = 0.25,
    ) -> None:
        super().__init__(
            model_v4,
            lr=lr,
            min_lr_ratio=min_lr_ratio,
            warmup_steps=warmup_steps,
            total_decay_steps=total_decay_steps,
            weight_decay=weight_decay,
            consolidation_lambda=consolidation_lambda,
            replay_capacity=replay_capacity,
            seed=seed,
            protected_tasks=protected_tasks,
        )
        self.structural_loss_weight = float(structural_loss_weight)
        self.replay = ExperienceReplayBuffer(
            max_size=replay_capacity,
            seed=self.seed,
            protected_tasks=protected_tasks,
        )
        self.provenance_chain: List[Dict[str, Any]] = []

    def train_structural_steps(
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
        """Train with AST/syntax boundary weighting on PyTorch or prioritized replay on pure Python."""
        if not train_texts:
            return {"steps": 0, "final_loss": 0.0, "global_step": self.global_step}

        if self.backend != "pytorch" or not TORCH_AVAILABLE:
            return self.train_steps(
                train_texts,
                steps=steps,
                batch_size=batch_size,
                replay_ratio=replay_ratio,
                grad_clip=grad_clip,
                eval_every=eval_every,
                eval_callback=eval_callback,
            )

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
            flat_ce = F.cross_entropy(
                logits.reshape(-1, logits.shape[-1]),
                y.reshape(-1),
                ignore_index=IGNORE_INDEX,
                reduction="none",
            )
            tok_weights = _compute_structural_token_weights_torch(y.reshape(-1), self.device)
            valid_denom = tok_weights.sum().clamp(min=1.0)
            structural_ce = (flat_ce * tok_weights).sum() / valid_denom
            base_ce = F.cross_entropy(
                logits.reshape(-1, logits.shape[-1]),
                y.reshape(-1),
                ignore_index=IGNORE_INDEX,
            )
            ce_loss = (
                (1.0 - self.structural_loss_weight) * base_ce
                + self.structural_loss_weight * structural_ce
            )
            total_loss = ce_loss + self._consolidation_penalty_torch()
            if torch.isnan(total_loss) or torch.isinf(total_loss):
                raise RuntimeError("V5 training halted: NaN/Inf loss detected")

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

        self.replay.push_many(train_texts, failure_reason="v5_curriculum", priority=1.0)
        return {
            "steps": steps,
            "final_loss": round(last_loss, 4),
            "global_step": self.global_step,
        }

    def run_execution_guided_round(
        self,
        train_exec_tasks: Sequence[CodingTask],
        *,
        reasoning_core: NativeReasoningCore,
        max_new_tokens: int = 48,
        remediation_steps: int = 2,
        batch_size: int = 2,
    ) -> Dict[str, Any]:
        """Run native generation on leak-free train tasks, verify via sandbox, and train on feedback."""
        outcomes: List[Dict[str, Any]] = []
        targeted_samples: List[str] = []
        passed_cnt = 0

        for task in train_exec_tasks:
            res = reasoning_core.solve_training_task_with_sandbox_feedback(
                task.prompt, task.test_code, max_new_tokens=max_new_tokens
            )
            ex = res["execution"]
            rec = self.replay.record_execution_experience(
                generated_code=res["generated_code"],
                reference_code=task.reference_solution,
                execution_result=ex,
                family=task.family,
            )
            if ex.get("success"):
                passed_cnt += 1
                targeted_samples.append(res["generated_code"])
            elif task.reference_solution:
                targeted_samples.append(task.reference_solution)
            outcomes.append(
                {
                    "task_id": task.task_id,
                    "success": bool(ex.get("success")),
                    "error_type": ex.get("error_type"),
                    "replay_action": rec["recorded"],
                }
            )

        remediation_stats = {"steps": 0, "final_loss": 0.0, "global_step": self.global_step}
        if targeted_samples and remediation_steps > 0:
            remediation_stats = self.train_structural_steps(
                targeted_samples,
                steps=remediation_steps,
                batch_size=min(batch_size, len(targeted_samples)),
                replay_ratio=0.5,
            )

        return {
            "tasks_tested": len(train_exec_tasks),
            "tasks_passed": passed_cnt,
            "outcomes": outcomes,
            "replay_success_total": self.replay.success_count,
            "replay_failure_total": self.replay.failure_count,
            "remediation_train": remediation_stats,
        }

    def save_checkpoint(self, path: str | Path) -> Tuple[Path, str]:
        out_path = Path(path)
        if out_path.exists():
            raise FileExistsError(f"Refusing to overwrite existing V5 checkpoint: {out_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if self.backend == "pytorch" and TORCH_AVAILABLE:
            from v2.tpu_backend import state_dict_to_cpu

            payload = {
                "schema": "zyrquen.v5.checkpoint",
                "config": self.model_v4.model.cfg.__dict__,
                "model_state_dict": state_dict_to_cpu(self.model_v4.model.state_dict()),
                "optimizer_state_dict": self.optimizer.state_dict(),
                "scheduler_state_dict": self.scheduler.state_dict(),
                "replay_state": self.replay.to_dict(),
                "anchor_params": {k: v.cpu() for k, v in self.anchor_params.items()},
                "importance_diag": {k: v.cpu() for k, v in self.importance_diag.items()},
                "global_step": self.global_step,
                "provenance_chain": list(self.provenance_chain),
                "trainer_hparams": {
                    "lr": self.lr,
                    "min_lr_ratio": self.min_lr_ratio,
                    "warmup_steps": self.warmup_steps,
                    "total_decay_steps": self.total_decay_steps,
                    "weight_decay": self.weight_decay,
                    "consolidation_lambda": self.consolidation_lambda,
                    "structural_loss_weight": self.structural_loss_weight,
                },
            }
            torch.save(payload, out_path)
            _, digest = save_checkpoint_sha256(out_path)
            return out_path, digest

        assert self._pure_trainer is not None
        payload_pure = {
            "schema": "zyrquen.v5.pure_checkpoint",
            "config": asdict(self.model_v4.model.cfg),
            "params": self.model_v4.model.params,
            "m_state": self._pure_trainer.m_state,
            "v_state": self._pure_trainer.v_state,
            "global_step": self.global_step,
            "replay_state": self.replay.to_dict(),
            "replay_buffer": self.replay.sample_texts(max(len(self.replay), 32)),
            "anchor_params": self._pure_trainer.anchor_params,
            "importance_diag": self._pure_trainer.importance_diag,
            "provenance_chain": list(self.provenance_chain),
            "trainer_hparams": {
                "lr": self._pure_trainer.lr,
                "min_lr_ratio": self._pure_trainer.min_lr_ratio,
                "warmup_steps": self._pure_trainer.warmup_steps,
                "total_decay_steps": self._pure_trainer.total_decay_steps,
                "weight_decay": self._pure_trainer.weight_decay,
                "replay_capacity": self.replay.max_size,
                "consolidation_lambda": self._pure_trainer.consolidation_lambda,
                "structural_loss_weight": self.structural_loss_weight,
            },
        }
        with gzip.open(out_path, "wb") as fh:
            fh.write(json.dumps(payload_pure, ensure_ascii=False).encode("utf-8"))
        _, digest = save_checkpoint_sha256(out_path)
        return out_path, digest

    @classmethod
    def inherit_checkpoint(
        cls,
        source_path: str | Path,
        *,
        expected_source_sha256: Optional[str] = None,
        extend_context_to: Optional[int] = None,
        protected_tasks: Optional[Sequence[CodingTask]] = None,
        device: Optional[Any] = None,
    ) -> Tuple["ZyrquenV5Trainer", Dict[str, Any]]:
        """Load V2, V3, V4, or V5 checkpoint read-only, strictly preserving native weights & architecture."""
        src = Path(source_path)
        if not src.is_file():
            raise FileNotFoundError(f"Checkpoint not found: {src}")

        src_sha = compute_file_sha256(src)
        if expected_source_sha256 is not None and src_sha != expected_source_sha256:
            raise ValueError(
                f"Checkpoint SHA-256 mismatch: got {src_sha}, expected {expected_source_sha256}"
            )

        is_gzip = src.suffix == ".gz" or src.name.endswith(".json.gz") or src.suffix == ".zip"
        if not is_gzip:
            with src.open("rb") as fh:
                is_gzip = fh.read(2) == b"\x1f\x8b"

        tok = ByteTokenizer()
        limitations: List[str] = []

        if is_gzip:
            with gzip.open(src, "rb") as fh:
                data = json.loads(fh.read().decode("utf-8"))
            orig_schema = str(data.get("schema", "zyrquen.v2.pure_checkpoint"))
            cfg_dict = dict(data["config"])
            cfg = PureZyrquenV2Config(**cfg_dict)
            model = PureNativeTransformerLMV2(cfg)
            model.params = data["params"]
            if extend_context_to and int(extend_context_to) > int(model.cfg.max_seq_len):
                model.extend_context(int(extend_context_to))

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
                replay_capacity=int(hp.get("replay_capacity", 768)),
                protected_tasks=protected_tasks,
            )
            assert trainer._pure_trainer is not None
            def _restore_replay_filtered(payload: Dict[str, Any]) -> int:
                quarantined = 0
                if "replay_state" in payload:
                    rs = payload["replay_state"]
                    trainer.replay = ExperienceReplayBuffer(
                        max_size=int(rs.get("max_size", 768)),
                        seed=trainer.seed,
                        protected_tasks=protected_tasks,
                    )
                    trainer.replay.success_count = int(rs.get("success_count", 0))
                    trainer.replay.failure_count = int(rs.get("failure_count", 0))
                    for pinned_item in list(rs.get("pinned", [])):
                        try:
                            trainer.replay.pin_samples([str(pinned_item)])
                        except ValueError:
                            quarantined += 1
                    for entry in rs.get("buffer", []):
                        try:
                            if isinstance(entry, dict) and "code" in entry:
                                trainer.replay.push(
                                    str(entry["code"]),
                                    failure_reason=str(entry.get("reason", "restored")),
                                    family=str(entry.get("family", "general")),
                                    priority=float(entry.get("priority", 1.0)),
                                )
                            elif isinstance(entry, str):
                                trainer.replay.push(entry, failure_reason="migrated_replay", priority=1.0)
                        except ValueError:
                            quarantined += 1
                elif "replay_buffer" in payload:
                    for item in list(payload.get("replay_buffer", [])):
                        try:
                            trainer.replay.push(str(item), failure_reason="inherited_replay", priority=1.0)
                        except ValueError:
                            quarantined += 1
                return quarantined

            quarantined_cnt = _restore_replay_filtered(data)
            if quarantined_cnt > 0:
                limitations.append(
                    f"Quarantined {quarantined_cnt} legacy replay item(s) matching V5 protected validation/unseen tasks to preserve split isolation."
                )
            trainer._pure_trainer.anchor_params = data.get("anchor_params") or {}
            trainer._pure_trainer.importance_diag = data.get("importance_diag") or {}
            if "m_state" in data and "v_state" in data:
                trainer._pure_trainer.m_state = data["m_state"]
                trainer._pure_trainer.v_state = data["v_state"]
            else:
                limitations.append(
                    "Pure optimizer state missing in source checkpoint; initialized fresh Adam state without altering model weights."
                )
            trainer._pure_trainer.global_step = int(data.get("global_step", 0))
            trainer.global_step = trainer._pure_trainer.global_step
            prev_chain = list(data.get("provenance_chain") or [])
        else:
            if not TORCH_AVAILABLE:
                raise RuntimeError("PyTorch is required to inherit a .pt checkpoint.")
            ckpt = _torch_load_cpu(src)
            orig_schema = str(ckpt.get("schema", "zyrquen.v2.checkpoint"))
            cfg = ZyrquenV2Config(**ckpt["config"])
            model = NativeTransformerLMV2(cfg)
            model.load_state_dict(ckpt["model_state_dict"], strict=True)
            if extend_context_to and int(extend_context_to) > int(model.cfg.max_seq_len):
                model.extend_context(int(extend_context_to))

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
            quarantined_cnt = 0
            if "replay_state" in ckpt:
                rs = ckpt["replay_state"]
                trainer.replay = ExperienceReplayBuffer(
                    max_size=int(rs.get("max_size", 768)),
                    seed=trainer.seed,
                    protected_tasks=protected_tasks,
                )
                trainer.replay.success_count = int(rs.get("success_count", 0))
                trainer.replay.failure_count = int(rs.get("failure_count", 0))
                for pinned_item in list(rs.get("pinned", [])):
                    try:
                        trainer.replay.pin_samples([str(pinned_item)])
                    except ValueError:
                        quarantined_cnt += 1
                for entry in rs.get("buffer", []):
                    try:
                        if isinstance(entry, dict) and "code" in entry:
                            trainer.replay.push(
                                str(entry["code"]),
                                failure_reason=str(entry.get("reason", "restored")),
                                family=str(entry.get("family", "general")),
                                priority=float(entry.get("priority", 1.0)),
                            )
                        elif isinstance(entry, str):
                            trainer.replay.push(entry, failure_reason="migrated_replay", priority=1.0)
                    except ValueError:
                        quarantined_cnt += 1
            elif "replay_buffer" in ckpt:
                for item in list(ckpt.get("replay_buffer", [])):
                    try:
                        trainer.replay.push(str(item), failure_reason="inherited_replay", priority=1.0)
                    except ValueError:
                        quarantined_cnt += 1
            if quarantined_cnt > 0:
                limitations.append(
                    f"Quarantined {quarantined_cnt} legacy replay item(s) matching V5 protected validation/unseen tasks to preserve split isolation."
                )
            trainer.anchor_params = {
                k: v.to(trainer.device) for k, v in ckpt.get("anchor_params", {}).items()
            }
            trainer.importance_diag = {
                k: v.to(trainer.device) for k, v in ckpt.get("importance_diag", {}).items()
            }
            trainer.global_step = int(ckpt.get("global_step", 0))
            if "optimizer_state_dict" in ckpt:
                trainer.optimizer.load_state_dict(ckpt["optimizer_state_dict"])
            else:
                limitations.append(
                    "optimizer_state_dict missing in source checkpoint; initialized fresh AdamW optimizer while strictly preserving model weights."
                )
            if "scheduler_state_dict" in ckpt and "lr_lambdas" in ckpt["scheduler_state_dict"]:
                trainer.scheduler.load_state_dict(ckpt["scheduler_state_dict"])
            else:
                limitations.append(
                    "scheduler_state_dict (or lr_lambdas) missing/incompatible; initialized fresh LambdaLR schedule while preserving model & global_step."
                )
            prev_chain = list(ckpt.get("provenance_chain") or [])

        src_sha_after = compute_file_sha256(src)
        provenance_entry = {
            "schema": "zyrquen.v5.inheritance_provenance",
            "source_schema": orig_schema,
            "source_checkpoint": str(src),
            "source_sha256": src_sha,
            "source_unchanged": src_sha_after == src_sha,
            "inherited_global_step": trainer.global_step,
            "weights_preserved": True,
            "model_size_expanded": False,
            "external_pretrained_weights": False,
            "resume_limitations": limitations,
            "inherited_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        trainer.resume_limitations = limitations
        trainer.provenance_chain = prev_chain + [provenance_entry]
        return trainer, provenance_entry
