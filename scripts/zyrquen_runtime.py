#!/usr/bin/env python3
"""
ZYRQUEN Ω∞ native NumPy inference runtime (CPU, Termux).

Loads ZYRQUEN_ONE.pt (epoch38) read-only WITHOUT PyTorch:
- parses the torch zip checkpoint with a stub unpickler (tensor names/shapes)
- mmaps the stored (uncompressed) tensor bytes, no 757 MB copy into RAM
- runs the 200M model: RMSNorm + RoPE attention + SwiGLU, greedy decode,
  KV cache, byte-level vocab 258.

Architecture (verified by exact parameter count 198,620,928):
  vocab 258, d_model 768, n_layers 28, n_heads 6, d_ff 2048, eps 1e-5
  tensors: token_embedding, layers.{i}.norm1/attn.q/k/v/o/norm2/
           mlp.gate/up/down, final_norm, lm_head  (255 tensors)

Usage:
  python3 scripts/zyrquen_runtime.py --probe
  python3 scripts/zyrquen_runtime.py --prompt "Write a function add(a, b) that returns a + b."
"""

from __future__ import annotations

import os

# Must be set before numpy import. Matvec decode is memory-bound; 4 threads
# is a sane phone default, override with ZYRQUEN_THREADS.
os.environ.setdefault("OPENBLAS_NUM_THREADS", os.environ.get("ZYRQUEN_THREADS", "4"))
os.environ.setdefault("OMP_NUM_THREADS", os.environ.get("ZYRQUEN_THREADS", "4"))
os.environ.setdefault("MKL_NUM_THREADS", os.environ.get("ZYRQUEN_THREADS", "4"))

import argparse
import codecs
import io
import json
import math
import mmap
import pickle
import struct
import sys
import time
import zipfile
from collections import OrderedDict
from pathlib import Path

import numpy as np


CONFIG = {
    "vocab_size": 258,
    "d_model": 768,
    "n_layers": 28,
    "n_heads": 6,
    "d_ff": 2048,
    "max_seq_len": 2048,
    "norm_eps": 1e-5,
}


# --------------------------------------------------------------------------
# Torch zip checkpoint parsing (no torch required)
# --------------------------------------------------------------------------

class TensorRef:
    __slots__ = ("storage_key", "offset", "size", "stride")

    def __init__(self, storage_key, offset, size, stride):
        self.storage_key = str(storage_key)
        self.offset = int(offset)
        self.size = tuple(int(x) for x in size)
        self.stride = tuple(int(x) for x in stride) if stride else None


def _rebuild_tensor_v2(storage, storage_offset, size, stride, *args, **kwargs):
    return TensorRef(storage, storage_offset, size, stride)


def _rebuild_tensor(storage, storage_offset, size, stride=None, *args, **kwargs):
    return TensorRef(storage, storage_offset, size, stride)


def _rebuild_parameter(data, *args, **kwargs):
    return data


class _Stub:
    """Placeholder for torch classes we do not need (storages, dtypes...)."""

    def __init__(self, *args, **kwargs):
        self.args = args

    def __call__(self, *args, **kwargs):
        return _Stub(*args, **kwargs)


class CheckpointUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if name == "_rebuild_tensor_v2":
            return _rebuild_tensor_v2
        if name == "_rebuild_tensor":
            return _rebuild_tensor
        if name in ("_rebuild_parameter", "_rebuild_parameter_with_state"):
            return _rebuild_parameter
        if module == "collections" and name == "OrderedDict":
            return OrderedDict
        # Everything else from torch (storage types, dtype, device...) is a stub.
        return _Stub

    def persistent_load(self, pid):
        # torch zip format: ('storage', storage_type, key, location, numel)
        if isinstance(pid, tuple) and len(pid) >= 3 and pid[0] == "storage":
            return str(pid[2])
        return pid


def zip_entry_data_offset(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> int:
    """Absolute file offset where a stored zip entry's bytes begin."""
    if info.compress_type != zipfile.ZIP_STORED:
        raise ValueError(f"entry {info.filename} is compressed, mmap needs stored")
    with open(archive.filename, "rb") as handle:
        handle.seek(info.header_offset)
        header = handle.read(30)
    signature, *_rest, name_len, extra_len = struct.unpack("<IHHHHHIIIHH", header)
    if signature != 0x04034B50:
        raise ValueError(f"bad local header for {info.filename}")
    return info.header_offset + 30 + name_len + extra_len


class Checkpoint:
    def __init__(self, path: Path):
        self.path = path
        self.file = open(path, "rb")
        self.mm = mmap.mmap(self.file.fileno(), 0, access=mmap.ACCESS_READ)
        with zipfile.ZipFile(path) as archive:
            infos = {info.filename: info for info in archive.infolist()}
            pkl_name = next(n for n in infos if n.endswith("data.pkl"))
            prefix = pkl_name[: -len("data.pkl")]
            raw = archive.read(pkl_name)
            self.entry_offsets = {}
            for name, info in infos.items():
                if "/data/" in name or name.startswith(prefix + "data/"):
                    self.entry_offsets[name] = zip_entry_data_offset(archive, info)
            self.prefix = prefix
        state = CheckpointUnpickler(io.BytesIO(raw)).load()
        if isinstance(state, dict):
            for key in ("model_state_dict", "state_dict"):
                if key in state and isinstance(state[key], dict):
                    state = state[key]
                    break
        if not isinstance(state, dict):
            raise TypeError(f"checkpoint root is {type(state).__name__}, expected state_dict")
        self.refs: dict[str, TensorRef] = {}
        for name, value in state.items():
            if not isinstance(value, TensorRef):
                raise TypeError(f"{name} did not parse as tensor: {type(value).__name__}")
            self.refs[name] = value
        self._arrays: dict[str, np.ndarray] = {}

    def tensor(self, name: str) -> np.ndarray:
        cached = self._arrays.get(name)
        if cached is not None:
            return cached
        ref = self.refs[name]
        entry = f"{self.prefix}data/{ref.storage_key}"
        if entry not in self.entry_offsets:
            raise KeyError(f"storage entry {entry} for {name} not in zip")
        count = int(np.prod(ref.size)) if ref.size else 1
        array = np.frombuffer(
            self.mm, dtype="<f4", count=count,
            offset=self.entry_offsets[entry] + ref.offset * 4,
        )
        if ref.stride and len(ref.size) > 1:
            expected = []
            step = 1
            for dim in reversed(ref.size):
                expected.append(step)
                step *= dim
            if tuple(reversed(expected)) != ref.stride:
                array = np.lib.stride_tricks.as_strided(
                    array, shape=ref.size,
                    strides=tuple(s * 4 for s in ref.stride),
                )
                self._arrays[name] = array
                return array
        array = array.reshape(ref.size)
        self._arrays[name] = array
        return array

    def param_count(self) -> int:
        return sum(int(np.prod(ref.size)) for ref in self.refs.values())


def find_checkpoint(explicit: str | None) -> Path:
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    if os.environ.get("ZYRQUEN_MODEL"):
        candidates.append(Path(os.environ["ZYRQUEN_MODEL"]).expanduser())
    home = Path.home()
    candidates.extend([
        home / "zyrquen_termux" / "weights" / "ZYRQUEN_ONE.pt",
        home / "zyrquen_termux" / "ZYRQUEN_ONE.pt",
        Path("/sdcard/Download/ZYRQUEN_ONE.pt"),
        Path.cwd() / "ZYRQUEN_ONE.pt",
    ])
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("ZYRQUEN_ONE.pt not found, pass --model PATH")


# --------------------------------------------------------------------------
# Model forward (NumPy, KV cache)
# --------------------------------------------------------------------------

class ZyrquenModel:
    def __init__(self, checkpoint: Checkpoint, config: dict,
                 rope_style: str = "half", rope_theta: float = 10000.0):
        self.ckpt = checkpoint
        self.cfg = config
        self.d = config["d_model"]
        self.heads = config["n_heads"]
        self.head_dim = self.d // self.heads
        self.layers = config["n_layers"]
        self.eps = config["norm_eps"]
        self.rope_style = rope_style
        self.rope_theta = rope_theta
        self._validate_shapes()
        self.tok_emb = checkpoint.tensor("token_embedding.weight")
        self.final_norm = checkpoint.tensor("final_norm.weight")
        self.lm_head = checkpoint.tensor("lm_head.weight")
        self.weights = []
        for i in range(self.layers):
            p = f"layers.{i}."
            self.weights.append({
                "norm1": checkpoint.tensor(p + "norm1.weight"),
                "q": checkpoint.tensor(p + "attn.q.weight"),
                "k": checkpoint.tensor(p + "attn.k.weight"),
                "v": checkpoint.tensor(p + "attn.v.weight"),
                "o": checkpoint.tensor(p + "attn.o.weight"),
                "norm2": checkpoint.tensor(p + "norm2.weight"),
                "gate": checkpoint.tensor(p + "mlp.gate.weight"),
                "up": checkpoint.tensor(p + "mlp.up.weight"),
                "down": checkpoint.tensor(p + "mlp.down.weight"),
            })
        self.inv_freq = np.empty(0, dtype=np.float64)
        self.set_rope(rope_style, rope_theta)
        self.k_cache: list[np.ndarray] = []
        self.v_cache: list[np.ndarray] = []
        self.pos = 0

    def _validate_shapes(self) -> None:
        d, ff, vocab = self.d, self.cfg["d_ff"], self.cfg["vocab_size"]
        expected = {
            "token_embedding.weight": (vocab, d),
            "final_norm.weight": (d,),
            "lm_head.weight": (vocab, d),
        }
        for i in range(self.layers):
            p = f"layers.{i}."
            expected[p + "norm1.weight"] = (d,)
            expected[p + "norm2.weight"] = (d,)
            for name in ("q", "k", "v", "o"):
                expected[p + f"attn.{name}.weight"] = (d, d)
            expected[p + "mlp.gate.weight"] = (ff, d)
            expected[p + "mlp.up.weight"] = (ff, d)
            expected[p + "mlp.down.weight"] = (d, ff)
        missing = [n for n in expected if n not in self.ckpt.refs]
        if missing:
            raise KeyError(f"missing tensors: {missing[:5]}")
        bad = [(n, self.ckpt.refs[n].size, shape)
               for n, shape in expected.items() if self.ckpt.refs[n].size != shape]
        if bad:
            raise ValueError(f"shape mismatch: {bad[:5]}")

    def set_rope(self, style: str, theta: float) -> None:
        self.rope_style = style
        self.rope_theta = float(theta)
        half = self.head_dim // 2
        self.inv_freq = 1.0 / (self.rope_theta ** (np.arange(0, half, dtype=np.float64) / half))

    def reset_cache(self, capacity: int) -> None:
        self.k_cache = [np.empty((capacity, self.heads, self.head_dim), dtype=np.float32)
                        for _ in range(self.layers)]
        self.v_cache = [np.empty((capacity, self.heads, self.head_dim), dtype=np.float32)
                        for _ in range(self.layers)]
        self.pos = 0

    def rms_norm(self, x: np.ndarray, weight: np.ndarray) -> np.ndarray:
        # x: (..., d) float32
        ms = np.mean(x * x, axis=-1, keepdims=True)
        return x * (1.0 / np.sqrt(ms + self.eps)) * weight

    def apply_rope(self, x: np.ndarray, positions: np.ndarray) -> np.ndarray:
        """x: (T, heads, head_dim); positions: (T,)"""
        angles = np.outer(positions.astype(np.float64), self.inv_freq)  # (T, half)
        cos = np.cos(angles).astype(np.float32)[:, None, :]  # (T, 1, half)
        sin = np.sin(angles).astype(np.float32)[:, None, :]
        if self.rope_style == "half":
            x1 = x[..., : self.head_dim // 2]
            x2 = x[..., self.head_dim // 2:]
            return np.concatenate([x1 * cos - x2 * sin, x2 * cos + x1 * sin], axis=-1)
        # interleaved pairs (even, odd)
        x_even = x[..., 0::2]
        x_odd = x[..., 1::2]
        out = np.empty_like(x)
        out[..., 0::2] = x_even * cos - x_odd * sin
        out[..., 1::2] = x_odd * cos + x_even * sin
        return out

    def forward(self, tokens: list[int], all_logits: bool = False) -> np.ndarray:
        """Run tokens at current cache position.

        Returns logits for the last token, or (T, vocab) when all_logits.
        """
        t = len(tokens)
        positions = np.arange(self.pos, self.pos + t)
        x = self.tok_emb[np.asarray(tokens, dtype=np.int64)].astype(np.float32, copy=True)
        scale = 1.0 / math.sqrt(self.head_dim)
        for layer in range(self.layers):
            w = self.weights[layer]
            h = self.rms_norm(x, w["norm1"])
            q = (h @ w["q"].T).reshape(t, self.heads, self.head_dim)
            k = (h @ w["k"].T).reshape(t, self.heads, self.head_dim)
            v = (h @ w["v"].T).reshape(t, self.heads, self.head_dim)
            q = self.apply_rope(q, positions)
            k = self.apply_rope(k, positions)
            self.k_cache[layer][self.pos:self.pos + t] = k
            self.v_cache[layer][self.pos:self.pos + t] = v
            keys = self.k_cache[layer][:self.pos + t]      # (S, heads, hd)
            values = self.v_cache[layer][:self.pos + t]
            # scores: (heads, T, S)
            scores = np.einsum("thd,shd->hts", q, keys) * scale
            if t > 1:
                mask = np.triu(np.ones((t, self.pos + t), dtype=bool),
                               k=self.pos + 1)
                scores[:, mask] = -np.inf
            scores = scores - scores.max(axis=-1, keepdims=True)
            attn = np.exp(scores)
            attn /= attn.sum(axis=-1, keepdims=True)
            context = np.einsum("hts,shd->thd", attn, values).reshape(t, self.d)
            x = x + context @ w["o"].T
            h = self.rms_norm(x, w["norm2"])
            gate = h @ w["gate"].T
            up = h @ w["up"].T
            hidden = (gate / (1.0 + np.exp(-gate))) * up  # SiLU(gate) * up
            x = x + hidden @ w["down"].T
        self.pos += t
        if all_logits:
            return self.rms_norm(x, self.final_norm) @ self.lm_head.T
        last = self.rms_norm(x[-1], self.final_norm)
        return self.lm_head @ last

    def generate(self, prompt_tokens: list[int], max_new: int,
                 eos_ids: set[int], stream: bool = True) -> tuple[list[int], str, float]:
        self.reset_cache(len(prompt_tokens) + max_new + 1)
        started = time.perf_counter()
        logits = self.forward(prompt_tokens)
        out: list[int] = []
        reason = "max_new"
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        for _ in range(max_new):
            token = int(np.argmax(logits))
            if token in eos_ids:
                reason = f"eos_{token}"
                break
            out.append(token)
            if stream and token < 256:
                sys.stdout.write(decoder.decode(bytes([token])))
                sys.stdout.flush()
            if len(out) >= max_new:
                break
            logits = self.forward([token])
        elapsed = time.perf_counter() - started
        return out, reason, elapsed


def encode_prompt(prompt: str, bos: int | None, suffix: str) -> list[int]:
    tokens: list[int] = []
    if bos is not None:
        tokens.append(bos)
    tokens.extend((prompt + suffix).encode("utf-8"))
    return tokens


def decode_tokens(tokens: list[int]) -> str:
    return bytes(t for t in tokens if t < 256).decode("utf-8", errors="replace")


# --------------------------------------------------------------------------
# Variant probe: measure, do not guess.
#
# A 3-token sweep cannot separate RoPE half/interleaved, BOS, or suffix:
# every plausible variant emits "def". Teacher-forcing the known foundation
# continuations can: the variant matching training format gives far lower
# mean NLL on the target bytes. One batched forward per task per variant.
# --------------------------------------------------------------------------

PROBE_TASKS = [
    ("add",
     "Write a function add(a, b) that returns a + b.",
     "def add(a, b):\n    return a + b\n"),
    ("reverse_text",
     "Write a function reverse_text(s) that returns s reversed.",
     "def reverse_text(s):\n    return s[::-1]\n"),
    # Longer foundation prompts: BOS position shift and suffix choice
    # separate more clearly here than on the two short write tasks.
    ("divide_fix",
     "Fix this bug and return corrected code only:\n"
     "def divide(a, b):\n    return a / b\n"
     "It crashes when b is 0. Return 0 when b is 0.",
     "def divide(a, b):\n    if b == 0:\n        return 0\n    return a / b\n"),
    ("get_item_fix",
     "Fix this bug and return corrected code only:\n"
     "def get_item(xs, i):\n    return xs[i]\n"
     "It crashes when i is out of range. Return None when i is out of range.",
     "def get_item(xs, i):\n    if i < 0 or i >= len(xs):\n"
     "        return None\n    return xs[i]\n"),
]

# Measured on epoch38 (2026-12-31): interleaved RoPE is decisive
# (mean_nll 0.32 vs half 2.0); bos=256 suffix='\n' was best of the close
# variants and generated def add correctly, stopping at EOS 257.
DEFAULT_VARIANT = {"rope_style": "interleaved", "rope_theta": 10000.0,
                   "bos": 256, "suffix": "\n"}


def variant_label(variant: dict) -> str:
    return (f"rope={variant['rope_style']} theta={variant['rope_theta']:g} "
            f"bos={variant['bos']} suffix={variant['suffix']!r}")


def target_nll(model: ZyrquenModel, prompt: str, target: str,
               variant: dict) -> float:
    model.set_rope(variant["rope_style"], variant["rope_theta"])
    prompt_tokens = encode_prompt(prompt, variant["bos"], variant["suffix"])
    target_tokens = list(target.encode("utf-8"))
    full = prompt_tokens + target_tokens
    model.reset_cache(len(full) + 1)
    logits = model.forward(full, all_logits=True)
    rows = logits[len(prompt_tokens) - 1:-1].astype(np.float64)
    rows -= rows.max(axis=-1, keepdims=True)
    log_prob = rows - np.log(np.exp(rows).sum(axis=-1, keepdims=True))
    picked = log_prob[np.arange(len(target_tokens)), target_tokens]
    return float(-picked.mean())


def probe_variants(model: ZyrquenModel, log=print) -> list[dict]:
    """Rank format variants by foundation target NLL, best first."""
    ranked: list[dict] = []

    def run_grid(styles: tuple[str, ...], theta: float) -> None:
        for style in styles:
            for bos in (None, 256):
                for suffix in ("\n", "\n\n"):
                    variant = {"rope_style": style, "rope_theta": theta,
                               "bos": bos, "suffix": suffix}
                    scores = {name: target_nll(model, prompt, target, variant)
                              for name, prompt, target in PROBE_TASKS}
                    mean_nll = float(np.mean(list(scores.values())))
                    ranked.append({**variant, "mean_nll": mean_nll,
                                   "task_nll": scores})
                    log(f"PROBE {variant_label(variant)} mean_nll={mean_nll:.4f} "
                        + " ".join(f"{k}={v:.4f}" for k, v in scores.items()))

    # Interleaved/theta=10000 already measured decisive on epoch38; probe
    # BOS/suffix on longer tasks first, widen only if that fails.
    run_grid(("interleaved",), 10000.0)
    ranked.sort(key=lambda item: item["mean_nll"])
    if ranked[0]["mean_nll"] > 1.0:
        log("PROBE interleaved theta=10000 NLL still high, widening search")
        run_grid(("half",), 10000.0)
        run_grid(("interleaved", "half"), 500000.0)
        ranked.sort(key=lambda item: item["mean_nll"])
    best = ranked[0]
    log(f"PROBE_BEST {variant_label(best)} mean_nll={best['mean_nll']:.4f} "
        f"second_nll={ranked[1]['mean_nll']:.4f}")
    return ranked


def variant_cache_path(checkpoint_path: Path) -> Path:
    home_dir = Path.home() / "zyrquen_termux"
    if home_dir.is_dir():
        return home_dir / "runtime_variant.json"
    return checkpoint_path.parent / "runtime_variant.json"


def load_cached_variant(checkpoint_path: Path) -> dict | None:
    cache = variant_cache_path(checkpoint_path)
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("checkpoint_name") != checkpoint_path.name:
        return None
    if data.get("checkpoint_size") != checkpoint_path.stat().st_size:
        return None
    variant = data.get("variant")
    if not isinstance(variant, dict):
        return None
    merged = {**DEFAULT_VARIANT, **variant}
    merged["rope_theta"] = float(merged["rope_theta"])
    return merged


def save_cached_variant(checkpoint_path: Path, variant: dict) -> Path:
    cache = variant_cache_path(checkpoint_path)
    payload = {
        "checkpoint_name": checkpoint_path.name,
        "checkpoint_size": checkpoint_path.stat().st_size,
        "variant": {key: variant[key] for key in DEFAULT_VARIANT},
        "mean_nll": variant.get("mean_nll"),
    }
    cache.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return cache


def ensure_variant(model: ZyrquenModel, checkpoint_path: Path,
                   log=print, force_probe: bool = False) -> dict:
    """Cached measured variant, or probe now and cache the winner."""
    if not force_probe:
        cached = load_cached_variant(checkpoint_path)
        if cached is not None:
            log(f"VARIANT_CACHED {variant_label(cached)}")
            model.set_rope(cached["rope_style"], cached["rope_theta"])
            return cached
    ranked = probe_variants(model, log=log)
    best = ranked[0]
    cache = save_cached_variant(checkpoint_path, best)
    log(f"VARIANT_SAVED {cache} {variant_label(best)}")
    model.set_rope(best["rope_style"], best["rope_theta"])
    return best


def load_model(model_path: str | None = None,
               config: dict | None = None) -> tuple[Checkpoint, ZyrquenModel, Path]:
    path = find_checkpoint(model_path)
    checkpoint = Checkpoint(path)
    model = ZyrquenModel(checkpoint, config or dict(CONFIG))
    return checkpoint, model, path


def main() -> int:
    parser = argparse.ArgumentParser(description="ZYRQUEN Ω∞ native NumPy runtime")
    parser.add_argument("--model", help="path to ZYRQUEN_ONE.pt")
    parser.add_argument("--prompt", default="Write a function add(a, b) that returns a + b.")
    parser.add_argument("--max-new", type=int, default=96)
    parser.add_argument("--rope-style", choices=("half", "interleaved"), default=None,
                        help="override measured variant")
    parser.add_argument("--rope-theta", type=float, default=None,
                        help="override measured variant")
    parser.add_argument("--bos", type=int, default=None, help="BOS token id, e.g. 256")
    parser.add_argument("--no-bos", action="store_true", help="force no BOS token")
    parser.add_argument("--suffix", default=None, help="text appended after prompt")
    parser.add_argument("--eos", default="256,257", help="comma-separated stop token ids")
    parser.add_argument("--probe", action="store_true",
                        help="measure format variants by target NLL, cache winner, "
                             "then generate with it")
    parser.add_argument("--sweep", action="store_true",
                        help="try prompt/RoPE variants on the foundation prompt")
    parser.add_argument("--config-json", help="override config (testing only)")
    args = parser.parse_args()

    config = dict(CONFIG)
    if args.config_json:
        config.update(json.loads(args.config_json))
    eos_ids = {int(x) for x in args.eos.split(",") if x.strip()}

    path = find_checkpoint(args.model)
    started = time.perf_counter()
    checkpoint = Checkpoint(path)
    print(f"CHECKPOINT {path} tensors={len(checkpoint.refs)} "
          f"params={checkpoint.param_count()} size={path.stat().st_size}")
    model = ZyrquenModel(checkpoint, config)
    print(f"LOAD_OK mmap read-only in {time.perf_counter() - started:.2f}s "
          f"numpy={np.__version__} threads={os.environ.get('OPENBLAS_NUM_THREADS')}")

    if args.sweep:
        variants = [
            ("half", None, "\n"),
            ("half", 256, "\n"),
            ("interleaved", None, "\n"),
            ("interleaved", 256, "\n"),
            ("half", None, "\n\n"),
        ]
        for style, bos, suffix in variants:
            model.set_rope(style, 10000.0)
            tokens = encode_prompt(args.prompt, bos, suffix)
            print(f"\n=== VARIANT rope={style} bos={bos} suffix={suffix!r} "
                  f"prompt_tokens={len(tokens)} ===")
            out, reason, elapsed = model.generate(
                tokens, max_new=min(args.max_new, 32), eos_ids=eos_ids, stream=True)
            print(f"\n--- tokens={len(out)} stop={reason} time={elapsed:.1f}s "
                  f"tok/s={(len(out) / elapsed if elapsed else 0):.2f}")
        print("\nSWEEP_DONE correct variant should start with: def add(a, b):")
        return 0

    if args.probe:
        variant = ensure_variant(model, path, force_probe=True)
        max_new = min(args.max_new, 48)
    else:
        variant = load_cached_variant(path) or dict(DEFAULT_VARIANT)
        max_new = args.max_new
    if args.rope_style is not None:
        variant["rope_style"] = args.rope_style
    if args.rope_theta is not None:
        variant["rope_theta"] = args.rope_theta
    if args.bos is not None:
        variant["bos"] = args.bos
    if args.no_bos:
        variant["bos"] = None
    if args.suffix is not None:
        variant["suffix"] = args.suffix
    model.set_rope(variant["rope_style"], variant["rope_theta"])

    tokens = encode_prompt(args.prompt, variant["bos"], variant["suffix"])
    print(f"PROMPT_TOKENS {len(tokens)} {variant_label(variant)}")
    print("OUTPUT_BEGIN")
    out, reason, elapsed = model.generate(tokens, max_new, eos_ids, stream=True)
    print("\nOUTPUT_END")
    print(f"GENERATED tokens={len(out)} stop={reason} time={elapsed:.1f}s "
          f"tok/s={(len(out) / elapsed if elapsed else 0):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
