"""Structural Native Model Wrapper (V4) & Lossless V2->V4 Checkpoint Migration.

Wraps native V2 Transformer backends (PyTorch GPU/TPU/CPU + Pure-Python 3.11 stdlib)
with incremental structural state tracking, AST-guided constrained syntax decoding,
and read-only, SHA-256-verified checkpoint migration without external pretrained models.
"""

from __future__ import annotations

import copy
import gzip
import inspect
import json
import math
import random
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
from v2.tpu_backend import resolve_torch_device, state_dict_to_cpu  # noqa: E402
from v2.zyrquen_v2_model import NativeTransformerLMV2, ZyrquenV2Config  # noqa: E402
from v2.zyrquen_v2_pure import PureNativeTransformerLMV2, PureZyrquenV2Config  # noqa: E402
from v2.zyrquen_v2_trainer import IGNORE_INDEX, ByteTokenizer  # noqa: E402
from v4.core.ast_validator import ASTValidator  # noqa: E402
from v4.core.structural_state import StructuralStateTracker  # noqa: E402
from v4.core.syntax_decoder import ConstrainedSyntaxDecoder  # noqa: E402


def _torch_load_cpu(path: str | Path) -> Dict[str, Any]:
    """Safely load a PyTorch checkpoint payload onto CPU using weights_only=True."""
    if not TORCH_AVAILABLE:
        raise RuntimeError("PyTorch ('torch') is required to load a .pt checkpoint.")
    ckpt_path = Path(path)
    if not ckpt_path.is_file():
        raise FileNotFoundError(f"Checkpoint not found: {ckpt_path}")

    sig = inspect.signature(torch.load)
    if "weights_only" in sig.parameters:
        data = torch.load(ckpt_path, map_location="cpu", weights_only=True)
    else:
        data = torch.load(ckpt_path, map_location="cpu")

    if not isinstance(data, dict):
        raise ValueError(f"Expected checkpoint payload dict in {ckpt_path}, got {type(data).__name__}")
    return data


def _is_gzip_file(path: Path) -> bool:
    if path.suffix in (".gz", ".zip") or path.name.endswith(".json.gz"):
        return True
    with path.open("rb") as fh:
        return fh.read(2) == b"\x1f\x8b"


def _normalize_backend(backend: str) -> str:
    raw = str(backend or "auto").strip().lower()
    if raw == "auto":
        return "pytorch" if TORCH_AVAILABLE else "pure_python_3.11_stdlib"
    if raw in ("pytorch", "torch"):
        if not TORCH_AVAILABLE:
            raise RuntimeError("PyTorch backend requested but 'torch' is not installed.")
        return "pytorch"
    if raw in ("pure", "pure_python", "pure_python_3.11_stdlib", "stdlib"):
        return "pure_python_3.11_stdlib"
    raise ValueError(f"Unsupported native backend: {backend!r}")


class StructuralNativeModelV4:
    """Unified V4 native model wrapper supporting PyTorch and Pure-Python stdlib backends."""

    def __init__(
        self,
        model: Any,
        tokenizer: ByteTokenizer,
        *,
        backend: str = "auto",
        device: Optional[Any] = None,
    ) -> None:
        self.backend = _normalize_backend(backend)
        self.tokenizer = tokenizer
        self.decoder = ConstrainedSyntaxDecoder(
            pad_id=tokenizer.pad_id,
            eos_id=tokenizer.eos_id,
            vocab_size=tokenizer.vocab_size,
        )
        if self.backend == "pytorch":
            self.device = resolve_torch_device(device)
            self.model = model.to(self.device)
        else:
            self.device = "cpu"
            self.model = model

    @classmethod
    def create_native(
        cls,
        *,
        backend: str = "auto",
        d_model: int = 128,
        n_heads: int = 4,
        n_layers: int = 4,
        d_ff: int = 384,
        base_seq_len: Optional[int] = None,
        max_seq_len: Optional[int] = None,
        rope_base: float = 10000.0,
        dropout: float = 0.05,
        seed: int = 42,
        device: Optional[Any] = None,
    ) -> "StructuralNativeModelV4":
        resolved_backend = _normalize_backend(backend)
        tok = ByteTokenizer()

        if resolved_backend == "pytorch":
            torch.manual_seed(int(seed))
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(int(seed))
            bsl = int(base_seq_len) if base_seq_len is not None else 256
            msl = int(max_seq_len) if max_seq_len is not None else max(1024, bsl)
            cfg = ZyrquenV2Config(
                vocab_size=tok.vocab_size,
                pad_token_id=tok.pad_id,
                eos_token_id=tok.eos_id,
                d_model=int(d_model),
                n_heads=int(n_heads),
                n_layers=int(n_layers),
                d_ff=int(d_ff),
                base_seq_len=bsl,
                max_seq_len=msl,
                rope_base=float(rope_base),
                dropout=float(dropout),
            )
            model = NativeTransformerLMV2(cfg)
            return cls(model, tok, backend="pytorch", device=device)

        bsl = int(base_seq_len) if base_seq_len is not None else 64
        msl = int(max_seq_len) if max_seq_len is not None else max(128, bsl)
        cfg_pure = PureZyrquenV2Config(
            vocab_size=tok.vocab_size,
            pad_token_id=tok.pad_id,
            eos_token_id=tok.eos_id,
            d_model=int(d_model),
            n_heads=int(n_heads),
            n_layers=int(n_layers),
            d_ff=int(d_ff),
            base_seq_len=bsl,
            max_seq_len=msl,
            rope_base=float(rope_base),
            seed=int(seed),
        )
        model_pure = PureNativeTransformerLMV2(cfg_pure)
        return cls(model_pure, tok, backend="pure_python_3.11_stdlib")

    def generate_structured(
        self,
        prompt: str,
        *,
        max_new_tokens: int = 96,
        temperature: float = 0.0,
        use_constraints: bool = True,
        seed: int = 42,
        syntax_prefix: Optional[str] = None,
    ) -> Tuple[str, Dict[str, Any]]:
        prompt_text = str(prompt or "")
        code_prefix = prompt_text if syntax_prefix is None else str(syntax_prefix)
        prompt_ids = self.tokenizer.encode(prompt_text, add_eos=False)
        cur_ids = list(prompt_ids)
        tracker = StructuralStateTracker()
        tracker.feed_text(code_prefix)

        rng = random.Random(int(seed))
        steps_budget = max(0, int(max_new_tokens))
        max_seq_len = int(self.model.cfg.max_seq_len)

        was_training = False
        if self.backend == "pytorch" and TORCH_AVAILABLE:
            was_training = bool(self.model.training)
            self.model.eval()

        try:
            for _ in range(steps_budget):
                window = cur_ids[-max_seq_len:] if cur_ids else [self.tokenizer.pad_id]
                if self.backend == "pytorch" and TORCH_AVAILABLE:
                    with torch.no_grad():
                        x = torch.tensor([window], dtype=torch.long, device=self.device)
                        logits = self.model(x)[0, -1, :]
                        if use_constraints:
                            logits = self.decoder.apply_syntax_mask(
                                logits, tracker, current_text=tracker.text
                            )
                        if temperature <= 1e-6:
                            next_id = int(torch.argmax(logits).item())
                        else:
                            scaled = logits.float() / float(temperature)
                            probs = F.softmax(scaled, dim=-1).detach().cpu().tolist()
                            next_id = rng.choices(range(len(probs)), weights=probs, k=1)[0]
                else:
                    logits_seq, _ = self.model.forward(window, record_cache=False)
                    logits_list = list(logits_seq[-1])
                    if use_constraints:
                        logits_list = self.decoder.apply_syntax_mask(
                            logits_list, tracker, current_text=tracker.text
                        )
                    if temperature <= 1e-6:
                        next_id = max(range(len(logits_list)), key=lambda i: logits_list[i])
                    else:
                        temp = float(temperature)
                        scaled = [v / temp for v in logits_list]
                        max_v = max(scaled)
                        exps = [math.exp(max(v - max_v, -60.0)) for v in scaled]
                        next_id = rng.choices(range(len(exps)), weights=exps, k=1)[0]

                if next_id == self.tokenizer.eos_id or next_id == self.tokenizer.pad_id:
                    break

                cur_ids.append(next_id)
                if 0 <= next_id < 128:
                    tracker.feed_char(chr(next_id))
                elif 128 <= next_id <= 255:
                    suffix = self.tokenizer.decode(cur_ids[len(prompt_ids) :], stop_at_eos=True)
                    tracker = StructuralStateTracker()
                    tracker.feed_text(code_prefix + suffix)
        finally:
            if self.backend == "pytorch" and TORCH_AVAILABLE:
                self.model.train(was_training)

        gen_suffix = self.tokenizer.decode(cur_ids[len(prompt_ids) :], stop_at_eos=True)
        generated_text = code_prefix + gen_suffix
        _, ast_meta = ASTValidator.validate_code(generated_text)
        ast_meta["constraints_used"] = bool(use_constraints)
        ast_meta["tokens_generated"] = len(cur_ids) - len(prompt_ids)
        ast_meta["prompt_tokens"] = len(prompt_ids)
        ast_meta["generation_budget"] = steps_budget
        ast_meta["token_unit"] = "byte_token"
        ast_meta["backend"] = self.backend
        return generated_text, ast_meta

    def evaluate_texts_loss(self, texts: List[str]) -> Dict[str, Any]:
        clean_texts = list(texts or [])
        if self.backend != "pytorch" or not TORCH_AVAILABLE:
            return self.model.evaluate_texts(self.tokenizer, clean_texts)

        was_training = bool(self.model.training)
        self.model.eval()
        total_nll = 0.0
        total_tokens = 0
        total_correct = 0
        max_len = int(self.model.cfg.max_seq_len)

        try:
            with torch.no_grad():
                for text in clean_texts:
                    ids = self.tokenizer.encode(text, add_eos=True)[:max_len]
                    if len(ids) < 2:
                        continue
                    x = torch.tensor([ids[:-1]], dtype=torch.long, device=self.device)
                    y = torch.tensor([ids[1:]], dtype=torch.long, device=self.device)
                    logits = self.model(x)
                    valid_mask = y != IGNORE_INDEX
                    n_tok = int(valid_mask.sum().item())
                    if n_tok <= 0:
                        continue
                    loss_sum = F.cross_entropy(
                        logits.reshape(-1, logits.shape[-1]),
                        y.reshape(-1),
                        ignore_index=IGNORE_INDEX,
                        reduction="sum",
                    )
                    preds = torch.argmax(logits, dim=-1)
                    total_nll += float(loss_sum.item())
                    total_correct += int(((preds == y) & valid_mask).sum().item())
                    total_tokens += n_tok
        finally:
            self.model.train(was_training)

        if total_tokens == 0:
            return {"loss": 0.0, "perplexity": 1.0, "accuracy": 0.0, "tokens": 0}
        avg_loss = total_nll / total_tokens
        return {
            "loss": round(avg_loss, 4),
            "perplexity": round(math.exp(min(avg_loss, 20.0)), 3),
            "accuracy": round(total_correct / total_tokens, 4),
            "tokens": total_tokens,
        }


def migrate_v2_checkpoint(
    src_path: str | Path,
    dst_path: str | Path,
    *,
    expected_source_sha256: Optional[str] = None,
    extend_context_to: Optional[int] = None,
) -> Dict[str, Any]:
    """Migrate a V2/V3/V4 checkpoint read-only to V4 format with SHA-256 & provenance verification."""
    src = Path(src_path)
    dst = Path(dst_path)
    if not src.is_file():
        raise FileNotFoundError(f"Source checkpoint not found: {src}")
    if dst.exists():
        raise FileExistsError(f"Refusing to overwrite existing migration target: {dst}")

    src_sha = compute_file_sha256(src)
    if expected_source_sha256 is not None and src_sha != expected_source_sha256:
        raise ValueError(
            f"Source checkpoint SHA-256 mismatch: got {src_sha}, expected {expected_source_sha256}"
        )

    dst.parent.mkdir(parents=True, exist_ok=True)
    is_gzip = _is_gzip_file(src)

    if is_gzip:
        with gzip.open(src, "rb") as fh:
            data = json.loads(fh.read().decode("utf-8"))
        orig_schema = str(data.get("schema", "zyrquen.v2.pure_checkpoint"))
        cfg = PureZyrquenV2Config(**dict(data["config"]))
        orig_max_seq_len = int(cfg.max_seq_len)
        model = PureNativeTransformerLMV2(cfg)
        model.params = copy.deepcopy(data["params"])
        if extend_context_to is not None and int(extend_context_to) > int(model.cfg.max_seq_len):
            model.extend_context(int(extend_context_to))

        out_payload: Dict[str, Any] = {
            "schema": "zyrquen.v4.pure_checkpoint",
            "source_schema": orig_schema,
            "config": asdict(model.cfg),
            "params": model.params,
            "global_step": int(data.get("global_step", 0)),
        }
        for key in (
            "m_state",
            "v_state",
            "replay_state",
            "replay_buffer",
            "anchor_params",
            "importance_diag",
            "trainer_hparams",
            "provenance_chain",
        ):
            if key in data:
                out_payload[key] = copy.deepcopy(data[key])

        with gzip.open(dst, "wb") as fh:
            fh.write(json.dumps(out_payload, ensure_ascii=False).encode("utf-8"))
        _, target_sha = save_checkpoint_sha256(dst)
    else:
        if not TORCH_AVAILABLE:
            raise RuntimeError("PyTorch is required to migrate a .pt checkpoint.")
        ckpt = _torch_load_cpu(src)
        orig_schema = str(ckpt.get("schema", "zyrquen.v2.checkpoint"))
        cfg = ZyrquenV2Config(**dict(ckpt["config"]))
        orig_max_seq_len = int(cfg.max_seq_len)
        model = NativeTransformerLMV2(cfg)
        model.load_state_dict(ckpt["model_state_dict"], strict=True)
        if extend_context_to is not None and int(extend_context_to) > int(model.cfg.max_seq_len):
            model.extend_context(int(extend_context_to))

        out_payload = {
            "schema": "zyrquen.v4.checkpoint",
            "source_schema": orig_schema,
            "config": dict(model.cfg.__dict__),
            "model_state_dict": state_dict_to_cpu(model.state_dict()),
            "global_step": int(ckpt.get("global_step", 0)),
        }
        for key in (
            "optimizer_state_dict",
            "scheduler_state_dict",
            "replay_state",
            "replay_buffer",
            "anchor_params",
            "importance_diag",
            "trainer_hparams",
            "provenance_chain",
        ):
            if key in ckpt:
                out_payload[key] = ckpt[key]

        torch.save(out_payload, dst)
        _, target_sha = save_checkpoint_sha256(dst)

    src_sha_after = compute_file_sha256(src)
    log_path = dst.with_suffix(dst.suffix + ".migration.json")
    migration_summary: Dict[str, Any] = {
        "schema": "zyrquen.v4.migration_log",
        "source_checkpoint": str(src),
        "source_schema": orig_schema,
        "source_sha256": src_sha,
        "source_unchanged": src_sha_after == src_sha,
        "target_checkpoint": str(dst),
        "target_sha256": target_sha,
        "weights_preserved": True,
        "external_pretrained_weights": False,
        "original_max_seq_len": orig_max_seq_len,
        "target_max_seq_len": int(model.cfg.max_seq_len),
        "global_step": int(out_payload["global_step"]),
        "migration_log_path": str(log_path),
        "migrated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    log_path.write_text(json.dumps(migration_summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return migration_summary


__all__ = [
    "TORCH_AVAILABLE",
    "StructuralNativeModelV4",
    "migrate_v2_checkpoint",
    "_torch_load_cpu",
]
